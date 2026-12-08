import re
from typing import Any
import numpy as np
import pandas as pd


def format_recommendation_table(df: pd.DataFrame, title: str = "Recommendations") -> str:
    """Return a clean tabular string representation for terminal logs/debugging."""
    if df is None or df.empty:
        return f"\n=== {title} ===\n(No recommendations found)\n"
    return f"\n=== {title} ({len(df)} rows) ===\n{df.to_string(index=False)}\n"


def recommend_products_item_based(
    customer_id: str,
    user_item_matrix: pd.DataFrame,
    item_sim_df: pd.DataFrame,
    top_n: int = 10,
    min_threshold: float = 0.1,
) -> pd.DataFrame:
    """Generates AI recommendations using Item-Item Cosine Similarity,

    filtering out relationships below the minimum similarity threshold. The
    returned cosine similarity is the purchase-quantity-weighted average of
    raw matches to the customer's purchased items, in the range [0, 1].
    """
    output_columns = ["Material", "Score", "Cosine Similarity"]
    if customer_id not in user_item_matrix.index:
        return pd.DataFrame(columns=output_columns)

    user_profile = user_item_matrix.loc[customer_id]
    profile_values = user_profile.to_numpy()
    purchased_mask = profile_values > 0
    unpurchased_mask = ~purchased_mask
    purchased = user_item_matrix.columns[purchased_mask]
    unpurchased = user_item_matrix.columns[unpurchased_mask]

    if len(purchased) == 0 or len(unpurchased) == 0:
        return pd.DataFrame(columns=output_columns)

    pairwise_similarities = item_sim_df.loc[unpurchased, purchased].to_numpy(
        dtype=float,
        copy=False,
    )
    cosine_similarity_by_material = pd.Series(
        np.average(
            np.clip(pairwise_similarities, 0.0, 1.0),
            axis=1,
            weights=profile_values[purchased_mask],
        ),
        index=unpurchased,
    )
    similarities = np.where(
        pairwise_similarities >= min_threshold, pairwise_similarities, 0.0
    )
    similarity_totals = similarities.sum(axis=1)
    weighted_totals = similarities @ profile_values[purchased_mask]
    scores = np.divide(
        weighted_totals,
        similarity_totals,
        out=np.zeros_like(weighted_totals),
        where=similarity_totals > 0,
    )

    rec_series = (
        pd.Series(scores, index=unpurchased).sort_values(ascending=False).head(top_n)
    )

    # Convert to percentage score
    max_val = rec_series.max() if rec_series.max() > 0 else 1.0
    rec_df = pd.DataFrame(
        {
            "Material": rec_series.index,
            "Score": (rec_series.values / max_val) * 100,
            "Cosine Similarity": cosine_similarity_by_material.loc[
                rec_series.index
            ].to_numpy(),
        }
    )

    # Remove zero-score items
    rec_df = rec_df[rec_df["Score"] > 0]

    return rec_df


