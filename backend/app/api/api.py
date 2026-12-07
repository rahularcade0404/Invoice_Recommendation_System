import asyncio
from contextlib import asynccontextmanager
from difflib import SequenceMatcher, get_close_matches
from functools import partial
import logging
import os
from pathlib import Path
import re
from typing import List
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import uvicorn
import pandas as pd
from sqlalchemy import Float, cast, func
from sqlalchemy.orm import Session

# Import recommendation engine logic
from backend.app.services import recommendation_service
from backend.app.services.recommendation_service import (
    get_state_v2_by_state,
    leading_state_materials,
    recommend_products_item_based,
    recommend_majority_bought_products,
    recommend_state_majority_products,
    get_state_v2_by_state2
)
from backend.app.services.user_service import get_same_state_v2_contact_master, same_state_v2

from backend.app.schemas.user import (
    CollaborativeRecommendationOut,
    PersonalRecommendation,
    StateRecommendation,
)
# api/invoice_reco.py
from fastapi import APIRouter, Depends, HTTPException, Query
from backend.app.database.batch_db_pipeline import batch_generate_and_save_to_db
from backend.app.invoice_recommendation_project.data_preprocessing import load_and_preprocess_data
from backend.app.invoice_recommendation_project.matrix_construction import build_user_item_matrix
from backend.app.invoice_recommendation_project.cosine_similarity import (
    compute_similarity_matrices,
)
from backend.app.database.database import (
    MajorityReorderRecommendation,
    SavedRecommendation,
    StateRecommendation as StateRecommendationRecord,
    SameStateV2Recommendation as SameStateV2RecommendationRecord,
    get_db,
    init_db,
)

@asynccontextmanager
async def lifespan(_app: FastAPI):
    await load_pipeline_data()
    yield


# Initialize FastAPI App
app = FastAPI(
    title="Invoice Data  Recommendation System API",
    description="Asynchronous ASGI API providing Collaborative Filtering, Reorder Analytics, and Regional State Recommendations.",
    version="1.0.0",
    lifespan=lifespan,
)

cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "API_CORS_ORIGINS",
        "http://localhost:3000,http://localhost:5173,http://127.0.0.1:3000,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files and templates
BASE_DIR = Path(__file__).resolve().parents[2]
STATIC_DIR = BASE_DIR / "app" / "static"
TEMPLATES_DIR = BASE_DIR / "app" / "templates"

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
else:
    logging.getLogger(__name__).warning(
        "Static assets directory does not exist; /static is unavailable: %s",
        STATIC_DIR,
    )
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# Global Data Cache
DATA_CACHE = {}


