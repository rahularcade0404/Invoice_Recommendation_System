# Dashboard Setup - Complete ✓

## Overview
Successfully configured the **Invoice Recommendations Dashboard** web interface for your FastAPI application.

## What Was Added

### 1. Import Dependencies
Added to `app/api/api.py`:
- `Request` from FastAPI (for template rendering)
- `Jinja2Templates` from fastapi.templating (for HTML templates)
- `StaticFiles` from fastapi.staticfiles (for CSS/JS files)

### 2. Static Files & Templates Configuration
```python
# Mount static files and templates
BASE_DIR = Path(__file__).resolve().parents[2]
STATIC_DIR = BASE_DIR / "app" / "static"
TEMPLATES_DIR = BASE_DIR / "app" / "templates"

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
```

### 3. Dashboard Endpoints

#### Main Dashboard Page
**URL:** `GET /dashboard`
- **Description:** Renders the main dashboard HTML page with metrics and dealer selection
- **Features:**
  - Shows dataset overview (dealers, invoice lines, part groups, states)
  - Provides dealer/contact dropdown selector
  - Live recommendation workspace
  - HTMX-powered dynamic updates

#### Recommendations Partial
**URL:** `GET /dashboard/recommendations`
- **Description:** Fetches and renders recommendations for a selected dealer
- **Parameters:**
  - `customer` (required): Contact name to get recommendations for
  - `top_n` (optional, default=5, range: 1-10): Number of recommendations per engine
- **Features:**
  - **AI Collaborative Filtering Cross-Sell** recommendations
  - **Personal Majority-Bought Product Reorders** recommendations
  - **Regional State-Level Majority** recommendations
  - Dynamic HTMX partial rendering (no page reload)

## Directory Structure

```
Invoice_Recommendation_System/
├── app/
│   ├── static/
│   │   └── dashboard.css          ✓ Existing CSS file
│   ├── templates/
│   │   ├── dashboard.html         ✓ Existing HTML template
│   │   └── partials/
│   │       └── recommendation.html ✓ Existing partial template
│   └── api/
│       └── api.py                 ✓ Updated with dashboard endpoints
```

## How to Access the Dashboard

### 1. Start the Server
```powershell
cd C:\Users\EIPLPC038\Documents\EPS_Projects\Invoice_Recommendation_System
python -m app.api.api
```

### 2. Open in Browser
Navigate to: **http://127.0.0.1:8000/dashboard**

### 3. Use the Dashboard
1. **Select a dealer** from the dropdown (auto-populated from your invoice data)
2. **Choose rows per recommendation** (5, 8, or 10)
3. **Click "Refresh"** or just change selection (auto-updates with HTMX)
4. **View recommendations** in three sections:
   - Collaborative filtering cross-sell opportunities
   - Personal repeat purchase suggestions
   - State-level popular products

## Dashboard Features

### Live Data Metrics
- **Dealers:** Total unique contacts in invoice data
- **Invoice Lines:** Total rows in active dataset
- **Part Groups:** Catalog coverage
- **States:** Regional recommendation pools

### Recommendation Tables
Each table shows:
- **Rank:** Position in recommendation list
- **Part Group:** Product category
- **Material & Description:** Specific product details
- **Quantities:** Previously bought and recommended amounts
- **Recommendation Score:** Confidence percentage

### Technology Stack
- **Frontend:** HTMX 2.0.4 for dynamic updates (no JavaScript needed)
- **Styling:** Custom CSS with dark theme
- **Fonts:** DM Sans & DM Serif Display from Google Fonts
- **Backend:** FastAPI with Jinja2 templates

## URL Routes Summary

| Route | Method | Description |
|-------|--------|-------------|
| `/dashboard` | GET | Main dashboard page |
| `/dashboard/recommendations` | GET | Fetch recommendations (HTMX partial) |
| `/static/{path}` | GET | Serve CSS/JS static files |
| `/docs` | GET | API documentation (Swagger UI) |
| `/health` | GET | Health check endpoint |

## Troubleshooting

### Issue: 404 Not Found on /dashboard
**Solution:** Make sure the server is running and you're accessing the correct URL

### Issue: Static files not loading (CSS missing)
**Solution:** Check that `app/static/dashboard.css` exists and the path is correct

### Issue: No dealers in dropdown
**Solution:** Ensure invoice data is loaded successfully on server startup

### Issue: Recommendations not loading
**Solution:** Check browser console and server logs for errors; ensure DATA_CACHE is populated

## Files Modified
- ✓ `app/api/api.py` - Added dashboard endpoints, static files, templates configuration

## Files Used (Existing)
- ✓ `app/templates/dashboard.html` - Main dashboard template
- ✓ `app/templates/partials/recommendation.html` - Recommendations partial
- ✓ `app/static/dashboard.css` - Dashboard styles

## Next Steps
1. **Restart your server** to load the new dashboard endpoints
2. **Navigate to http://127.0.0.1:8000/dashboard** in your browser
3. **Select a dealer** and view recommendations
4. **Access API docs** at http://127.0.0.1:8000/docs for programmatic access

## Status: COMPLETE ✓
Dashboard is fully configured and ready to use!
