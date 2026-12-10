import pytest
from fastapi.testclient import TestClient

from app.main import app, get_store
from app.store import InMemoryStore
from tests.test_parser import EXPENSE, INCOME, UNRELATED

SECRET = "test-secret"
HEADERS = {"X-Webhook-Secret": SECRET}


@pytest.fixture
def store():
    return InMemoryStore()


@pytest.fixture
def client(store, monkeypatch):
    monkeypatch.setenv("WEBHOOK_SECRET", SECRET)
    app.dependency_overrides[get_store] = lambda: store
    yield TestClient(app)
    app.dependency_overrides.clear()


def post(client, message, headers=HEADERS):
    return client.post("/api/v1/transactions/ingest", json={"message": message}, headers=headers)


def test_missing_secret_is_rejected(client):
    assert post(client, INCOME, headers={}).status_code == 401


def test_wrong_secret_is_rejected(client, store):
    assert post(client, INCOME, headers={"X-Webhook-Secret": "wrong"}).status_code == 401
    assert store.raw == {}


def test_unconfigured_secret_fails_closed(client, monkeypatch):
    monkeypatch.delenv("WEBHOOK_SECRET")
    assert post(client, INCOME).status_code == 500


def test_valid_income_is_saved(client, store):
    resp = post(client, INCOME)
    body = resp.json()
    assert resp.status_code == 200
    assert body["status"] == "saved"
    assert body["transaction"]["tx_type"] == "INCOME"
    assert len(store.transactions) == 1
    assert store.raw[body["raw_id"]]["parse_status"] == "SUCCESS"


def test_same_message_twice_is_duplicate(client, store):
    post(client, EXPENSE)
    resp = post(client, EXPENSE)
    assert resp.json()["status"] == "duplicate"
    assert len(store.transactions) == 1
    assert len(store.raw) == 2  # raw log เก็บทุกครั้งที่รับ


def test_unparseable_message_is_stored_as_failed(client, store):
    resp = post(client, UNRELATED)
    body = resp.json()
    assert resp.status_code == 422
    assert body["status"] == "failed"
    assert store.transactions == {}
    assert store.raw[body["raw_id"]]["parse_status"] == "FAILED"