def _get_v2_tables() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build Table 1 (contacts) and Table 2 (state top-selling part groups) from cached raw_df.

    Contact_ID is sourced from the 'MD' column (format: '29883 - Dealer-33'),
    which is unique per dealer/transaction group. Falls back to Contact Name if absent.
    """
    raw_df = DATA_CACHE["raw_df"].copy()

    # Use MD as the unique contact identifier (falls back to Contact Name if missing)
    if "MD" in raw_df.columns:
        contact_id_series = (
            raw_df["MD"].astype(str).str.strip()
            .where(
                raw_df["MD"].notna() & (raw_df["MD"].astype(str).str.casefold() != "nan"),
                other=raw_df["Contact Name"].astype(str).str.strip(),
            )
        )
    else:
        contact_id_col = "Contact ID" if "Contact ID" in raw_df.columns else "Contact Name"
        contact_id_series = raw_df[contact_id_col].astype(str).str.strip()

    state_col = (
        "Customer State Name" if "Customer State Name" in raw_df.columns else "State"
    )
    part_group_col = "Part Group" if "Part Group" in raw_df.columns else "Material"

    df_contacts = pd.DataFrame(
        {
            "Contact_ID": contact_id_series,
            "Contact_Name": raw_df["Contact Name"].astype(str).str.strip(),
            "State": raw_df[state_col].astype(str).str.strip(),
            "Purchased_Part_Groups": raw_df[part_group_col].astype(str).str.strip(),
        }
    )

    df_state_recs = (
        raw_df.assign(
            _state=raw_df[state_col].astype(str).str.strip(),
            _part_group=raw_df[part_group_col].astype(str).str.strip(),
            _qty=pd.to_numeric(raw_df["Quantity"], errors="coerce").fillna(0),
        )
        .groupby(["_state", "_part_group"], as_index=False)
        .agg(Quantity_Sold=("_qty", "sum"))
        .rename(columns={"_state": "State", "_part_group": "Part_Group"})
    )

    return df_contacts, df_state_recs


def resolve_contact_name(requested_name: str, available_names) -> str:
    """Resolve a contact by trimmed, case-insensitive name or return suggestions."""
    contacts = list(dict.fromkeys(str(name).strip() for name in available_names))
    contacts_by_normalized_name = {
        name.casefold(): name for name in contacts if name
    }
    normalized_request = requested_name.strip().casefold()
    matched_name = contacts_by_normalized_name.get(normalized_request)
    if matched_name:
        return matched_name

    requested_terms = normalized_request.split()

    def shared_term_count(normalized_name: str) -> int:
        available_terms = normalized_name.split()
        return sum(
            any(
                requested_term == available_term
                or (
                    len(requested_term) >= 4
                    and available_term.startswith(requested_term[:4])
                )
                or (
                    len(available_term) >= 4
                    and requested_term.startswith(available_term[:4])
                )
                for available_term in available_terms
            )
            for requested_term in requested_terms
        )

    ranked_suggestions = sorted(
        (
            name
            for name in contacts_by_normalized_name
            if shared_term_count(name) > 0
        ),
        key=lambda name: (
            -shared_term_count(name),
            -SequenceMatcher(None, normalized_request, name).ratio(),
        ),
    )
    fuzzy_suggestions = get_close_matches(
        normalized_request,
        list(contacts_by_normalized_name),
        n=5,
        cutoff=0.4,
    )
    suggested_names = list(dict.fromkeys(ranked_suggestions + fuzzy_suggestions))[:5]
    raise HTTPException(
        status_code=404,
        detail={
            "message": f"Contact '{requested_name}' was not found in the invoice data.",
            "suggestions": [
                contacts_by_normalized_name[name] for name in suggested_names
            ],
        },
    )

FILES_DIR = BASE_DIR / "app" / "files"
DEFAULT_WORKBOOK = (
    FILES_DIR / "Invoice_wise_detail_consolidated.xlsx"
    if (FILES_DIR / "Invoice_wise_detail_consolidated.xlsx").is_file()
    else FILES_DIR / "Invoice_wise_detail_august.xlsx")
DATA_FILE = Path(os.getenv("INVOICE_DATA_FILE", DEFAULT_WORKBOOK)).resolve()


async def refresh_database_recommendations(raw_df):
    """Refresh persisted recommendations without blocking API startup."""
    loop = asyncio.get_running_loop()
    try:
        await loop.run_in_executor(
            None,
            batch_generate_and_save_to_db,
            raw_df,
        )
    except Exception as exc:
        print(f"Database recommendation refresh failed: {exc}")


async def load_pipeline_data():
    """Asynchronous startup event to load datasets and pre-compute user-item similarity matrices into memory."""
    init_db()
    file_path = str(DATA_FILE)

    if not DATA_FILE.is_file():
        raise FileNotFoundError(
            f"Invoice workbook not found: {DATA_FILE}. "
            "Set INVOICE_DATA_FILE to the workbook's full path."
        )

    loop = asyncio.get_running_loop()
    raw_df = await loop.run_in_executor(
        None, load_and_preprocess_data, file_path
    )

    for col in [
        "Contact Name",
        "Material",
        "Material Desc",
        "Part Group",
        "Customer State Name",
        "MD",
        "Month",
    ]:
        if col in raw_df.columns:
            raw_df[col] = raw_df[col].astype(str).str.strip()

    user_item_df = (
        raw_df.groupby(
            ["Contact Name", "Material"],
            as_index=False,
        )
        .agg(Quantity=("Quantity", "sum"))
    )

    user_item_matrix = build_user_item_matrix(user_item_df)
    (
        part_group_month_sim_df,
        part_group_state_sim_df,
        material_part_group_sim_df,
    ) = compute_similarity_matrices(raw_df, user_item_matrix)

    DATA_CACHE["raw_df"] = raw_df
    DATA_CACHE["user_item_matrix"] = user_item_matrix
    DATA_CACHE["part_group_month_sim_df"] = part_group_month_sim_df
    DATA_CACHE["part_group_state_sim_df"] = part_group_state_sim_df
    DATA_CACHE["material_part_group_sim_df"] = material_part_group_sim_df

    asyncio.create_task(refresh_database_recommendations(raw_df.copy()))

router = APIRouter(prefix="/api/invoice-reco", tags=["invoice-reco"])


@router.get("/clients")
def clients():
    if "raw_df" not in DATA_CACHE:
        raise HTTPException(status_code=503, detail="Pipeline data not initialized.")

    df_contacts, _ = _get_v2_tables()
    contacts = df_contacts[
        df_contacts["Contact_Name"].astype(str).str.strip().ne("")
        & df_contacts["Contact_Name"].astype(str).str.casefold().ne("nan")
    ]
    results = []
    for name, rows in contacts.groupby("Contact_Name", sort=False):
        states = rows["State"].dropna().astype(str).str.strip()
        states = states[(states != "") & (states.str.casefold() != "nan")]
        results.append(
            {"name": name, "state": states.mode().iloc[0] if not states.empty else ""}
        )
    return sorted(results, key=lambda contact: contact["name"].casefold())


@router.get("/recommendations")
def recommendations(client: str = Query(..., min_length=1)):
    required_cache = (
        "raw_df",
        "user_item_matrix",
        "material_part_group_sim_df",
    )
    missing = [key for key in required_cache if key not in DATA_CACHE]
    if missing:
        raise HTTPException(
            status_code=503,
            detail=f"Recommendation pipeline is not ready; missing: {', '.join(missing)}.",
        )

    raw_df = DATA_CACHE["raw_df"]
    df_contacts, df_state_recs = _get_v2_tables()
    resolved_client = resolve_contact_name(
        client, df_contacts["Contact_Name"].dropna().unique()
    )
    contact_master = recommendation_service.same_state_v2(
        contact_name=resolved_client,
        df_contacts=df_contacts,
    )
    if contact_master.empty:
        raise HTTPException(
            status_code=404,
            detail=f"No state information found for client '{resolved_client}'.",
        )
    state = str(contact_master["State"].iloc[0]).strip()
    purchased_part_groups = [
        group.strip()
        for group in str(contact_master["Purchased_Part_Groups"].iloc[0]).split(",")
        if group.strip()
    ]
    same_state_table = get_state_v2_by_state(
        state=state,
        df_state_recs=df_state_recs,
        top_n=12,
        purchased_part_groups=purchased_part_groups,
    )

    collaborative_recs = recommend_products_item_based(
        resolved_client,
        DATA_CACHE["user_item_matrix"],
        DATA_CACHE["material_part_group_sim_df"],
        top_n=12,
    )
    catalog = (
        raw_df.dropna(subset=["Material", "Part Group", "Material Desc"])
        .groupby(["Material", "Part Group", "Material Desc"], as_index=False)
        .agg(Catalog_Quantity=("Quantity", "sum"))
        .sort_values("Catalog_Quantity", ascending=False)
        .drop_duplicates(subset=["Material"])
    )
    collaborative_recs = collaborative_recs.merge(catalog, on="Material", how="left")
    collaborative = [
        {
            "material": f"{row['Material']} - {row['Material Desc']}",
            "partGroup": row["Part Group"],
            "value": float(row["Score"]),
            "valueLabel": "Recommendation score",
            "valueFormat": "percent",
            "cosineSimilarity": float(row["Cosine Similarity"]),
        }
        for _, row in collaborative_recs.dropna(
            subset=["Part Group", "Material Desc"]
        ).iterrows()
    ]

    majority_recs = recommend_majority_bought_products(
        resolved_client, raw_df, top_n=12
    )
    majority_reorder = [
        {
            "material": f"{row['Material']} - {row['Material Desc']}",
            "partGroup": row["Recommended Part Group"],
            "valueLabel": "Suggested quantity",
            "value": float(row["Recommended Quantity"]),
            "previouslyBoughtQuantity": float(row["Previously Bought Quantity"]),
            "recommendationScore": float(row["Recommendation Score"]),
        }
        for _, row in majority_recs.iterrows()
    ]

    state_quantities = pd.to_numeric(
        df_state_recs.loc[
            df_state_recs["State"].astype(str).str.strip().str.casefold()
            == state.casefold(),
            "Quantity_Sold",
        ],
        errors="coerce",
    )
    max_state_quantity = state_quantities.max()
    same_state = [
        {
            "material": row["Part_Group"],
            "partGroup": row["Part_Group"],
            "value": float(row["Quantity_Sold"]),
            "valueLabel": "State quantity sold",
            "recommendationScore": (
                float(row["Quantity_Sold"]) / float(max_state_quantity) * 100
                if pd.notna(max_state_quantity) and max_state_quantity > 0
                else 0.0
            ),
        }
        for _, row in same_state_table.iterrows()
    ]

    state_col = (
        "Customer State Name" if "Customer State Name" in raw_df.columns else "State"
    )
    material_col = "Material" if "Material" in raw_df.columns else "Part Group"
    state_rows = raw_df[
        raw_df[state_col].astype(str).str.strip().str.casefold() == state.casefold()
    ].copy()
    state_rows["Quantity"] = pd.to_numeric(state_rows["Quantity"], errors="coerce").fillna(0)
    state_materials = (
        state_rows.groupby([material_col, "Part Group"], as_index=False)
        .agg(totalQty=("Quantity", "sum"))
        .sort_values("totalQty", ascending=False)
        .head(10)
    )
    material_descriptions = {}
    if "Material Desc" in state_rows.columns:
        material_descriptions = (
            state_rows.dropna(subset=["Material Desc"])
            .groupby(material_col)["Material Desc"]
            .first()
            .to_dict()
        )
    state_total = float(state_rows["Quantity"].sum())
    state_top = [
        {
            "state": state,
            "material": str(row[material_col]),
            "materialDesc": str(material_descriptions.get(row[material_col], "")),
            "partGroup": str(row["Part Group"]),
            "totalQty": float(row["totalQty"]),
            "sharePct": float(row["totalQty"] / state_total * 100)
            if state_total
            else 0.0,
        }
        for _, row in state_materials.iterrows()
    ]
    state_group_rows = state_rows.dropna(subset=["Part Group"]).copy()
    state_group_rows["Part Group"] = state_group_rows["Part Group"].astype(str).str.strip()
    state_group_rows = state_group_rows[state_group_rows["Part Group"] != ""]
    state_part_groups = (
        state_group_rows.groupby("Part Group", as_index=False)
        .agg(totalQty=("Quantity", "sum"))
        .sort_values("totalQty", ascending=False, kind="stable")
        .head(7)
    )
    state_part_groups = [
        {
            "state": state,
            "partGroup": str(row["Part Group"]),
            "totalQty": float(row["totalQty"]),
            "sharePct": float(row["totalQty"] / state_total * 100)
            if state_total
            else 0.0,
        }
        for _, row in state_part_groups.iterrows()
    ]

    return {
        "state": state,
        "collaborative": collaborative,
        "majorityReorder": majority_reorder,
        "sameState": same_state,
        "sameStateContact": contact_master.to_dict(orient="records"),
        "sameStateTable": same_state_table.to_dict(orient="records"),
        "stateTop": state_top,
        "statePartGroups": state_part_groups,
    }


app.include_router(router)
# API Endpoints
@app.get("/health")
async def health_check():
    required_cache_keys = (
        "raw_df",
        "user_item_matrix",
        "part_group_month_sim_df",
        "part_group_state_sim_df",
        "material_part_group_sim_df",
    )
    missing_keys = [key for key in required_cache_keys if key not in DATA_CACHE]

    if missing_keys:
        raise HTTPException(
            status_code=503,
            detail={
                "status": "not_ready",
                "message": "Recommendation data is not ready.",
                "missing": missing_keys,
            },
        )

    return {
        "status": "healthy",
        "message": "Recommendation Engine API is ready.",
        "customers": len(DATA_CACHE["user_item_matrix"].index),
        "records": len(DATA_CACHE["raw_df"]),
    }


@app.get("/dashboard")
async def dashboard_home(request: Request):
    """Render the main dashboard page."""
    if "raw_df" not in DATA_CACHE:
        metrics = {"dealers": 0, "invoice_lines": 0, "part_groups": 0, "states": 0}
        contacts = []
        default_contact = None
    else:
        raw_df = DATA_CACHE["raw_df"]
        metrics = {
            "dealers": raw_df["Contact Name"].nunique() if "Contact Name" in raw_df.columns else 0,
            "invoice_lines": len(raw_df),
            "part_groups": raw_df["Part Group"].nunique() if "Part Group" in raw_df.columns else 0,
            "states": raw_df["Customer State Name"].nunique() if "Customer State Name" in raw_df.columns else 0,
        }
        contacts = sorted(raw_df["Contact Name"].dropna().unique().tolist()) if "Contact Name" in raw_df.columns else []
        default_contact = contacts[0] if contacts else None
    
    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "metrics": metrics,
            "contacts": contacts,
            "default_contact": default_contact,
        }
    )


@app.get("/dashboard/recommendations")
async def dashboard_recommendations(request: Request, customer: str = Query(...), top_n: int = Query(5, ge=1, le=10)):
    """Fetch and render recommendations for the dashboard."""
    if "raw_df" not in DATA_CACHE:
        return templates.TemplateResponse(
            "partials/recommendation.html",
            {"request": request, "error": "Pipeline data not initialized.", "tables": [], "popularity": None}
        )
    
    try:
        resolved_customer = resolve_contact_name(customer, DATA_CACHE["raw_df"]["Contact Name"].dropna().unique())
    except HTTPException as exc:
        return templates.TemplateResponse(
            "partials/recommendation.html",
            {"request": request, "error": exc.detail, "tables": [], "popularity": None}
        )
    
    # Fetch recommendations
    loop = asyncio.get_event_loop()
    
    # Collaborative recommendations
    try:
        collab_recs = await loop.run_in_executor(
            None,
            recommend_products_item_based,
            resolved_customer,
            DATA_CACHE["user_item_matrix"],
            DATA_CACHE["material_part_group_sim_df"],
            top_n,
            0.10,
        )
        if not collab_recs.empty:
            catalog = (
                DATA_CACHE["raw_df"]
                .dropna(subset=["Material", "Part Group", "Material Desc"])
                .groupby(["Material", "Part Group", "Material Desc"], as_index=False)
                .agg(Catalog_Quantity=("Quantity", "sum"))
                .sort_values("Catalog_Quantity", ascending=False)
                .drop_duplicates(subset=["Material"])
                [["Material", "Part Group", "Material Desc"]]
            )
            collab_recs = collab_recs.merge(catalog, on="Material", how="left")
            collab_recs = collab_recs[["Part Group", "Material Desc", "Material", "Score"]]
            collab_recs["Recommendation Score"] = collab_recs["Score"].map(lambda s: f"{s:.2f}%")
    except:
        collab_recs = pd.DataFrame()
    
    # Majority reorders
    try:
        majority_recs = await loop.run_in_executor(
            None,
            recommend_majority_bought_products,
            resolved_customer,
            DATA_CACHE["raw_df"],
            top_n,
        )
        if not majority_recs.empty:
            majority_recs["Recommendation Score"] = majority_recs["Recommendation Score"].map(lambda s: f"{s:.2f}%")
            majority_recs["Part Group"] = majority_recs["Recommended Part Group"]
    except:
        majority_recs = pd.DataFrame()
    
    # State recommendations
    try:
        state_recs = await loop.run_in_executor(
            None,
            partial(
                recommend_state_majority_products,
                resolved_customer,
                DATA_CACHE["raw_df"],
                top_n=top_n,
            ),
        )
        if not state_recs.empty:
            state_recs = state_recs.rename(columns={"Quantity": "Previously Bought Qty"})
            state_recs["Recommendation Score"] = state_recs["Recommendation Score"].map(lambda score: f"{score:.2f}%")
    except:
        state_recs = pd.DataFrame()
    
    # Build tables for template
    tables = []
    
    if not collab_recs.empty:
        tables.append({
            "title": "AI Collaborative Filtering Cross-Sell",
            "columns": ["Part Group", "Material Desc", "Material", "Recommendation Score"],
            "rows": collab_recs.to_dict(orient="records")
        })
    
    if not majority_recs.empty:
        tables.append({
            "title": "Personal Majority-Bought Product Reorders",
            "columns": ["Part Group", "Material", "Material Desc", "Previously Bought Quantity", "Recommended Quantity", "Recommendation Score"],
            "rows": majority_recs.to_dict(orient="records")
        })
    
    if not state_recs.empty:
        tables.append({
            "title": "Regional State-Level Majority Recommendations",
            "columns": ["Part Group", "Previously Bought Qty", "Recommended Quantity", "Recommendation Score"],
            "rows": state_recs.to_dict(orient="records")
        })
    
    # Build popularity charts (simplified for now)
    popularity = None
    
    return templates.TemplateResponse(
        "partials/recommendation.html",
        {
            "request": request,
            "customer": resolved_customer,
            "tables": tables,
            "popularity": popularity,
            "error": None,
        }
    )


@app.get("/debug/state-v2/{contact_name}", summary="Debug: Inspect V2 tables for a contact")
def debug_state_v2(contact_name: str):
    """Returns raw state match info to diagnose empty recommendation results."""
    if "raw_df" not in DATA_CACHE:
        raise HTTPException(status_code=503, detail="Pipeline data not initialized.")
    df_contacts, df_state_recs = _get_v2_tables()
    name_rows = df_contacts[
        df_contacts["Contact_Name"].astype(str).str.strip().str.casefold()
        == contact_name.strip().casefold()
    ]
    if name_rows.empty:
        return {"error": f"Contact '{contact_name}' not found in df_contacts"}
    state = str(name_rows["State"].iloc[0]).strip()
    state_rows = df_state_recs[
        df_state_recs["State"].astype(str).str.strip().str.casefold() == state.casefold()
    ]
    return {
        "contact_name": contact_name,
        "resolved_state": state,
        "df_contacts_rows": len(name_rows),
        "df_state_recs_rows_for_state": len(state_rows),
        "all_states_in_df_state_recs": sorted(df_state_recs["State"].unique().tolist()),
        "part_groups_for_state": state_rows["Part_Group"].tolist(),
        "purchased_part_groups": name_rows["Purchased_Part_Groups"].tolist(),
    }


@app.get(
    "/recommendations/collaborative/{customer_id}",
    response_model=List[CollaborativeRecommendationOut],
)
async def get_collaborative_recommendations(
    customer_id: str,
    top_n: int = Query(3, ge=1, le=10),
    min_threshold: float = Query(0.10, ge=0.0, le=0.5),
):
    """Fetches AI Collaborative Filtering Cross-Sell recommendations."""
    if "user_item_matrix" not in DATA_CACHE:
        raise HTTPException(status_code=503, detail="Pipeline data not initialized.")

    resolved_customer_id = resolve_contact_name(
        customer_id, DATA_CACHE["user_item_matrix"].index
    )

    loop = asyncio.get_event_loop()
    recs = await loop.run_in_executor(
        None,
        recommend_products_item_based,
        resolved_customer_id,
        DATA_CACHE["user_item_matrix"],
        DATA_CACHE["material_part_group_sim_df"],
        top_n,
        min_threshold,
    )

    if recs.empty:
        return []

    catalog = (
        DATA_CACHE["raw_df"]
        .dropna(subset=["Material", "Part Group", "Material Desc"])
        .groupby(["Material", "Part Group", "Material Desc"], as_index=False)
        .agg(Catalog_Quantity=("Quantity", "sum"))
        .sort_values("Catalog_Quantity", ascending=False)
        .drop_duplicates(subset=["Material"])
        [["Material", "Part Group", "Material Desc"]]
    )
    recs = recs.merge(catalog, on="Material", how="left")
    recs = recs[["Part Group", "Material Desc", "Material", "Score"]]

    recs["Recommendation Score"] = recs["Score"].map(lambda s: f"{s:.2f}%")
    return recs.to_dict(orient="records")


@app.get(
    "/recommendations/majority/{customer_id}",
    response_model=List[PersonalRecommendation],
)
async def get_majority_reorders(customer_id: str, top_n: int = Query(3, ge=1, le=10)):
    """Fetches personal majority-bought product reorder recommendations."""
    if "raw_df" not in DATA_CACHE:
        raise HTTPException(status_code=503, detail="Pipeline data not initialized.")

    resolved_customer_id = resolve_contact_name(
        customer_id, DATA_CACHE["raw_df"]["Contact Name"].dropna().unique()
    )

    loop = asyncio.get_event_loop()
    recs = await loop.run_in_executor(
        None,
        recommend_majority_bought_products,
        resolved_customer_id,
        DATA_CACHE["raw_df"],
        top_n,
    )

    if recs.empty:
        return []

    recs["Recommendation Score"] = recs["Recommendation Score"].map(lambda s: f"{s:.2f}%")
    # Add "Part Group" column with same value as "Recommended Part Group"
    recs["Part Group"] = recs["Recommended Part Group"]
    return recs.to_dict(orient="records")


@app.get(
    "/recommendations/state/{customer_id}",
    response_model=List[StateRecommendation],
)
async def get_state_recommendations(
    customer_id: str,
    top_n: int = Query(3, ge=1, le=10),
):
    """Fetches regional state-level majority recommendations."""
    if "raw_df" not in DATA_CACHE:
        raise HTTPException(status_code=503, detail="Pipeline data not initialized.")

    loop = asyncio.get_event_loop()
    recs = await loop.run_in_executor(
        None,
        partial(
            recommend_state_majority_products,
            customer_id,
            DATA_CACHE["raw_df"],
            top_n=top_n,
        ),
    )

    if recs.empty:
        customer_exists = (
            DATA_CACHE["raw_df"]["Contact Name"]
            .astype(str)
            .str.strip()
            .str.casefold()
            .eq(customer_id.strip().casefold())
            .any()
        )
        if not customer_exists:
            raise HTTPException(
                status_code=404,
                detail=f"Contact '{customer_id}' was not found in the invoice data.",
            )
        return []

    recs = recs.rename(columns={"Quantity": "Previously Bought Qty"})
    recs["Recommendation Score"] = recs["Recommendation Score"].map(lambda score: f"{score:.2f}%")

    return recs.to_dict(orient="records")


@app.get("/db/recommendations/{contact_name}")
async def get_saved_recommendations_from_db(
    contact_name: str, db: Session = Depends(get_db)
):
    """Fetch pre-computed recommendations stored for a contact."""
    normalized_contact = contact_name.strip().lower()
    collaborative_results = (
        db.query(SavedRecommendation)
        .filter(func.lower(SavedRecommendation.contact_name) == normalized_contact)
        .filter(SavedRecommendation.engine_type == "Collaborative")
        .order_by(SavedRecommendation.id)
        .all()
    )
    majority_results = (
        db.query(MajorityReorderRecommendation)
        .filter(func.lower(MajorityReorderRecommendation.contact_name) == normalized_contact)
        .order_by(MajorityReorderRecommendation.id)
        .all()
    )
    state_results = (
        db.query(StateRecommendationRecord)
        .filter(func.lower(StateRecommendationRecord.contact_name) == normalized_contact)
        .order_by(
            cast(
                func.replace(StateRecommendationRecord.recommendation_score, "%", ""),
                Float,
            ).desc()
        )
        .all()
    )

    if not collaborative_results and not majority_results and not state_results:
        raise HTTPException(status_code=404, detail="No stored recommendations found for contact.")

    results = [
        {
            "id": result.id,
            "contact_name": result.contact_name,
            "engine_type": result.engine_type,
            "recommended_part_group": result.recommended_part_group,
            "recommended_qty": result.recommended_qty,
            "recommendation_score": result.recommendation_score,
            "state": result.state,
            "generated_at": result.generated_at,
        }
        for result in collaborative_results
    ]
    results.extend(
        {
            "id": result.id,
            "contact_name": result.contact_name,
            "engine_type": "Majority_Reorder",
            "recommended_part_group": result.recommended_part_group,
            "material": result.material,
            "material_desc": result.material_desc,
            "previously_bought_qty": result.previously_bought_qty,
            "recommended_qty": result.recommended_qty,
            "recommendation_score": result.recommendation_score,
            "state": result.state,
            "generated_at": result.generated_at,
        }
        for result in majority_results
    )
    results.extend(
        {
            "id": result.id,
            "contact_name": result.contact_name,
            "engine_type": "State_Majority",
            "recommended_part_group": result.recommended_part_group,
            "previously_bought_qty": result.previously_bought_qty,
            "recommended_qty": result.recommended_qty,
            "recommendation_score": result.recommendation_score,
            "state": result.state,
            "generated_at": result.generated_at,
        }
        for result in state_results
    )
    return results


@app.get("/recommendations/state/{customer_id}/csv")
async def download_state_recommendations_csv(
    customer_id: str,
    top_n: int = Query(3, ge=1, le=10),
):
    """Fetch state recommendations as a downloadable CSV."""
    if "raw_df" not in DATA_CACHE:
        raise HTTPException(status_code=503, detail="Pipeline data not initialized.")

    loop = asyncio.get_event_loop()
    recs = await loop.run_in_executor(
        None,
        partial(
            recommend_state_majority_products,
            customer_id,
            DATA_CACHE["raw_df"],
            top_n=top_n,
        ),
    )

    if recs.empty:
        raise HTTPException(
            status_code=404, detail="No recommendations found for this contact."
        )

    item_col = (
        "Part Group" if "Part Group" in recs.columns else "Product ID"
    )
    formatted_df = recs.rename(
        columns={
            item_col: "Part Group/Product ID",
            "Customer_Bought_Qty": "Previously Bought Qty",
        }
    )

    if "Recommendation Score" in formatted_df.columns:
        scores = pd.to_numeric(
            formatted_df["Recommendation Score"], errors="coerce"
        ).clip(0, 100)
        formatted_df["Recommendation Score"] = scores.map(
            lambda score: f"{score:.2f}%" if pd.notna(score) else ""
        )

    previous_quantity = "Previously Bought Qty"
    if previous_quantity in formatted_df.columns:
        quantities = pd.to_numeric(formatted_df[previous_quantity], errors="coerce")
        if quantities.dropna().mod(1).eq(0).all():
            formatted_df[previous_quantity] = quantities.astype("Int64")

    csv_content = formatted_df.to_csv(index=False)
    clean_filename = customer_id.replace(" ", "_")
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename=recommendations_{clean_filename}.csv"
        },
    )


@app.get("/recommendations/majority/{customer_id}/csv")
async def download_majority_reorders_csv(
    customer_id: str,
    top_n: int = Query(3, ge=1, le=10),
):
    """Fetch personal repeat-purchase recommendations as a downloadable CSV."""
    if "raw_df" not in DATA_CACHE:
        raise HTTPException(
            status_code=503, detail="Pipeline data not initialized."
        )

    loop = asyncio.get_event_loop()
    recs = await loop.run_in_executor(
        None,
        recommend_majority_bought_products,
        customer_id,
        DATA_CACHE["raw_df"],
        top_n,
    )

    recs["Recommendation Score"] = recs["Recommendation Score"].map(lambda score: f"{score:.2f}%")
    csv_content = recs.to_csv(index=False)
    clean_filename = customer_id.replace(" ", "_")

    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={
            "Content-Disposition": (f"attachment; filename=repeat_purchases_{clean_filename}.csv")
        },
    )


#@app.get("/recommendations/state-v2/{contact_name}", response_model=List[SameStateV2Recommendation])
# async def get_same_state_v2_recommendations(
    # contact_name: str,
    # top_n: int = Query(20, ge=1, le=20),
    # contact_id: str | None = Query(default=None),
# ):
    """Fetch same_state_v2 recommendations for a contact's state, excluding purchased part groups.

    Use `contact_id` to pass the MD value (e.g. '29883 - Dealer-33') for precise lookup
    when a contact name maps to multiple dealers.
    """
    #if "raw_df" not in DATA_CACHE:
    #    raise HTTPException(status_code=503, detail="Pipeline data not initialized.")
# 
    # df_contacts, df_state_recs = _get_v2_tables()
    # resolved_name = resolve_contact_name(contact_name, df_contacts["Contact_Name"].dropna().unique())

    # If no contact_id supplied, try to resolve MD from the data for this contact
    #resolved_contact_id = contact_id
    #if not resolved_contact_id:
    #    md_matches = df_contacts.loc[
    #        df_contacts["Contact_Name"].str.strip().str.casefold() == resolved_name.strip().casefold(),
    #       "Contact_ID",
    #  ].dropna().unique()
    #     resolved_contact_id = str(md_matches[0])

    #loop = asyncio.get_running_loop()
    #recs = await loop.run_in_executor(
    #    None,
    #    partial(
    #        same_state_v2,
    #        resolved_name,
    #       df_contacts,
    #        df_state_recs,
    #        contact_id=resolved_contact_id,
    #        top_n=top_n,
    #    ),
    #)

    #if recs.empty:
    #    return []

    #result = recs.to_dict(orient="records")
    #for row in result:
    #   row["Contact_ID"] = resolved_contact_id
    #return result


#@app.get("/recommendations/state-v2/{contact_name}/csv")
#async def download_same_state_v2_csv(
    #contact_name: str,
    #top_n: int = Query(20, ge=1, le=20),
    #contact_id: str | None = Query(default=None),
#):
    #"""Download same_state_v2 recommendations as a CSV file.

    #Use `contact_id` to pass the MD value (e.g. '29883 - Dealer-33') for precise lookup
    #when a contact name maps to multiple dealers.
    #"""
    #if "raw_df" not in DATA_CACHE:
    #    raise HTTPException(status_code=503, detail="Pipeline data not initialized.")

    #df_contacts, df_state_recs = _get_v2_tables()
    #resolved_name = resolve_contact_name(
    #    contact_name, df_contacts["Contact_Name"].dropna().unique()
    #)

    # Auto-resolve MD if not supplied and contact maps to exactly one dealer
    #resolved_contact_id = contact_id
    #if not resolved_contact_id:
        #md_matches = df_contacts.loc[
            #df_contacts["Contact_Name"].str.strip().str.casefold() == resolved_name.strip().casefold(),
            #"Contact_ID",
        #].dropna().unique()
        #if len(md_matches) == 1:
            #resolved_contact_id = str(md_matches[0])

    #loop = asyncio.get_running_loop()
    #recs = await loop.run_in_executor(
        #None,
        #partial(
            #same_state_v2,
            #resolved_name,
            #df_contacts,
            #df_state_recs,
            #contact_id=resolved_contact_id,
            #top_n=top_n,
        #),
    #)

    #if recs.empty:
    #    raise HTTPException(
    #        status_code=404,
    #        detail=f"No state v2 recommendations found for contact '{contact_name}'.",
    #    )

    #recs.insert(0, "Contact_ID", resolved_contact_id)
    #csv_content = recs.to_csv(index=False)
    #clean_filename = resolved_name.replace(" ", "_")
    #return Response(
    #     content=csv_content,
    #    media_type="text/csv",
    #    headers={"Content-Disposition": f"attachment; filename=same_state_v2_{clean_filename}.csv"},
    #)
    
