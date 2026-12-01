# State V2 Filter Fix - Complete ✓

## Issue Description
When a contact had purchased ALL top 20 part groups in their state, the `/recommendations/state-v2/{contact_name}` endpoint was returning all 20 part groups instead of returning an empty list or "No recommendations found" error.

**Example:**
- Contact: "Stark Distributors"
- Purchased Part Groups: BRAKE PARTS, BRAKE FLUID, LUBES (all top 3 in Delhi state)
- Expected: Empty recommendations or 404 error
- Actual (Before Fix): Returned all 3 part groups that were already purchased

## Root Cause
In `app/services/user_service.py`, the `get_same_state_v2_state_top_selling()` function had a fallback mechanism at lines 263-265:

```python
# Fallback: if all state part groups have been purchased, return all ranked (no exclusion)
if filtered_df.empty:
    filtered_df = state_df.copy()
```

This fallback was returning ALL state part groups when the filtered list (after excluding purchased items) was empty.

## Solution
Changed the fallback behavior to return an empty DataFrame when all part groups have been purchased:

```python
# If all state part groups have been purchased, return empty DataFrame
if filtered_df.empty:
    return pd.DataFrame(columns=output_columns)
```

## Expected Behavior After Fix

### Case 1: Contact Has NOT Purchased All Part Groups
**Contact:** "ABC Company"
**State:** "Maharashtra"
**Purchased:** BRAKE PARTS, LUBES (2 out of top 20)
**Response:** Returns remaining 18 part groups ranked 1-18

### Case 2: Contact HAS Purchased All Part Groups
**Contact:** "Stark Distributors"
**State:** "Delhi"
**Purchased:** BRAKE PARTS, BRAKE FLUID, LUBES (all 3 top part groups in Delhi)
**Response:** 
```json
{
  "detail": "No state v2 recommendations found for contact 'Stark Distributors'."
}
```
**Status Code:** 404 Not Found

## Logic Flow

1. **Get Contact's State:** Identify which state the contact belongs to
2. **Get Contact's Purchased Part Groups:** Parse the comma-separated list
3. **Get State's Top 20 Part Groups:** Ranked by quantity sold in that state
4. **Filter Out Purchased:** Exclude any part group the contact already bought
5. **Check If Empty:**
   - ✅ **If recommendations remain:** Return ranked list (1 to N)
   - ❌ **If no recommendations left:** Return empty DataFrame → API returns 404

## Files Modified
- ✓ `app/services/user_service.py` - Fixed `get_same_state_v2_state_top_selling()` fallback logic

## Testing

### Test Endpoint
```bash
curl -X GET "http://127.0.0.1:8000/recommendations/state-v2/Stark%20Distributors?top_n=20"
```

### Expected Results

**Before Fix:**
```json
[
  {"State": "Delhi", "Rank": 1, "Part_Group": "BRAKE PARTS", "Quantity_Sold": 50000},
  {"State": "Delhi", "Rank": 2, "Part_Group": "BRAKE FLUID", "Quantity_Sold": 158120},
  {"State": "Delhi", "Rank": 3, "Part_Group": "LUBES", "Quantity_Sold": 8766}
]
```
(Returns items they already purchased ❌)

**After Fix:**
```json
{
  "detail": "No state v2 recommendations found for contact 'Stark Distributors'."
}
```
Status: 404 Not Found ✅

## Related Endpoints
This fix affects the following endpoints:

1. **`GET /recommendations/state-v2/{contact_name}`**
   - Main endpoint using `same_state_v2()` function
   - Now correctly returns 404 when no recommendations available

2. **`GET /dashboard/recommendations`** (Dashboard HTMX partial)
   - Dashboard will show "No recommendations" message for such contacts

3. **`GET /debug/state-v2/{contact_name}`**
   - Debug endpoint still works to inspect state match info

## Status: COMPLETE ✓
The filtering logic now correctly excludes purchased part groups and returns empty when all items have been purchased.
