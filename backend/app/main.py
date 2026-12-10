"""FastAPI entrypoint: รับแจ้งเตือน SCB Connect และให้บริการ Dashboard"""

import hmac
import os
from functools import lru_cache
from pathlib import Path
from typing import Literal
from uuid import UUID

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles

from dataclasses import asdict

from .parser import ParseError, parse_notification
from .catalog import CATEGORIES
from .schemas import IngestRequest, IngestResponse, TransactionListOut, TransactionOut, TransactionUpdate
from .store import SupabaseStore, TransactionStore

# Resolve the project root in both layouts:
# local: repo/backend/app/main.py; container: /app/app/main.py.
MAIN_FILE = Path(__file__).resolve()
PROJECT_ROOT = next(
    (root for root in (MAIN_FILE.parents[2], MAIN_FILE.parents[1]) if (root / "frontend").is_dir()),
    None,
)
if PROJECT_ROOT is None:
    raise RuntimeError("Could not locate the frontend directory")

# Existing process environment variables take precedence over values in .env.
load_dotenv(PROJECT_ROOT / ".env", override=False)

app = FastAPI(title="SCB Connect Transaction Tracker", version="1.0.0")
basic_auth = HTTPBasic(auto_error=False)


def verify_webhook_secret(x_webhook_secret: str | None = Header(default=None)) -> None:
    expected = os.getenv("WEBHOOK_SECRET")
    if not expected:
        # ปฏิเสธทุกคำขอถ้าไม่ได้ตั้งค่า secret (fail closed)
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "WEBHOOK_SECRET is not configured")
    if x_webhook_secret is None or not hmac.compare_digest(x_webhook_secret, expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid webhook secret")


@lru_cache(maxsize=1)
def get_store() -> TransactionStore:
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_KEY")
    if not url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_KEY must be set")
    return SupabaseStore(url, key)


def verify_dashboard_user(credentials: HTTPBasicCredentials | None = Depends(basic_auth)) -> None:
    expected_user = os.getenv("DASHBOARD_USERNAME")
    expected_password = os.getenv("DASHBOARD_PASSWORD")
    if not expected_user or not expected_password:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Dashboard credentials are not configured")
    valid = credentials is not None and hmac.compare_digest(credentials.username, expected_user)
    valid = valid and hmac.compare_digest(credentials.password, expected_password)
    if not valid:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "invalid dashboard credentials",
            headers={"WWW-Authenticate": "Basic"},
        )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/v1/transactions", response_model=TransactionListOut, dependencies=[Depends(verify_dashboard_user)])
def list_transactions(
    tx_type: Literal["INCOME", "EXPENSE"] | None = None,
    category: str | None = None,
    limit: int = Query(default=200, ge=1, le=500),
    store: TransactionStore = Depends(get_store),
) -> TransactionListOut:
    try:
        rows = store.list_transactions(limit=limit, tx_type=tx_type, category=category)
    except httpx.HTTPError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable")
    normalized = [{**row, "category": row.get("category") or "Uncategorized"} for row in rows]
    return TransactionListOut(items=[TransactionOut(**row) for row in normalized], total=len(normalized))


@app.get("/api/v1/categories", dependencies=[Depends(verify_dashboard_user)])
def list_categories() -> dict[str, list[str]]:
    return {"items": CATEGORIES}


@app.patch(
    "/api/v1/transactions/{transaction_id}",
    dependencies=[Depends(verify_dashboard_user)],
)
def update_transaction(
    transaction_id: UUID,
    payload: TransactionUpdate,
    store: TransactionStore = Depends(get_store),
) -> dict[str, str]:
    if payload.category not in CATEGORIES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "unsupported category")
    try:
        updated = store.update_transaction(str(transaction_id), payload.category, payload.note)
    except httpx.HTTPError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable")
    if not updated:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "transaction not found")
    return {"status": "updated"}


@app.post(
    "/api/v1/transactions/ingest",
    response_model=IngestResponse,
    dependencies=[Depends(verify_webhook_secret)],
    responses={422: {"model": IngestResponse}},
)
def ingest(payload: IngestRequest, store: TransactionStore = Depends(get_store)):
    # บันทึกข้อความดิบก่อนเสมอ เพื่อไม่ให้ข้อมูลหายหากการแกะพลาด
    try:
        raw_id = store.save_raw(payload.source, payload.message)
    except httpx.HTTPError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable")

    try:
        tx = parse_notification(payload.message)
    except ParseError as exc:
        reason = str(exc)
        store.set_raw_status(raw_id, "FAILED", reason)
        body = IngestResponse(status="failed", raw_id=raw_id, error_reason=reason)
        return JSONResponse(status_code=422, content=body.model_dump(mode="json"))

    try:
        inserted = store.insert_transaction(raw_id, tx)
    except httpx.HTTPError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable")

    if inserted:
        store.set_raw_status(raw_id, "SUCCESS", None)
        result = "saved"
    else:
        store.set_raw_status(raw_id, "DUPLICATE", None)
        result = "duplicate"

    return IngestResponse(
        status=result,
        raw_id=raw_id,
        transaction=TransactionOut(**asdict(tx)),
    )


app.mount("/", StaticFiles(directory=PROJECT_ROOT / "frontend", html=True), name="dashboard")