@app.get("/recommendations/state-v2/contact-master/{contact_name}",
    response_model=list[dict],
    summary="Get Same State V2 Contact Master By Contact Name",
)
def get_same_state_v2_contact_master_endpoint(
    contact_name: str,
):
    if "raw_df" not in DATA_CACHE:
        raise HTTPException(status_code=503, detail="Pipeline data not initialized.")
    try:
        df_contacts_v2, _ = _get_v2_tables()
        master_df = get_same_state_v2_contact_master(
            contact_name=contact_name,
            df_contacts=df_contacts_v2,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if master_df.empty:
        raise HTTPException(status_code=404, detail=f"Contact master record not found for '{contact_name}'.")

    return master_df.to_dict(orient="records")

@app.get("/recommendations/state-v2/contact-master/{contact_name}/csv", response_model=list[dict])
def get_same_state_v2_contact_master_csv(
    contact_name: str,
):
    if "raw_df" not in DATA_CACHE:
        raise HTTPException(status_code=503, detail="Pipeline data not initialized.")
    try:
        df_contacts_v2, _ = _get_v2_tables()
        master_df = get_same_state_v2_contact_master(
            contact_name=contact_name,
            df_contacts=df_contacts_v2,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if master_df.empty:
        raise HTTPException(
            status_code=404,
            detail=f"Contact master record not found for '{contact_name}'.",
        )
    return master_df.to_dict(orient="records")

@app.get("/recommendations/state-v2/{contact_name}",
    response_model=list[dict],
    summary="Get Same State V2 Recommendations By Contact Name",)
def get_same_state_v2_recommendations(
    contact_name: str,
    top_n: int = Query(default=20, ge=1, le=20),
):
    """Fetch top state-level part group recommendations for a contact, excluding purchased part groups."""
    if "raw_df" not in DATA_CACHE:
        raise HTTPException(status_code=503, detail="Pipeline data not initialized.")
    try:
        df_contacts_v2, df_state_recs_v2 = _get_v2_tables()
        resolved_name = resolve_contact_name(contact_name, df_contacts_v2["Contact_Name"].dropna().unique())
        recs = same_state_v2(
            contact_name=resolved_name,
            df_contacts=df_contacts_v2,
            df_state_recs=df_state_recs_v2,
            top_n=top_n,
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if recs.empty:
        raise HTTPException(
            status_code=404,
            detail=f"No state v2 recommendations found for contact '{contact_name}'.",
        )
    return recs.to_dict(orient="records")

def get_same_state_v2_recommendations_csv(
    contact_name: str,
    top_n: int = Query(default=20, ge=1, le=20),
):
    """Download same_state_v2 recommendations as a CSV file."""
    if "raw_df" not in DATA_CACHE:
        raise HTTPException(status_code=503, detail="Pipeline data not initialized.")
    try:
        df_contacts_v2, df_state_recs_v2 = _get_v2_tables()
        resolved_name = resolve_contact_name(contact_name, df_contacts_v2["Contact_Name"].dropna().unique())
        recs = same_state_v2(
            contact_name=resolved_name,
            df_contacts=df_contacts_v2,
            df_state_recs=df_state_recs_v2,
            top_n=top_n,
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if recs.empty:
        raise HTTPException(
            status_code=404,
            detail=f"No state v2 recommendations found for contact '{contact_name}'.",
        )

    csv_content = recs.to_csv(index=False)
    clean_filename = resolved_name.replace(" ", "_")
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=same_state_v2_{clean_filename}.csv"},
    )
@app.get("/recommendations/state-v2/state/{state}",
    response_model=list[dict],
    summary="Get Same State V2 Recommendations By State",)    
def get_same_state_v2_using_state(
    state: str,
    top_n: int = Query(default=20, ge=1, le=20),
):
    """Fetch top state-level part group recommendations for a given state."""
    if "raw_df" not in DATA_CACHE:
        raise HTTPException(status_code=503, detail="Pipeline data not initialized.")
    try:
        _, df_state_recs_v2 = _get_v2_tables()
        state_recs = df_state_recs_v2[
            df_state_recs_v2["State"].astype(str).str.strip().str.casefold()
            == state.strip().casefold()
        ]
        recs = leading_state_materials(
            df_state_recs=state_recs,
            top_n=top_n,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if recs.empty:
        raise HTTPException(
            status_code=404,
            detail=f"No state v2 recommendations found for state '{state}'.",
        )
    return recs.to_dict(orient="records")

# ASGI Runner Block
if __name__ == "__main__":
    uvicorn.run("backend.app.api.api:app", host="127.0.0.1", port=8000, reload=True)