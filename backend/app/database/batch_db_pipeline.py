from pathlib import Path
from typing import Any
import pandas as pd
from sklearn.metrics.pairwise import cosine_similarity

from backend.app.services.recommendation_service import (
    recommend_majority_bought_products,
    recommend_products_item_based,
    recommend_state_majority_products,
)
from backend.app.database.database import (
    MajorityReorderRecommendation,
    SameStateV2Contact,
    SameStateV2Recommendation,
    SavedRecommendation,
    SessionLocal,
    StateRecommendation,
    init_db,
)


def _clean_str(series: pd.Series) -> pd.Series:
    """Convert a Series to stripped strings while keeping missing/NA values as pd.NA."""
    cleaned = series.astype("string").str.strip()
    return cleaned.mask(cleaned.isna() | (cleaned.str.casefold() == "nan"), pd.NA)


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


def same_state_v2(
    contact_name: str,
    df_contacts: pd.DataFrame,
    df_state_recs: pd.DataFrame,
    contact_id: str | int | None = None,
    top_n: int = 20,
) -> pd.DataFrame:
    """
    Fetch top recommended part groups for a contact's state, excluding already-purchased part groups.

    Table 1 (df_contacts): Contact_ID, Contact_Name, State, Purchased_Part_Groups
    Table 2 (df_state_recs): State, Rank, Part_Group, Quantity_Sold
    """
    output_columns = ["State", "Rank", "Part_Group", "Quantity_Sold"]
    if not contact_name or not str(contact_name).strip():
        return pd.DataFrame(columns=output_columns)

    if df_contacts is None or df_contacts.empty or df_state_recs is None or df_state_recs.empty:
        return pd.DataFrame(columns=output_columns)

    name_mask = (
        df_contacts["Contact_Name"].astype(str).str.strip().str.casefold()
        == str(contact_name).strip().casefold()
    )
    if contact_id is not None and str(contact_id).strip():
        id_mask = (
            df_contacts["Contact_ID"].astype(str).str.strip()
            == str(contact_id).strip()
        )
        contact_rows = df_contacts[name_mask & id_mask]
        if contact_rows.empty:
            contact_rows = df_contacts[name_mask]
    else:
        contact_rows = df_contacts[name_mask]

    if contact_rows.empty:
        return pd.DataFrame(columns=output_columns)

    state_series = _clean_str(contact_rows["State"]).dropna()
    if state_series.empty:
        return pd.DataFrame(columns=output_columns)
    target_state = str(state_series.mode().iloc[0]).strip()

    purchased_groups: set[str] = set()
    if "Purchased_Part_Groups" in contact_rows.columns:
        for raw_pg in contact_rows["Purchased_Part_Groups"]:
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
    state_df["_part_norm"] = _clean_str(state_df["Part_Group"])
    state_df = state_df.dropna(subset=["_part_norm"])

    purchased_lower = {g.casefold() for g in purchased_groups}
    filtered_df = state_df[
        ~state_df["_part_norm"].str.casefold().isin(purchased_lower)
    ]

    ranked_df = (
        filtered_df.sort_values(by="Quantity_Sold", ascending=False)
        .head(top_n)
        .reset_index(drop=True)
    )
    ranked_df["Part_Group"] = ranked_df["_part_norm"].astype(str)
    ranked_df["State"] = target_state
    ranked_df["Rank"] = range(1, len(ranked_df) + 1)

    return ranked_df[output_columns]


