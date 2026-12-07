from pathlib import Path
from typing import Any
import pandas as pd
from backend.app.invoice_recommendation_project.cosine_similarity import (
    compute_similarity_matrices,
)
from backend.app.invoice_recommendation_project.data_preprocessing import (
    load_and_preprocess_data,
)
from backend.app.invoice_recommendation_project.matrix_construction import (
    build_user_item_matrix,
)
from backend.app.services.recommendation_service import (
    recommend_majority_bought_products,
    recommend_state_majority_products,
)

def _parse_part_groups(value: Any) -> set[str]:
    """Normalize a single part group, list/set/tuple, or comma-separated string into a clean set."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return set()
    if isinstance(value, (list, tuple, set)):
        return {
            str(item).strip()
            for item in value
            if str(item).strip() and str(item).strip().casefold() != "nan"
        }
    text = str(value).strip()
    if not text or text.casefold() == "nan":
        return set()
    return {part.strip() for part in text.split(",") if part.strip()}


def _build_same_state_v2_tables(
    raw_df: pd.DataFrame, state_col: str, top_n: int = 20
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build Table 1 (Contacts Master) and Table 2 (State Top Selling Part Groups) from raw_df."""
    id_col = next(
        (col for col in ("Contact ID", "Contact_ID") if col in raw_df.columns),
        None,
    )
    pg_col = next(
        (col for col in ("Part Group", "Part_Group") if col in raw_df.columns),
        None,
    )
    qty_col = next(
        (col for col in ("Quantity", "Quantity_Sold") if col in raw_df.columns),
        "Quantity",
    )

    if "Contact Name" in raw_df.columns:
        contact_names = raw_df["Contact Name"].astype(str).str.strip()
    elif "Contact_Name" in raw_df.columns:
        contact_names = raw_df["Contact_Name"].astype(str).str.strip()
    else:
        contact_names = pd.Series("", index=raw_df.index, dtype="str")

    contact_ids = (
        raw_df[id_col].astype(str).str.strip()
        if id_col is not None
        else contact_names.str.casefold()
    )

    df_contacts = pd.DataFrame(
        {
            "Contact_ID": contact_ids,
            "Contact_Name": contact_names,
            "State": (
                raw_df[state_col].astype(str).str.strip()
                if state_col in raw_df.columns
                else ""
            ),
            "Purchased_Part_Groups": (
                raw_df[pg_col].astype(str).str.strip()
                if pg_col is not None
                else ""
            ),
        }
    )

    if state_col not in raw_df.columns or pg_col is None:
        return df_contacts, pd.DataFrame(
            columns=["State", "Rank", "Part_Group", "Quantity_Sold"]
        )

    df_work = raw_df.copy()
    df_work[qty_col] = pd.to_numeric(df_work[qty_col], errors="coerce").fillna(0)
    df_work["_state"] = df_work[state_col].astype(str).str.strip()
    df_work["_pg"] = df_work[pg_col].astype(str).str.strip()

    valid_mask = (
        (df_work["_state"] != "")
        & (df_work["_state"].str.casefold() != "nan")
        & (df_work["_pg"] != "")
        & (df_work["_pg"].str.casefold() != "nan")
    )
    state_agg = (
        df_work[valid_mask]
        .groupby(["_state", "_pg"], as_index=False)[qty_col]
        .sum()
        .rename(
            columns={
                "_state": "State",
                "_pg": "Part_Group",
                qty_col: "Quantity_Sold",
            }
        )
    )
    state_agg = state_agg.sort_values(
        by=["State", "Quantity_Sold"], ascending=[True, False], kind="mergesort"
    )
    state_agg["Rank"] = state_agg.groupby("State").cumcount() + 1
    df_state_recs = (
        state_agg[state_agg["Rank"] <= max(top_n, 20)]
        [["State", "Rank", "Part_Group", "Quantity_Sold"]]
        .reset_index(drop=True)
    )
    return df_contacts, df_state_recs


