"""FastAPI application configured for Cloudflare Python Workers."""

import hmac
from dataclasses import asdict
from typing import Any, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from .catalog import CATEGORIES
from .parser import ParseError, parse_notification
from .schemas import IngestRequest, IngestResponse, TransactionListOut, TransactionOut, TransactionUpdate
from .workers_store import WorkersStoreError, WorkersSupabaseStore

app = FastAPI(title="SCB Connect Transaction Tracker", version="1.0.0")
basic_auth = HTTPBasic(auto_error=False)


def _binding(request: Request, name: str) -> str:
    env = request.scope.get("env")
    if env is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Worker environment is unavailable")
    value: Any = env.get(name) if isinstance(env, dict) else getattr(env, name, None)
    if value is None or not str(value):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"{name} is not configured")
    return str(value)


def verify_webhook_secret(
    request: Request,
    x_webhook_secret: str | None = Header(default=None),
) -> None:
    expected = _binding(request, "WEBHOOK_SECRET")
    if x_webhook_secret is None or not hmac.compare_digest(x_webhook_secret, expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid webhook secret")


def verify_dashboard_user(
    request: Request,
    credentials: HTTPBasicCredentials | None = Depends(basic_auth),
) -> None:
    expected_user = _binding(request, "DASHBOARD_USERNAME")
    expected_password = _binding(request, "DASHBOARD_PASSWORD")
    valid = credentials is not None and hmac.compare_digest(credentials.username, expected_user)
    valid = valid and hmac.compare_digest(credentials.password, expected_password)
    if not valid:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "invalid dashboard credentials",
            headers={"WWW-Authenticate": "Basic"},
        )


def get_store(request: Request) -> WorkersSupabaseStore:
    return WorkersSupabaseStore(
        _binding(request, "SUPABASE_URL"),
        _binding(request, "SUPABASE_KEY"),
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/v1/transactions", response_model=TransactionListOut, dependencies=[Depends(verify_dashboard_user)])
async def list_transactions(
    tx_type: Literal["INCOME", "EXPENSE"] | None = None,
    category: str | None = None,
    limit: int = Query(default=200, ge=1, le=500),
    store: WorkersSupabaseStore = Depends(get_store),
) -> TransactionListOut:
    try:
        rows = await store.list_transactions(limit=limit, tx_type=tx_type, category=category)
    except WorkersStoreError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable")
    normalized = [{**row, "category": row.get("category") or "Uncategorized"} for row in rows]
    return TransactionListOut(items=[TransactionOut(**row) for row in normalized], total=len(normalized))


@app.get("/api/v1/categories", dependencies=[Depends(verify_dashboard_user)])
def list_categories() -> dict[str, list[str]]:
    return {"items": CATEGORIES}


@app.patch("/api/v1/transactions/{transaction_id}", dependencies=[Depends(verify_dashboard_user)])
async def update_transaction(
    transaction_id: UUID,
    payload: TransactionUpdate,
    store: WorkersSupabaseStore = Depends(get_store),
) -> dict[str, str]:
    if payload.category not in CATEGORIES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "unsupported category")
    try:
        updated = await store.update_transaction(str(transaction_id), payload.category, payload.note)
    except WorkersStoreError:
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
async def ingest(payload: IngestRequest, store: WorkersSupabaseStore = Depends(get_store)):
    try:
        raw_id = await store.save_raw(payload.source, payload.message)
    except WorkersStoreError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable")

    try:
        tx = parse_notification(payload.message)
    except ParseError as exc:
        reason = str(exc)
        try:
            await store.set_raw_status(raw_id, "FAILED", reason)
        except WorkersStoreError:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable")
        body = IngestResponse(status="failed", raw_id=raw_id, error_reason=reason)
        return JSONResponse(status_code=422, content=body.model_dump(mode="json"))

    try:
        inserted = await store.insert_transaction(raw_id, tx)
        await store.set_raw_status(raw_id, "SUCCESS" if inserted else "DUPLICATE", None)
    except WorkersStoreError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable")

    return IngestResponse(
        status="saved" if inserted else "duplicate",
        raw_id=raw_id,
        transaction=TransactionOut(**asdict(tx)),
    )


async def serve_asset(request: Request, path: str = "index.html") -> Response:
    if path.startswith("api/"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
    env = request.scope.get("env")
    if env is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
    response = await env.ASSETS.fetch(f"https://assets.local/{path}")
    return Response(
        content=await response.bytes(),
        status_code=int(response.status),
        headers={"content-type": response.headers.get("content-type", "application/octet-stream")},
    )


@app.get("/")
async def dashboard(request: Request) -> Response:
    return await serve_asset(request)


@app.get("/{path:path}")
async def dashboard_asset(path: str, request: Request) -> Response:
    return await serve_asset(request, path)