def _build_same_state_v2_tables(raw_df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build Table 1 (Contacts Master) and Table 2 (State Top 20) from raw_df.

    Contact_ID is sourced from the 'MD' column (format: '29883 - Dealer-33'),
    which is unique per dealer/transaction group. Falls back to Contact Name if absent.
    
    Returns:
        df_contacts: One row per unique contact with aggregated purchased part groups
        df_state_recs: State-level top 20 part groups by quantity sold
    """
    # Prefer MD as the unique contact identifier
    if "MD" in raw_df.columns:
        contact_ids = _clean_str(raw_df["MD"]).fillna(
            raw_df["Contact Name"].astype("string").str.strip()
        )
    else:
        id_col = (
            "Contact ID"
            if "Contact ID" in raw_df.columns
            else ("Contact_ID" if "Contact_ID" in raw_df.columns else None)
        )
        if id_col is not None:
            contact_ids = _clean_str(raw_df[id_col]).fillna(
                raw_df["Contact Name"].astype("string").str.strip().str.casefold()
            )
        else:
            contact_ids = raw_df["Contact Name"].astype("string").str.strip().str.casefold()

    state_series = (
        _clean_str(raw_df["Customer State Name"])
        if "Customer State Name" in raw_df.columns
        else pd.Series("", index=raw_df.index, dtype="string")
    )
    part_group_series = (
        _clean_str(raw_df["Part Group"])
        if "Part Group" in raw_df.columns
        else pd.Series("", index=raw_df.index, dtype="string")
    )

    # Build temporary per-row dataframe
    df_work = pd.DataFrame({
        "Contact_ID": contact_ids.astype(str),
        "Contact_Name": raw_df["Contact Name"].astype(str).str.strip(),
        "State": state_series.fillna("").astype(str),
        "Part_Group": part_group_series.fillna("").astype(str),
    })
    
    # Aggregate to one row per contact with all purchased part groups combined
    df_contacts = (
        df_work.groupby(["Contact_ID", "Contact_Name"], as_index=False)
        .agg({
            "State": lambda states: states.mode().iloc[0] if not states.mode().empty else "",
            "Part_Group": lambda pgs: ", ".join(sorted({pg for pg in pgs if pg and pg.strip()}))
        })
        .rename(columns={"Part_Group": "Purchased_Part_Groups"})
    )
    
    # Final deduplication: ensure one row per unique Contact_Name (keep first if duplicates exist)
    df_contacts = df_contacts.drop_duplicates(subset=["Contact_Name"], keep="first")

    if "Customer State Name" not in raw_df.columns or "Part Group" not in raw_df.columns:
        return df_contacts, pd.DataFrame(columns=["State", "Rank", "Part_Group", "Quantity_Sold"])

    state_work = raw_df.copy()
    state_work["_state_clean"] = _clean_str(state_work["Customer State Name"])
    state_work["_part_clean"] = _clean_str(state_work["Part Group"])
    state_work["_qty_clean"] = pd.to_numeric(state_work["Quantity"], errors="coerce").fillna(0)

    state_agg = (
        state_work.dropna(subset=["_state_clean", "_part_clean"])
        .groupby(["_state_clean", "_part_clean"], as_index=False)["_qty_clean"]
        .sum()
        .rename(columns={
            "_state_clean": "State",
            "_part_clean": "Part_Group",
            "_qty_clean": "Quantity_Sold",
        })
    )
    state_agg["State"] = state_agg["State"].astype(str)
    state_agg["Part_Group"] = state_agg["Part_Group"].astype(str)
    state_agg = state_agg.sort_values(
        by=["State", "Quantity_Sold"], ascending=[True, False]
    )
    state_agg["Rank"] = state_agg.groupby("State").cumcount() + 1
    df_state_recs = (
        state_agg[state_agg["Rank"] <= 20]
        [["State", "Rank", "Part_Group", "Quantity_Sold"]]
        .reset_index(drop=True)
    )
    return df_contacts, df_state_recs


def _build_model_row(model_cls, **kwargs):
    """Instantiate a SQLAlchemy ORM model safely using only valid column names."""
    valid_cols = set(model_cls.__table__.columns.keys())
    alias_map = {
        "contact_name": ["contact_name", "Contact_Name"],
        "contact_id": ["contact_id", "Contact_ID"],
        "state": ["state", "State", "customer_state_name"],
        "purchased_part_groups": ["purchased_part_groups", "Purchased_Part_Groups", "part_group"],
        "rank": ["rank", "Rank"],
        "recommended_part_group": ["recommended_part_group", "part_group", "Part_Group"],
        "part_group": ["part_group", "recommended_part_group", "Part_Group"],
        "quantity_sold": ["quantity_sold", "recommended_qty", "Quantity_Sold"],
        "recommended_qty": ["recommended_qty", "quantity_sold", "Quantity_Sold"],
    }
    payload = {}
    for key, val in kwargs.items():
        for candidate in alias_map.get(key, [key]):
            if candidate in valid_cols:
                payload[candidate] = val
                break
    return model_cls(**payload)


def _run_optional_user_service_hook(df: pd.DataFrame) -> None:
    """Optionally invoke user_service helpers if available without breaking batch runs."""
    try:
        from backend.app.services import user_service  # type: ignore

        for fn_name in ("sync_user_recommendations", "prepare_user_profiles"):
            fn = getattr(user_service, fn_name, None)
            if callable(fn):
                fn(df)
                break
    except Exception as exc:
        print(f"Optional user_service hook skipped/logged: {exc}")


def batch_generate_and_save_to_db(raw_df: pd.DataFrame):
    """Iterates over all contacts, calculates recommendations, and stores them in SQL."""
    init_db()
    db = SessionLocal()

    try:
        # Clear previous recommendations before refreshing
        db.query(SavedRecommendation).delete()
        db.query(MajorityReorderRecommendation).delete()
        db.query(StateRecommendation).delete()
        db.query(SameStateV2Recommendation).delete()
        db.query(SameStateV2Contact).delete()
        db.commit()

        work_df = raw_df.copy()

        # Standardize string fields safely
        for col in [
            "Contact Name",
            "Material",
            "Part Group",
            "Customer State Name",
        ]:
            if col in work_df.columns:
                work_df[col] = _clean_str(work_df[col])

        work_df["Quantity"] = pd.to_numeric(work_df["Quantity"], errors="coerce")
        work_df = work_df.dropna(subset=["Contact Name", "Material", "Quantity"])
        work_df["Contact Name"] = work_df["Contact Name"].astype(str)
        work_df["Material"] = work_df["Material"].astype(str)

        _run_optional_user_service_hook(work_df)

        df_contacts_v2, df_state_recs_v2 = _build_same_state_v2_tables(work_df)

        # Save Contact Master rows (Table 1) — df_contacts_v2 is already aggregated to one row per contact
        contact_master_rows = []
        if not df_contacts_v2.empty:
            for _, crow in df_contacts_v2.iterrows():
                contact_master_rows.append(
                    SameStateV2Contact(
                        contact_id=str(crow["Contact_ID"]),
                        contact_name=str(crow["Contact_Name"]),
                        state=str(crow["State"]),
                        purchased_part_groups=str(crow["Purchased_Part_Groups"]),
                    )
                )

        # Save State Top-20 rows (Table 2) — one row per state+rank, not per contact
        same_state_v2_records_to_insert = []
        if not df_state_recs_v2.empty:
            for _, row in df_state_recs_v2.iterrows():
                same_state_v2_records_to_insert.append(
                    SameStateV2Recommendation(
                        state=str(row["State"]),
                        state_rank=int(row["Rank"]),
                        part_group=str(row["Part_Group"]),
                        quantity_sold=float(row["Quantity_Sold"]),
                    )
                )

        material_part_groups = {}
        if "Part Group" in work_df.columns:
            pg_df = work_df.dropna(subset=["Part Group"]).copy()
            pg_df["Part Group"] = pg_df["Part Group"].astype(str)
            material_part_groups = (
                pg_df.groupby(["Material", "Part Group"], as_index=False)["Quantity"]
                .sum()
                .sort_values(
                    ["Material", "Quantity", "Part Group"],
                    ascending=[True, False, True],
                )
                .drop_duplicates("Material")
                .set_index("Material")["Part Group"]
                .to_dict()
            )

        customer_state = {}
        if "Customer State Name" in work_df.columns:
            st_df = work_df.dropna(subset=["Customer State Name"]).copy()
            st_df["Customer State Name"] = st_df["Customer State Name"].astype(str)
            customer_state = (
                st_df.drop_duplicates("Contact Name")
                .set_index("Contact Name")["Customer State Name"]
                .to_dict()
            )

        material_average_quantity = (
            work_df.groupby("Material")["Quantity"]
            .mean()
            .round()
            .astype(int)
            .clip(lower=1)
            .to_dict()
        )

        # Pre-build matrices for Collaborative Filtering
        user_item_df = work_df.groupby(
            ["Contact Name", "Material"], as_index=False
        )["Quantity"].sum()
        user_item_matrix = user_item_df.pivot_table(
            index="Contact Name", columns="Material", values="Quantity", fill_value=0
        )

        item_sim_df = pd.DataFrame()
        if not user_item_matrix.empty and len(user_item_matrix.columns) > 0:
            similarity = cosine_similarity(user_item_matrix.T)
            item_sim_df = pd.DataFrame(
                similarity,
                index=user_item_matrix.columns,
                columns=user_item_matrix.columns,
            )

        contacts = work_df["Contact Name"].unique()
        records_to_insert = []
        state_records_to_insert = []

        for contact in contacts:
            # 1. Collaborative Filtering Recs
            if not item_sim_df.empty:
                collab_recs = recommend_products_item_based(
                    contact, user_item_matrix, item_sim_df, top_n=3, min_threshold=0.05
                )
                if not collab_recs.empty:
                    for _, row in collab_recs.iterrows():
                        part_group = material_part_groups.get(row["Material"])
                        if not part_group or pd.isna(part_group):
                            continue
                        records_to_insert.append(
                            SavedRecommendation(
                                contact_name=contact,
                                engine_type="Collaborative",
                                recommended_part_group=str(part_group),
                                recommended_qty=int(
                                    material_average_quantity.get(row["Material"], 1)
                                ),
                                recommendation_score=f"{float(row['Score']):.2f}%",
                                state=customer_state.get(contact),
                            )
                        )

            # 2. Majority Reorders
            majority_recs = recommend_majority_bought_products(contact, work_df, top_n=3)
            if not majority_recs.empty:
                for _, row in majority_recs.iterrows():
                    records_to_insert.append(
                        MajorityReorderRecommendation(
                            contact_name=contact,
                            recommended_part_group=str(row["Recommended Part Group"]),
                            material=str(row["Material"]),
                            material_desc=str(row["Material Desc"]),
                            previously_bought_qty=int(row["Previously Bought Quantity"]),
                            recommended_qty=int(row["Recommended Quantity"]),
                            recommendation_score=f"{float(row['Recommendation Score']):.2f}%",
                        )
                    )

            # 3. State Majority Bestsellers
            state_recs = recommend_state_majority_products(
                contact, work_df, customer_col="Contact Name", top_n=3
            )
            if not state_recs.empty:
                for _, row in state_recs.iterrows():
                    state_records_to_insert.append(
                        StateRecommendation(
                            contact_name=contact,
                            recommended_part_group=str(row["Part Group"]),
                            previously_bought_qty=int(row["Previously Bought Qty"]),
                            recommended_qty=int(row["Recommended Quantity"]),
                            recommendation_score=f"{float(row['Recommendation Score']):.2f}%",
                            state=str(row["Customer State Name"]),
                        )
                    )

        state_records_to_insert.sort(
            key=lambda record: float(str(record.recommendation_score).rstrip("%")),
            reverse=True,
        )

        if contact_master_rows:
            db.bulk_save_objects(contact_master_rows)
        if records_to_insert:
            db.bulk_save_objects(records_to_insert)
        if state_records_to_insert:
            db.bulk_save_objects(state_records_to_insert)
        if same_state_v2_records_to_insert:
            db.bulk_save_objects(same_state_v2_records_to_insert)
        db.commit()

        total_records = (
            len(contact_master_rows)
            + len(records_to_insert)
            + len(state_records_to_insert)
            + len(same_state_v2_records_to_insert)
        )
        print(
            f"Successfully saved {total_records} records "
            f"(Contacts: {len(contact_master_rows)}, "
            f"Collab+Majority: {len(records_to_insert)}, "
            f"State: {len(state_records_to_insert)}, "
            f"StateV2: {len(same_state_v2_records_to_insert)})."
        )
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _resolve_default_workbook() -> Path:
    project_root = Path(__file__).resolve().parents[2]
    files_dir = project_root / "app" / "files"
    consolidated = files_dir / "Invoice_wise_detail_consolidated.xlsx"
    august = files_dir / "Invoice_wise_detail_august.xlsx"
    if consolidated.is_file():
        return consolidated
    return august


if __name__ == "__main__":
    workbook = _resolve_default_workbook()
    if not workbook.is_file():
        raise FileNotFoundError(f"Workbook not found: {workbook}")
    df = pd.read_excel(workbook)
    batch_generate_and_save_to_db(df)