def recommend_majority_bought_products(
    contact_name: str,
    raw_df: pd.DataFrame,
    top_n: int = 8,
    history_start: str | pd.Timestamp | None = None,
    history_end: str | pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Rank personal repeat purchases by quantity, frequency, and recency."""
    output_columns = [
        "Contact Name",
        "Recommended Part Group",
        "Material",
        "Material Desc",
        "Previously Bought Quantity",
        "Recommended Quantity",
        "Recommendation Score",
    ]
    required_columns = {
        "Contact Name",
        "Part Group",
        "Material",
        "Material Desc",
        "Quantity",
        "Posting Date",
    }
    if raw_df is None or raw_df.empty or not required_columns.issubset(raw_df.columns):
        return pd.DataFrame(columns=output_columns)

    data = raw_df.copy()
    for column in ["Contact Name", "Part Group", "Material", "Material Desc"]:
        data[column] = data[column].astype("string").str.strip()
    data["Quantity"] = pd.to_numeric(data["Quantity"], errors="coerce")

    posting_dates = data["Posting Date"]
    numeric_dates = pd.to_numeric(posting_dates, errors="coerce")
    if pd.api.types.is_numeric_dtype(posting_dates):
        data["Posting Date"] = pd.to_datetime(
            posting_dates,
            unit="D",
            origin="1899-12-30",
            errors="coerce",
        )
    else:
        data["Posting Date"] = pd.to_datetime(
            posting_dates,
            format="mixed",
            dayfirst=True,
            errors="coerce",
        )
        excel_date_mask = data["Posting Date"].isna() & numeric_dates.notna()
        data.loc[excel_date_mask, "Posting Date"] = pd.to_datetime(
            numeric_dates.loc[excel_date_mask],
            unit="D",
            origin="1899-12-30",
            errors="coerce",
        )

    data = data.dropna(subset=list(required_columns))
    data = data[data["Quantity"] > 0].copy()
    if data.empty:
        return pd.DataFrame(columns=output_columns)

    data["Purchase Month"] = data["Posting Date"].dt.to_period("M")

    start_period = (
        pd.Period(history_start, freq="M")
        if history_start is not None
        else data["Purchase Month"].min()
    )
    end_period = (
        pd.Period(history_end, freq="M")
        if history_end is not None
        else data["Purchase Month"].max()
    )
    if pd.isna(start_period) or pd.isna(end_period) or start_period > end_period:
        return pd.DataFrame(columns=output_columns)
    data = data[data["Purchase Month"].between(start_period, end_period)].copy()

    customer_data = data[
        data["Contact Name"].str.casefold()
        == str(contact_name).strip().casefold()
    ]
    if customer_data.empty:
        return pd.DataFrame(columns=output_columns)

    stats = (
        customer_data.groupby(["Part Group", "Material", "Material Desc"])
        .agg(
            Total_Quantity=("Quantity", "sum"),
            Avg_Order_Qty=("Quantity", "mean"),
            Purchase_Month_Count=("Purchase Month", "nunique"),
            Last_Purchase_Month=("Purchase Month", "max"),
        )
        .reset_index()
    )
    history_month_count = max(end_period.ordinal - start_period.ordinal + 1, 1)
    max_total_qty = stats["Total_Quantity"].max()
    quantity_score = (
        (stats["Total_Quantity"] / max_total_qty * 100) if max_total_qty > 0 else 0.0
    )
    frequency_score = stats["Purchase_Month_Count"] / history_month_count * 100
    recency_months = (
        stats["Last_Purchase_Month"].map(lambda month: month.ordinal)
        - start_period.ordinal
        + 1
    )
    recency_score = recency_months / history_month_count * 100
    stats["Recommendation Score"] = (
        0.40 * quantity_score
        + 0.40 * frequency_score
        + 0.20 * recency_score
    )
    stats["Recommended Quantity"] = (
        stats["Avg_Order_Qty"].round().astype(int).clip(lower=1)
    )
    stats["Contact Name"] = contact_name

    result = stats[
        [
            "Contact Name",
            "Part Group",
            "Material",
            "Material Desc",
            "Total_Quantity",
            "Recommended Quantity",
            "Recommendation Score",
        ]
    ].rename(
        columns={
            "Part Group": "Recommended Part Group",
            "Total_Quantity": "Previously Bought Quantity",
        }
    )
    result["Recommendation Score"] = result["Recommendation Score"].round(2).clip(0, 100)
    return (
        result.sort_values("Recommendation Score", ascending=False)
        .head(top_n)
        .reset_index(drop=True)
    )


def recommend_state_majority_products(
    target_customer: str,
    df: pd.DataFrame,
    customer_col: str = "Contact Name",
    state_col: str = "Customer State Name",
    item_col: str = "Part Group",
    quantity_col: str = "Quantity",
    top_n: int = 10,
) -> pd.DataFrame:
    """
    Recommend popular state-wide Part Groups the contact has never
    purchased in the selected state.
    """
    output_columns = [
        customer_col,
        state_col,
        item_col,
        "Previously Bought Qty",
        "State Total Quantity",
        "Recommended Quantity",
        "Recommendation Score",
    ]

    if df is None or df.empty:
        return pd.DataFrame(columns=output_columns)

    data = df.copy()
    required_columns = {customer_col, state_col, item_col, quantity_col}
    if not required_columns.issubset(data.columns):
        return pd.DataFrame(columns=output_columns)

    # 1. Clean and validate data
    for col in [customer_col, state_col, item_col]:
        data[col] = data[col].astype("string").str.strip()

    data[quantity_col] = pd.to_numeric(data[quantity_col], errors="coerce")
    data = data.dropna(subset=[customer_col, state_col, item_col, quantity_col])
    data = data[
        (data[customer_col] != "")
        & (data[state_col] != "")
        & (data[item_col] != "")
        & (data[quantity_col] > 0)
    ]

    normalized_customer = str(target_customer).strip().casefold()
    if not normalized_customer:
        return pd.DataFrame(columns=output_columns)

    # 2. Find the contact's historical records
    cust_records = data[data[customer_col].str.casefold() == normalized_customer]
    if cust_records.empty:
        return pd.DataFrame(columns=output_columns)

    # Use the most frequently recorded state for the contact
    state_mode = cust_records[state_col].mode()
    if state_mode.empty:
        return pd.DataFrame(columns=output_columns)
    target_state = str(state_mode.iloc[0]).strip()

    # 3. Select transactions from the target state
    state_df = data[data[state_col].str.casefold() == target_state.casefold()]
    if state_df.empty:
        return pd.DataFrame(columns=output_columns)

    # 4. Calculate state-wide quantity for each Part Group
    state_stats = (
        state_df.groupby(item_col, as_index=False)[quantity_col]
        .agg(State_Total_Quantity="sum", State_Avg_Quantity="mean")
    )

    max_state_qty = state_stats["State_Total_Quantity"].max()
    if pd.isna(max_state_qty) or max_state_qty <= 0:
        return pd.DataFrame(columns=output_columns)

    # 5. Calculate percentage popularity score (fixed: * 100, not - 100)
    state_stats["Recommendation Score"] = (
        state_stats["State_Total_Quantity"] / max_state_qty
    ) * 100.0

    # 6. Keep only groups the contact has never purchased in this state
    state_customer_records = cust_records[
        cust_records[state_col].str.casefold() == target_state.casefold()
    ]
    purchased_groups = {
        str(val).strip().casefold()
        for val in state_customer_records[item_col].dropna().unique()
    }
    unseen_groups = state_stats[
        ~state_stats[item_col].str.casefold().isin(purchased_groups)
    ].copy()

    if unseen_groups.empty:
        return pd.DataFrame(columns=output_columns)

    # 7. Sort by state popularity and take top N
    recommendations = (
        unseen_groups.sort_values("State_Total_Quantity", ascending=False)
        .head(top_n)
        .copy()
    )

    recommendations["Previously Bought Qty"] = 0
    recommendations["Recommended Quantity"] = (
        recommendations["State_Avg_Quantity"].round().clip(lower=1).astype(int)
    )
    recommendations[customer_col] = str(target_customer).strip()
    recommendations[state_col] = target_state

    recommendations = recommendations.rename(
        columns={
            item_col: "Part Group",
            "State_Total_Quantity": "State Total Quantity",
        }
    )
    recommendations["Recommendation Score"] = (
        recommendations["Recommendation Score"].round(2).clip(0, 100)
    )

    return recommendations[output_columns].reset_index(drop=True)


def _parse_part_groups(value: Any) -> set[str]:
    """Normalize a single part group, list/set/tuple, or delimited string into a clean set."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return set()
    if isinstance(value, (list, tuple, set)):
        return {str(item).strip() for item in value if str(item).strip()}
    return {
        part.strip()
        for part in re.split(r"[,;|]+", str(value))
        if part.strip()
    }


#def same_state_v2(
    #contact_name: str,
    #df_contacts: pd.DataFrame,
    #df_state_recs: pd.DataFrame,
    #contact_id: str | int | None = None,
    #top_n: int = 20,
#) -> pd.DataFrame:
    #"""
    #Fetch top recommended part groups for a contact's state, excluding already-purchased part groups.

    #Table 1 (df_contacts) expected columns:
    #    Contact_ID, Contact_Name, State, Purchased_Part_Groups
    #Table 2 (df_state_recs) expected columns:
    #    State, Part_Group, Quantity_Sold
    #"""
    #output_columns = ["State", "Rank", "Part_Group", "Quantity_Sold"]

    #if not contact_name or not str(contact_name).strip():
        #raise ValueError("contact_name must be a non-empty string.")

    #if df_contacts is None or df_contacts.empty or df_state_recs is None or df_state_recs.empty:
    #  return pd.DataFrame(columns=output_columns)

    #clean_name = str(contact_name).strip().casefold()
    #name_mask = (
    #    df_contacts["Contact_Name"].astype(str).str.strip().str.casefold() == clean_name
    #)

    #clean_id = "" if contact_id is None else str(contact_id).strip()
    #if clean_id and clean_id.casefold() != "none" and "Contact_ID" in df_contacts.columns:
    #  id_mask = df_contacts["Contact_ID"].astype(str).str.strip() == clean_id
    #   contact_rows = df_contacts[name_mask & id_mask]
        # Fallback to name-only match if contact_id wasn't populated in rows
    #  if contact_rows.empty:
            #contact_rows = df_contacts[name_mask]
    #else:
    #  contact_rows = df_contacts[name_mask]

    #if contact_rows.empty:
    #    return pd.DataFrame(columns=output_columns)

    #state_series = contact_rows["State"].dropna().astype(str).str.strip()
    #state_series = state_series[state_series != ""]
    #if state_series.empty:
    #    return pd.DataFrame(columns=output_columns)
    #target_state = state_series.mode().iloc[0]

    #purchased_groups: set[str] = set()
    #if "Purchased_Part_Groups" in contact_rows.columns:
    #    for raw_pg in contact_rows["Purchased_Part_Groups"]:
    #       purchased_groups.update(_parse_part_groups(raw_pg))

    #state_df = df_state_recs[
    #    df_state_recs["State"].astype(str).str.strip().str.casefold()
    #    == target_state.casefold()
    #``].copy()

    #if state_df.empty:
    #   return pd.DataFrame(columns=output_columns)

    #state_df["Quantity_Sold"] = pd.to_numeric(
    #    state_df["Quantity_Sold"], errors="coerce"
    #).fillna(0)
    # state_df["_part_norm"] = state_df["Part_Group"].astype(str).str.strip()
    #state_df = state_df[state_df["_part_norm"] != ""]

    #purchased_lower = {g.casefold() for g in purchased_groups}
    #filtered_df = state_df[
    #    ~state_df["_part_norm"].str.casefold().isin(purchased_lower)
    #]

    #ranked_df = (
    #    filtered_df.sort_values(by="Quantity_Sold", ascending=False)
    #    .head(top_n)
    #    .reset_index(drop=True)
    #)
    #ranked_df["Part_Group"] = ranked_df["_part_norm"]
    #ranked_df["State"] = target_state
    #ranked_df["Rank"] = range(1, len(ranked_df) + 1)

    #return ranked_df[output_columns] 
    
def same_state_v2(
    contact_name: str,
    df_contacts: pd.DataFrame,
    contact_id: str | int | None = None,
) -> pd.DataFrame:
    """
    Table 1 (Contact Master):
    Matches contact_name (and optional contact_id) to fetch the contact's
    unique State and transaction/purchased part groups.

    Expected df_contacts columns:
        Contact_ID, Contact_Name, State, Purchased_Part_Groups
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
    state_series = state_series[state_series != ""]
    if state_series.empty:
        return pd.DataFrame(columns=output_columns)

    target_state = state_series.mode().iloc[0]

    resolved_contact_id = ""
    if "Contact_ID" in contact_rows.columns:
        id_series = contact_rows["Contact_ID"].dropna().astype(str).str.strip()
        id_series = id_series[id_series != ""]
        if not id_series.empty:
            resolved_contact_id = id_series.mode().iloc[0]

    purchased_groups: set[str] = set()
    if "Purchased_Part_Groups" in contact_rows.columns:
        for raw_pg in contact_rows["Purchased_Part_Groups"]:
            purchased_groups.update(_parse_part_groups(raw_pg))

    resolved_name = (contact_rows["Contact_Name"].dropna().astype(str).str.strip().iloc[0])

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
    
def get_state_v2_by_state(
    state: str,
    df_state_recs: pd.DataFrame,
    top_n: int = 20,
    purchased_part_groups: set[str] | list[str] | None = None,
) -> pd.DataFrame:

    """
    Fetch state-wise recommended Part Groups while excluding
    Part Groups already purchased by the selected contact.

    Expected df_state_recs columns:
        State, Rank, Part_Group, Quantity_Sold

    Returns:
        State, Rank, Part_Group, Quantity_Sold
    """

    output_columns = ["State", "Rank", "Part_Group", "Quantity_Sold"]

    # 1. Validate state
    if not state or str(state).strip().casefold() in ("", "none"):
        raise ValueError("state must be a non-empty string.")

    if df_state_recs is None or df_state_recs.empty:
        return pd.DataFrame(columns=output_columns)

    # 2. Get recommendations for the requested state
    target_state = str(state).strip()

    state_df = df_state_recs[
        df_state_recs["State"].astype(str).str.strip().str.casefold()
        == target_state.casefold()
    ].copy()

    if state_df.empty:
        return pd.DataFrame(columns=output_columns)

    # 3. Clean Part Groups and Quantity
    state_df["Part_Group"] = (state_df["Part_Group"].astype(str).str.strip())

    state_df["Quantity_Sold"] = pd.to_numeric(
        state_df["Quantity_Sold"], errors="coerce"
    ).fillna(0)

    state_df = state_df[state_df["Part_Group"] != ""]

    # 4. Convert purchased Part Groups into a case-insensitive set
    if purchased_part_groups is None:
        purchased_part_groups = []

    if isinstance(purchased_part_groups, str):
        purchased_part_groups = [purchased_part_groups]

    excluded_parts = {
        str(item).strip().upper()
        for item in purchased_part_groups
        if item is not None and str(item).strip()
    }

    # 5. Apply the filtering logic and keep the highest-selling remaining groups.
    filtered_df = state_df[
        ~state_df["Part_Group"].str.upper().isin(excluded_parts)
    ].copy()
    if filtered_df.empty:
        return pd.DataFrame(columns=output_columns)

    filtered_df = (
        filtered_df.sort_values(
            by="Quantity_Sold", ascending=False, kind="mergesort"
        )
        .head(top_n)
        .reset_index(drop=True)
    )
    filtered_df["State"] = target_state
    filtered_df["Rank"] = range(1, len(filtered_df) + 1)

    filtered_df["Quantity_Sold"] = filtered_df["Quantity_Sold"].round(2)

    return filtered_df[output_columns]

def get_state_v2_by_state2(
    state: str,
    df_state_recs: pd.DataFrame,
    top_n: int = 20,
    exclude_part_groups: set[str] | list[str] | None = None,
) -> pd.DataFrame:
    """
    Fetch part groups for a given State, sorted in descending order of Quantity_Sold
    (highest Quantity_Sold at the top) and ranked 1..N.

    Expected df_state_recs columns:
        State, Part_Group, Quantity_Sold
    Returns DataFrame columns:
        State, Rank, Part_Group, Quantity_Sold
    """
    output_columns = ["State", "Rank", "Part_Group", "Quantity_Sold"]

    if not state or not str(state).strip() or str(state).strip().casefold() == "none":
        raise ValueError("state must be a non-empty string.")

    if df_state_recs is None or df_state_recs.empty:
        return pd.DataFrame(columns=output_columns)

    target_state = str(state).strip()
    state_df = df_state_recs[df_state_recs["State"].astype(str).str.strip().str.casefold()== target_state.casefold()].copy()

    if state_df.empty:
        return pd.DataFrame(columns=output_columns)

    state_df["Quantity_Sold"] = pd.to_numeric(
        state_df["Quantity_Sold"], errors="coerce").fillna(0)
    state_df["_part_norm"] = state_df["Part_Group"].astype(str).str.strip()
    state_df = state_df[state_df["_part_norm"] != ""]

    if exclude_part_groups:
        excluded_lower = {
            str(pg).strip().casefold()
            for pg in exclude_part_groups
            if str(pg).strip()
        }
        state_df = state_df[
            ~state_df["_part_norm"].str.casefold().isin(excluded_lower)
        ]

    # Aggregate in case df_state_recs contains multiple entries per Part_Group
    agg_df = (
        state_df.groupby("_part_norm", as_index=False)["Quantity_Sold"]
        .sum()
        .sort_values(by="Quantity_Sold", ascending=False, kind="mergesort")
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
    agg_df["Quantity_Sold"] = agg_df["Quantity_Sold"].round(2)

    return agg_df[output_columns]

def leading_state_materials(
    df_state_recs: pd.DataFrame,
    top_n: int = 20,
) -> pd.DataFrame:
    """
    Fetch the leading Part Groups across all states, sorted in descending order of Quantity_Sold
    (highest Quantity_Sold at the top) and ranked 1..N.

    Expected df_state_recs columns:
    State, Part_Group, Quantity_Sold """
    
    output_columns = ["State", "Rank", "Part_Group", "Quantity_Sold"]

    if df_state_recs is None or df_state_recs.empty:
        return pd.DataFrame(columns=output_columns)

    state_df = df_state_recs.copy()
    state_df["Quantity_Sold"] = pd.to_numeric(
        state_df["Quantity_Sold"], errors="coerce"
    ).fillna(0)
    state_df["_part_norm"] = state_df["Part_Group"].astype(str).str.strip()
    state_df = state_df[state_df["_part_norm"] != ""]

    agg_df = (
        state_df.groupby(["State", "_part_norm"], as_index=False)["Quantity_Sold"]
        .sum()
        .sort_values(by="Quantity_Sold", ascending=False, kind="mergesort")
        .head(top_n)
        .reset_index(drop=True)
    )

    if agg_df.empty:
        return agg_df[output_columns]

    agg_df["Rank"] = range(1, len(agg_df) + 1)
    agg_df["Part_Group"] = agg_df["_part_norm"]
    agg_df["Quantity_Sold"] = agg_df["Quantity_Sold"].round(2)

    return agg_df[output_columns]


if __name__ == "__main__":
    # Example usage
    print("This module provides recommendation functions and is not intended to be run directly.")