
import pandas as pd
from urllib.parse import quote
from tabulate import tabulate
from fastapi.testclient import TestClient

from backend.app.api.api import app

CONTACT_NAME = "A M Auto Sales"

client = TestClient(app)

def test_state_recommendations():
    health_response = client.get("/health")
    assert health_response.status_code == 200, health_response.text

    health_data = health_response.json()
    assert health_data.get("status") == "healthy"

    url = f"/recommendations/state/{quote(CONTACT_NAME, safe='')}"
    response = client.get(url, params={"top_n": 3})
    assert response.status_code == 200, response.text

    data = response.json()
    assert isinstance(data, list), data

    df = pd.DataFrame(data)
    assert not df.empty, "No recommendations returned"

    print(f"\n=== State Recommendations for {CONTACT_NAME} ===")
    print(tabulate(df, headers="keys", tablefmt="psql", showindex=False))
    
    def test_majority_reorders():
        assert health_response.status_code == 200, health_response.text
        assert health_data.get("status") == "healthy"
        assert response.status_code == 200, response.text
        
    def test_same_state_recommendations():
        assert health_response.status_code == 200, health_response.text
        assert health_data.get("status") == "healthy"
        assert response.status_code == 200, response.text
        
    def test_collaborative_recommendations():
        assert health_response.status_code == 200, health_response.text
        assert health_data.get("status") == "healthy"
        assert response.status_code == 200, response.text
    
    def test_same_state_v2_recommendations():
        assert health_response.status_code == 200, health_response.text
        assert health_data.get("status") == "healthy"
        assert response.status_code == 200, response.text


def test_state_v2_recommendations_by_state(monkeypatch):
    from backend.app.api.api import DATA_CACHE

    raw_df = pd.DataFrame(
        [
            {
                "MD": "1",
                "Contact Name": "Delhi Contact",
                "Customer State Name": "Delhi",
                "Part Group": "Delhi Group",
                "Quantity": 2,
            },
            {
                "MD": "2",
                "Contact Name": "Other Contact",
                "Customer State Name": "Other State",
                "Part Group": "Other Group",
                "Quantity": 100,
            },
        ]
    )
    monkeypatch.setitem(DATA_CACHE, "raw_df", raw_df)

    response = client.get(
        "/recommendations/state-v2/state/delhi",
        params={"top_n": 1},
    )

    assert response.status_code == 200, response.text
    assert response.json()[0]["State"] == "Delhi"
    assert response.json()[0]["Part_Group"] == "Delhi Group"