def get_same_state_v2_contact_master(
    contact_name: str,
    df_contacts: pd.DataFrame,
    contact_id: str | int | None = None,
) -> pd.DataFrame:
    """
    Table 1 (Contact Master):
    Matches contact_name (and optional contact_id) to fetch the contact's
    unique State and purchased part groups.

    Returns DataFrame columns:
        Contact_ID, Contact_Name, State, Purchased_Part_Groups
    """
    output_columns = [
        "Contact_ID",
        "Contact_Name",
        "State",
        "Purchased_Part_Groups",
    ]

    if not contact_name or not str(contact_name).strip():
        raise ValueError("contact_name must be a non-empty string.")

    if df_contacts is None or df_contacts.empty:
        return pd.DataFrame(columns=output_columns)

    clean_name = str(contact_name).strip().casefold()
    name_mask = (
        df_contacts["Contact_Name"].astype(str).str.strip().str.casefold()
        == clean_name
    )

    clean_id = "" if contact_id is None else str(contact_id).strip()
    if (
        clean_id
        and clean_id.casefold() != "none"
        and "Contact_ID" in df_contacts.columns
    ):
        id_mask = df_contacts["Contact_ID"].astype(str).str.strip() == clean_id
        contact_rows = df_contacts[name_mask & id_mask]
        if contact_rows.empty:
            contact_rows = df_contacts[name_mask]
    else:
        contact_rows = df_contacts[name_mask]

    if contact_rows.empty:
        return pd.DataFrame(columns=output_columns)

    state_series = contact_rows["State"].dropna().astype(str).str.strip()
    state_series = state_series[
        (state_series != "") & (state_series.str.casefold() != "nan")
    ]
    if state_series.empty:
        return pd.DataFrame(columns=output_columns)

    target_state = state_series.mode().iloc[0]

    resolved_contact_id = ""
    if "Contact_ID" in contact_rows.columns:
        id_series = contact_rows["Contact_ID"].dropna().astype(str).str.strip()
        id_series = id_series[
            (id_series != "") & (id_series.str.casefold() != "nan")
        ]
        if not id_series.empty:
            resolved_contact_id = id_series.mode().iloc[0]

    purchased_groups: set[str] = set()
    if "Purchased_Part_Groups" in contact_rows.columns:
        for raw_pg in contact_rows["Purchased_Part_Groups"]:
            purchased_groups.update(_parse_part_groups(raw_pg))

    resolved_name = (
        contact_rows["Contact_Name"].dropna().astype(str).str.strip().iloc[0]
    )

    return pd.DataFrame(
        [
            {
                "Contact_ID": resolved_contact_id,
                "Contact_Name": resolved_name,
                "State": target_state,
                "Purchased_Part_Groups": ", ".join(sorted(purchased_groups)),
            }
        ],
        columns=output_columns,
    )


