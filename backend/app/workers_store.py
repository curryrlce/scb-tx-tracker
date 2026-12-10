"""Supabase REST store using the Workers Fetch API (no Python sockets)."""

import json
from typing import Any, Optional
from urllib.parse import urlencode

from workers import fetch

from .parser import ParsedTransaction


class WorkersStoreError(RuntimeError):
    """A Supabase REST request failed in the Cloudflare Workers runtime."""


class WorkersSupabaseStore:
    def __init__(self, base_url: str, api_key: str) -> None:
        self._base_url = f"{base_url.rstrip('/')}/rest/v1"
        self._headers = {
            "apikey": api_key,
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

    async def _request(
        self,
        method: str,
        table: str,
        *,
        params: Optional[dict[str, str]] = None,
        body: Optional[dict[str, Any]] = None,
        prefer: Optional[str] = None,
    ) -> Any:
        query = f"?{urlencode(params)}" if params else ""
        headers = dict(self._headers)
        if prefer:
            headers["Prefer"] = prefer
        request_options: dict[str, Any] = {"method": method, "headers": headers}
        if body is not None:
            request_options["body"] = json.dumps(body, separators=(",", ":"))

        try:
            response = await fetch(f"{self._base_url}/{table}{query}", **request_options)
        except Exception as exc:
            raise WorkersStoreError("Supabase REST request failed") from exc
        if not response.ok:
            # Do not include response bodies: PostgREST errors can contain SQL details.
            raise WorkersStoreError(f"Supabase REST request failed ({response.status})")
        if response.status == 204:
            return None
        return await response.json()

    async def save_raw(self, source: str, raw_message: str) -> str:
        rows = await self._request(
            "POST",
            "raw_notifications",
            body={"source": source, "raw_message": raw_message, "parse_status": "PENDING"},
            prefer="return=representation",
        )
        return str(rows[0]["id"])

    async def set_raw_status(self, raw_id: str, parse_status: str, error_reason: Optional[str]) -> None:
        await self._request(
            "PATCH",
            "raw_notifications",
            params={"id": f"eq.{raw_id}"},
            body={"parse_status": parse_status, "error_reason": error_reason},
        )

    async def insert_transaction(self, raw_id: str, tx: ParsedTransaction) -> bool:
        rows = await self._request(
            "POST",
            "transactions",
            params={"on_conflict": "dedup_hash"},
            body={
                "raw_id": raw_id,
                "tx_type": tx.tx_type,
                "amount": str(tx.amount),
                "account_mask": tx.account_mask,
                "occurred_at": tx.occurred_at.isoformat(),
                "available_balance": str(tx.available_balance),
                "dedup_hash": tx.dedup_hash,
            },
            prefer="resolution=ignore-duplicates,return=representation",
        )
        return len(rows) > 0

    async def list_transactions(
        self,
        limit: int = 200,
        tx_type: Optional[str] = None,
        category: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        params = {
            "select": "id,tx_type,amount,account_mask,occurred_at,available_balance,dedup_hash,category,note",
            "order": "occurred_at.desc",
            "limit": str(limit),
        }
        if tx_type:
            params["tx_type"] = f"eq.{tx_type}"
        if category:
            params["category"] = f"eq.{category}"
        rows = await self._request("GET", "transactions", params=params)
        return [dict(row) for row in list(rows)]

    async def update_transaction(self, transaction_id: str, category: str, note: Optional[str]) -> bool:
        rows = await self._request(
            "PATCH",
            "transactions",
            params={"id": f"eq.{transaction_id}"},
            body={"category": category, "note": note},
            prefer="return=representation",
        )
        return len(rows) > 0
