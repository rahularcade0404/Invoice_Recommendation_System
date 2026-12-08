import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.app.api.api import DATA_CACHE, app
from backend.app.services.recommendation_service import get_state_v2_by_state


client = TestClient(app)


def test_dashboard_endpoints_use_recommendation_pipeline(monkeypatch):
    raw_df = pd.DataFrame(
        [
            {
                "MD": "1",
                "Contact Name": "Dealer A",
                "Customer State Name": "Delhi",
                "Part Group": "Brake",
                "Material": "M1",
                "Material Desc": "Brake Pad",
                "Quantity": 3,
                "Posting Date": "2024-01-01",
            },
            {
                "MD": "1",
                "Contact Name": "Dealer A",
                "Customer State Name": "Delhi",
                "Part Group": "Oil",
                "Material": "M3",
                "Material Desc": "Engine Oil",
                "Quantity": 2,
                "Posting Date": "2024-02-01",
            },
            {
                "MD": "2",
                "Contact Name": "Dealer B",
                "Customer State Name": "Delhi",
                "Part Group": "Brake",
                "Material": "M2",
                "Material Desc": "Brake Rotor",
                "Quantity": 7,
                "Posting Date": "2024-01-01",
            },
            {
                "MD": "2",
                "Contact Name": "Dealer B",
                "Customer State Name": "Delhi",
                "Part Group": "Clutch",
                "Material": "M4",
                "Material Desc": "Clutch Kit",
                "Quantity": 5,
                "Posting Date": "2024-02-01",
            },
        ]
    )
    item_columns = ["M1", "M2", "M3", "M4"]
    user_item_matrix = pd.DataFrame(
        [[3, 0, 2, 0], [0, 7, 0, 5]],
        index=["Dealer A", "Dealer B"],
        columns=item_columns,
    )
    similarity_matrix = pd.DataFrame(
        [
            [1.0, 0.8, 0.2, 0.6],
            [0.8, 1.0, 0.8, 0.2],
            [0.2, 0.8, 1.0, 0.8],
            [0.6, 0.2, 0.8, 1.0],
        ],
        index=item_columns,
        columns=item_columns,
    )
    monkeypatch.setitem(DATA_CACHE, "raw_df", raw_df)
    monkeypatch.setitem(DATA_CACHE, "user_item_matrix", user_item_matrix)
    monkeypatch.setitem(
        DATA_CACHE, "material_part_group_sim_df", similarity_matrix
    )

    clients_response = client.get("/api/invoice-reco/clients")
    assert clients_response.status_code == 200, clients_response.text
    assert clients_response.json() == [
        {"name": "Dealer A", "state": "Delhi"},
        {"name": "Dealer B", "state": "Delhi"},
    ]

    recommendations_response = client.get(
        "/api/invoice-reco/recommendations",
        params={"client": "Dealer A"},
    )
    assert recommendations_response.status_code == 200, recommendations_response.text
    recommendations = recommendations_response.json()
    assert recommendations["state"] == "Delhi"
    assert recommendations["collaborative"]
    assert recommendations["majorityReorder"]
    assert recommendations["sameState"]
    assert recommendations["stateTop"]
    assert recommendations["statePartGroups"] == [
        {
            "state": "Delhi",
            "partGroup": "Brake",
            "totalQty": 10.0,
            "sharePct": 10 / 17 * 100,
        },
        {
            "state": "Delhi",
            "partGroup": "Clutch",
            "totalQty": 5.0,
            "sharePct": 5 / 17 * 100,
        },
        {
            "state": "Delhi",
            "partGroup": "Oil",
            "totalQty": 2.0,
            "sharePct": 2 / 17 * 100,
        },
    ]
    assert recommendations["sameStateContact"] == [
        {
            "Contact_ID": "1",
            "Contact_Name": "Dealer A",
            "State": "Delhi",
            "Purchased_Part_Groups": "Brake, Oil",
        }
    ]
    assert recommendations["sameStateTable"] == [
        {
            "State": "Delhi",
            "Rank": 1,
            "Part_Group": "Clutch",
            "Quantity_Sold": 5,
        }
    ]
    assert recommendations["sameState"][0]["partGroup"] == "Clutch"
    assert recommendations["stateTop"][0]["material"] == "M2"
    assert recommendations["stateTop"][0]["materialDesc"] == "Brake Rotor"
    assert recommendations["collaborative"][0]["valueLabel"] == "Recommendation score"
    assert recommendations["collaborative"][0]["valueFormat"] == "percent"
    collaborative_by_material = {
        item["material"]: item for item in recommendations["collaborative"]
    }
    assert collaborative_by_material["M2 - Brake Rotor"]["cosineSimilarity"] == pytest.approx(0.8)
    assert collaborative_by_material["M4 - Clutch Kit"]["cosineSimilarity"] == pytest.approx(0.68)
    assert (
        collaborative_by_material["M2 - Brake Rotor"]["cosineSimilarity"]
        != collaborative_by_material["M4 - Clutch Kit"]["cosineSimilarity"]
    )
    assert all(
        0 <= item["cosineSimilarity"] <= 1
        for item in recommendations["collaborative"]
    )
    assert recommendations["majorityReorder"][0]["previouslyBoughtQuantity"] > 0
    assert 0 <= recommendations["majorityReorder"][0]["recommendationScore"] <= 100
    assert 0 <= recommendations["sameState"][0]["recommendationScore"] <= 100


def test_get_state_v2_by_state_excludes_purchased_groups_and_handles_empty_results():
    state_rows = pd.DataFrame(
        [
            {"State": "Delhi", "Rank": 1, "Part_Group": "Brake", "Quantity_Sold": 10},
            {"State": "Delhi", "Rank": 2, "Part_Group": "Oil", "Quantity_Sold": 9},
            {"State": "Delhi", "Rank": 3, "Part_Group": "Clutch", "Quantity_Sold": 8},
        ]
    )

    recommendations = get_state_v2_by_state(
        state="Delhi",
        df_state_recs=state_rows,
        top_n=1,
        purchased_part_groups={"Brake"},
    )
    assert recommendations.to_dict(orient="records") == [
        {
            "State": "Delhi",
            "Rank": 1,
            "Part_Group": "Oil",
            "Quantity_Sold": 9.0,
        }
    ]

    empty = get_state_v2_by_state(
        state="Delhi",
        df_state_recs=state_rows,
        purchased_part_groups={"Brake", "Oil", "Clutch"},
    )
    assert empty.empty
    assert list(empty.columns) == ["State", "Rank", "Part_Group", "Quantity_Sold"]
