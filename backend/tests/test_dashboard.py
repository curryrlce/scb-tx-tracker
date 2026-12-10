import base64

import pytest
from fastapi.testclient import TestClient

from app.main import app, get_store
from app.store import InMemoryStore
from tests.test_parser import INCOME

WEBHOOK_SECRET = "test-webhook-secret"
DASHBOARD_AUTH = "test-user:test-dashboard-password"
DASHBOARD_HEADERS = {
    "Authorization": "Basic " + base64.b64encode(DASHBOARD_AUTH.encode()).decode()
}


@pytest.fixture
def dashboard_client(monkeypatch):
    store = InMemoryStore()
    monkeypatch.setenv("WEBHOOK_SECRET", WEBHOOK_SECRET)
    monkeypatch.setenv("DASHBOARD_USERNAME", "test-user")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "test-dashboard-password")
    app.dependency_overrides[get_store] = lambda: store
    with TestClient(app) as client:
        yield client, store
    app.dependency_overrides.clear()


def test_dashboard_is_served(dashboard_client):
    client, _ = dashboard_client
    response = client.get("/")
    assert response.status_code == 200
    assert "ภาพรวมธุรกรรม" in response.text


def test_dashboard_transactions_require_auth(dashboard_client):
    client, _ = dashboard_client
    assert client.get("/api/v1/transactions").status_code == 401


def test_dashboard_can_list_and_categorize_transactions(dashboard_client):
    client, _ = dashboard_client
    ingested = client.post(
        "/api/v1/transactions/ingest",
        json={"message": INCOME},
        headers={"X-Webhook-Secret": WEBHOOK_SECRET},
    )
    assert ingested.status_code == 200

    listed = client.get("/api/v1/transactions", headers=DASHBOARD_HEADERS)
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] == 1
    transaction_id = body["items"][0]["id"]
    assert body["items"][0]["category"] == "Uncategorized"

    updated = client.patch(
        f"/api/v1/transactions/{transaction_id}",
        json={"category": "Food", "note": "Lunch"},
        headers=DASHBOARD_HEADERS,
    )
    assert updated.status_code == 200

    filtered = client.get(
        "/api/v1/transactions?category=Food&tx_type=INCOME",
        headers=DASHBOARD_HEADERS,
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["note"] == "Lunch"


def test_dashboard_rejects_unknown_category(dashboard_client):
    client, _ = dashboard_client
    transaction_id = "00000000-0000-0000-0000-000000000001"
    response = client.patch(
        f"/api/v1/transactions/{transaction_id}",
        json={"category": "Not A Category"},
        headers=DASHBOARD_HEADERS,
    )
    assert response.status_code == 422
