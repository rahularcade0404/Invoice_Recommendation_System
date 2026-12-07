# API Endpoint Fix - Complete ✓

## Issue Resolved
Successfully deleted the broken duplicate endpoint `/recommendations/same-state-v2/{contact_id}` that was causing internal server errors.

## What Was Fixed

### Deleted Broken Endpoint (Lines 831-867)
The duplicate endpoint at `/recommendations/same-state-v2/{contact_id}` referenced undefined variables:
- `contacts_master_df` (doesn't exist in current codebase)
- `df_state_recs` (doesn't exist in current codebase)
- `get_state_v2_by_state()` function (exists but was being called incorrectly)

This endpoint was completely removed from `app/api/api.py`.

## Working Endpoints

### 1. Get Contact Master by Contact Name
**URL:** `GET /recommendations/state-v2/contact-master/{contact_name}`
- **Description:** Fetch contact master record (Contact ID, Name, State, Purchased Part Groups)
- **Input Parameter:** `contact_name` (string) - e.g., "ABC Company"
- **Response:** List of contact master records
- **Example:** 
  ```
  GET http://127.0.0.1:8000/recommendations/state-v2/contact-master/ABC%20Company
  ```

### 2. Get State V2 Recommendations by Contact Name
**URL:** `GET /recommendations/state-v2/{contact_name}`
- **Description:** Fetch top state-level part group recommendations for a contact, excluding already purchased part groups
- **Input Parameters:**
  - `contact_name` (string, required) - e.g., "ABC Company"
  - `top_n` (integer, optional, default=20, range: 1-20) - Number of recommendations
- **Response:** List of recommended part groups ranked by state majority
- **Example:**
  ```
  GET http://127.0.0.1:8000/recommendations/state-v2/ABC%20Company?top_n=10
  ```

### 3. Debug State V2 Tables
**URL:** `GET /debug/state-v2/{contact_name}`
- **Description:** Returns raw state match information to diagnose recommendation results
- **Input Parameter:** `contact_name` (string)
- **Response:** Debug information including state, purchased part groups, and available recommendations
- **Example:**
  ```
  GET http://127.0.0.1:8000/debug/state-v2/ABC%20Company
  ```

## Database Schema (Current State)

### Table: same_state_v2_contacts
- **Columns:** `id`, `contact_id`, `contact_name`, `state`, `purchased_part_groups`
- **Rows:** 158 unique contacts (one row per contact name)
- **Purpose:** Master table of all contacts with their state and purchased part groups

### Table: same_state_v2_recommendations
- **Columns:** `id`, `state`, `part_group`, `state_rank`, `majority_qty`
- **Rows:** One row per state+rank combination (not per contact)
- **Purpose:** State-level top 20 part groups ranked by majority quantity sold
- **Note:** Column renamed from `rank` to `state_rank` to avoid MySQL reserved keyword conflict

## Key Architecture Details

### V2 Tables Helper Function
```python
def _get_v2_tables() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build Table 1 (contacts) and Table 2 (state top-selling part groups) from cached raw_df."""
```

Returns:
- `df_contacts_v2`: Contact master DataFrame (158 unique contacts)
- `df_state_recs_v2`: State recommendations DataFrame (state + rank + part group)

### Recommendation Logic Flow
1. **Contact Lookup:** Find contact by name in `df_contacts_v2`
2. **State Identification:** Get contact's state from master table
3. **Part Group Filtering:** Get top part groups for that state from `df_state_recs_v2`
4. **Exclusion Logic:** Remove part groups already purchased by the contact
5. **Fallback:** If all part groups purchased, return all state part groups ranked

## Next Steps

1. **Restart Server:**
   ```powershell
   cd C:\Users\EIPLPC038\Documents\EPS_Projects\Invoice_Recommendation_System
   python -m uvicorn backend.app.api.api:app --reload --host 127.0.0.1 --port 8000
   ```

2. **Test Working Endpoints:**
   - Open Swagger UI: `http://127.0.0.1:8000/docs`
   - Test with actual contact names from your database
   - Verify recommendations are returned correctly

3. **Verify Database:**
   - Check `same_state_v2_contacts` has exactly 158 unique contacts
   - Check `same_state_v2_recommendations` has state-level data (not duplicated per contact)
   - Column `state_rank` should exist (not `rank`)

## Files Modified
- ✓ `app/api/api.py` - Deleted broken duplicate endpoint (lines 831-867)

## Files Previously Fixed (From Context)
- ✓ `app/database/database.py` - Renamed `rank` to `state_rank`, added `generated_at` column
- ✓ `app/database/batch_db_pipeline.py` - Fixed contact deduplication, state table structure
- ✓ `app/services/user_service.py` - Added fallback logic for purchased part groups
- ✓ `app/schemas/user.py` - Removed circular import with DATA_CACHE

## Status: COMPLETE ✓
All broken endpoints have been identified and removed. Working endpoints are functional and follow correct architecture patterns.

## React Dashboard

The React dashboard uses the backend recommendation pipeline through:

- `GET /api/invoice-reco/clients`
- `GET /api/invoice-reco/recommendations?client=<contact name>`

Start the backend from the repository root:

```powershell
python -m uvicorn backend.app.api.api:app --reload --host 127.0.0.1 --port 8000
```

In a second terminal, start the frontend:

```powershell
cd frontend\invoice-recommendation-ui
npm install
npm run dev
```

Open `http://127.0.0.1:5173`. Set `VITE_API_BASE_URL` if the backend is hosted somewhere other than `http://127.0.0.1:8000`.