def get_same_state_v2_state_top_selling(
    contact_name: str,
    df_contacts: pd.DataFrame,
    df_state_recs: pd.DataFrame,
    contact_id: str | int | None = None,
    top_n: int = 20,
    contact_master_df: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """
    Table 2 (State Top Selling):
    Maps the contact's State to its top N (default 20) selling part groups,
    excluding already-purchased part groups, ranked 1..N by descending Quantity_Sold.

    Returns DataFrame columns:
        State, Rank, Part_Group, Quantity_Sold
    """
    output_columns = ["State", "Rank", "Part_Group", "Quantity_Sold"]

    if not contact_name or not str(contact_name).strip():
        raise ValueError("contact_name must be a non-empty string.")

    if df_state_recs is None or df_state_recs.empty:
        return pd.DataFrame(columns=output_columns)

    master_df = (
        contact_master_df
        if contact_master_df is not None
        else get_same_state_v2_contact_master(
            contact_name=contact_name,
            df_contacts=df_contacts,
            contact_id=contact_id,
        )
    )

    if master_df.empty:
        return pd.DataFrame(columns=output_columns)

    target_state = str(master_df["State"].iloc[0]).strip()
    if not target_state:
        return pd.DataFrame(columns=output_columns)

    purchased_groups: set[str] = set()
    if "Purchased_Part_Groups" in master_df.columns:
        for raw_pg in master_df["Purchased_Part_Groups"]:
            purchased_groups.update(_parse_part_groups(raw_pg))

    state_df = df_state_recs[
        df_state_recs["State"].astype(str).str.strip().str.casefold()
        == target_state.casefold()
    ].copy()

    if state_df.empty:
        return pd.DataFrame(columns=output_columns)

    state_df["Quantity_Sold"] = pd.to_numeric(
        state_df["Quantity_Sold"], errors="coerce"
    ).fillna(0)
    state_df["_part_norm"] = state_df["Part_Group"].astype(str).str.strip()
    state_df = state_df[
        (state_df["_part_norm"] != "")
        & (state_df["_part_norm"].str.casefold() != "nan")
    ]

    purchased_lower = {g.casefold() for g in purchased_groups}
    filtered_df = state_df[
        ~state_df["_part_norm"].str.casefold().isin(purchased_lower)
    ]

    # If all state part groups have been purchased, return empty DataFrame
    if filtered_df.empty:
        return pd.DataFrame(columns=output_columns)

    ranked_df = (
        filtered_df.sort_values(
            by="Quantity_Sold", ascending=False, kind="mergesort"
        )
        .head(top_n)
        .reset_index(drop=True)
    )
    ranked_df["Part_Group"] = ranked_df["_part_norm"]
    ranked_df["State"] = target_state
    ranked_df["Rank"] = range(1, len(ranked_df) + 1)

    return ranked_df[output_columns]


def get_state_v2_by_state(
    state: str,
    df_state_recs: pd.DataFrame,
    top_n: int = 20,
    exclude_part_groups: set[str] | list[str] | None = None,
) -> pd.DataFrame:
    """
    Fetch part groups for a given State, sorted in descending order of Quantity_Sold
    and ranked 1..N.

    Returns DataFrame columns:
        State, Rank, Part_Group, Quantity_Sold
    """
    output_columns = ["State", "Rank", "Part_Group", "Quantity_Sold"]

    if (
        not state
        or not str(state).strip()
        or str(state).strip().casefold() == "none"
    ):
        raise ValueError("state must be a non-empty string.")

    if df_state_recs is None or df_state_recs.empty:
        return pd.DataFrame(columns=output_columns)

    target_state = str(state).strip()
    state_df = df_state_recs[
        df_state_recs["State"].astype(str).str.strip().str.casefold()
        == target_state.casefold()
    ].copy()

    if state_df.empty:
        return pd.DataFrame(columns=output_columns)

    state_df["Quantity_Sold"] = pd.to_numeric(
        state_df["Quantity_Sold"], errors="coerce"
    ).fillna(0)
    state_df["_part_norm"] = state_df["Part_Group"].astype(str).str.strip()
    state_df = state_df[
        (state_df["_part_norm"] != "")
        & (state_df["_part_norm"].str.casefold() != "nan")
    ]

    if exclude_part_groups:
        excluded_lower = {
            str(pg).strip().casefold()
            for pg in exclude_part_groups
            if str(pg).strip()
        }
        state_df = state_df[
            ~state_df["_part_norm"].str.casefold().isin(excluded_lower)
        ]

    agg_df = (
        state_df.groupby("_part_norm", as_index=False)["Quantity_Sold"]
        .sum()
        .sort_values(
            by="Quantity_Sold", ascending=False, kind="mergesort"
        )
        .head(top_n)
        .reset_index(drop=True)
    )

    if agg_df.empty:
        return agg_df[output_columns]

    canonical_state = (
        state_df["State"].dropna().astype(str).str.strip().iloc[0]
    )
    agg_df["State"] = canonical_state
    agg_df["Rank"] = range(1, len(agg_df) + 1)
    agg_df["Part_Group"] = agg_df["_part_norm"]

    return agg_df[output_columns]


def same_state_v2(
    contact_name: str,
    df_contacts: pd.DataFrame,
    df_state_recs: pd.DataFrame,
    contact_id: str | int | None = None,
    top_n: int = 20,
) -> pd.DataFrame:
    """Backward-compatible wrapper returning Table 2 (State Top Selling)."""
    return get_same_state_v2_state_top_selling(
        contact_name=contact_name,
        df_contacts=df_contacts,
        df_state_recs=df_state_recs,
        contact_id=contact_id,
        top_n=top_n,
    )


def invoice_recommendation(contact_name, raw_df, top_n=10, contact_id=None):
    """
    Generates personalized product recommendations for a specific contact/customer based on their purchase history.
    """
    user_item_df = (
        raw_df.groupby(["Contact Name", "Material"], as_index=False)
        .agg(Quantity=("Quantity", "sum"))
    )
    user_item_matrix = build_user_item_matrix(user_item_df)
    _, _, material_similarity = compute_similarity_matrices(
        raw_df, user_item_matrix
    )

    state_col = next(
        (
            column
            for column in ("Customer State Name", "State Name", "State")
            if column in raw_df.columns
        ),
        "Customer State Name",
    )

    v2_limit = min(top_n, 20)
    df_contacts_v2, df_state_recs_v2 = _build_same_state_v2_tables(
        raw_df=raw_df, state_col=state_col, top_n=v2_limit
    )

    contact_master_df = get_same_state_v2_contact_master(
        contact_name=str(contact_name).strip(),
        df_contacts=df_contacts_v2,
        contact_id=contact_id,
    )

    return {
        "similar_products": recommend_products_item_based(
            customer_id=str(contact_name).strip(),
            user_item_matrix=user_item_matrix,
            item_sim_df=material_similarity,
            top_n=top_n,
            min_threshold=0.1,
        ),
        "personal_recommendations": recommend_majority_bought_products(
            contact_name=contact_name,
            raw_df=raw_df,
            top_n=top_n,
        ),
        "state_recommendations": recommend_state_majority_products(
            target_customer=contact_name,
            df=raw_df,
            state_col=state_col,
            top_n=top_n,
        ),
        "same_state_v2_contact_master": contact_master_df,
        "same_state_v2": get_same_state_v2_state_top_selling(
            contact_name=str(contact_name).strip(),
            df_contacts=df_contacts_v2,
            df_state_recs=df_state_recs_v2,
            contact_id=contact_id,
            top_n=v2_limit,
            contact_master_df=contact_master_df,
        ),
    }


def _resolve_default_data_path() -> Path:
    project_root = Path(__file__).resolve().parents[2]
    files_dir = project_root / "app" / "files"
    consolidated = files_dir / "Invoice_wise_detail_consolidated.xlsx"
    august = files_dir / "Invoice_wise_detail_august.xlsx"
    if consolidated.is_file():
        return consolidated
    return august


if __name__ == "__main__":
    data_path = _resolve_default_data_path()
    df_new = load_and_preprocess_data(data_path)
    contact_name = df_new["Contact Name"].dropna().iloc[0]

    for recommendation_type, recommendations in invoice_recommendation(
        contact_name=contact_name, raw_df=df_new, top_n=10
    ).items():
        print(f"\n{recommendation_type.replace('_', ' ').title()}")
        print(recommendations)