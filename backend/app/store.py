"""ที่เก็บข้อมูล: InMemoryStore สำหรับเทสต์ และ SupabaseStore ผ่าน PostgREST"""

import uuid
from typing import Optional, Protocol

import httpx

from .parser import ParsedTransaction


class TransactionStore(Protocol):
    def save_raw(self, source: str, raw_message: str) -> str: ...

    def set_raw_status(self, raw_id: str, parse_status: str, error_reason: Optional[str]) -> None: ...

    def insert_transaction(self, raw_id: str, tx: ParsedTransaction) -> bool:
        """คืน True ถ้าบันทึกใหม่ และ False ถ้าเป็นรายการซ้ำ"""
        ...

    def list_transactions(
        self,
        limit: int = 200,
        tx_type: Optional[str] = None,
        category: Optional[str] = None,
    ) -> list[dict]: ...

    def update_transaction(self, transaction_id: str, category: str, note: Optional[str]) -> bool: ...


class InMemoryStore:
    def __init__(self) -> None:
        self.raw: dict[str, dict] = {}
        self.transactions: dict[str, dict] = {}

    def save_raw(self, source: str, raw_message: str) -> str:
        raw_id = str(uuid.uuid4())
        self.raw[raw_id] = {
            "source": source,
            "raw_message": raw_message,
            "parse_status": "PENDING",
            "error_reason": None,
        }
        return raw_id

    def set_raw_status(self, raw_id: str, parse_status: str, error_reason: Optional[str]) -> None:
        self.raw[raw_id]["parse_status"] = parse_status
        self.raw[raw_id]["error_reason"] = error_reason

    def insert_transaction(self, raw_id: str, tx: ParsedTransaction) -> bool:
        if tx.dedup_hash in self.transactions:
            return False
        self.transactions[tx.dedup_hash] = {
            "id": str(uuid.uuid4()),
            "raw_id": raw_id,
            "tx_type": tx.tx_type,
            "amount": tx.amount,
            "account_mask": tx.account_mask,
            "occurred_at": tx.occurred_at,
            "available_balance": tx.available_balance,
            "dedup_hash": tx.dedup_hash,
            "category": "Uncategorized",
            "note": None,
        }
        return True

    def list_transactions(
        self,
        limit: int = 200,
        tx_type: Optional[str] = None,
        category: Optional[str] = None,
    ) -> list[dict]:
        rows = list(self.transactions.values())
        if tx_type:
            rows = [row for row in rows if row["tx_type"] == tx_type]
        if category:
            rows = [row for row in rows if (row.get("category") or "Uncategorized") == category]
        return sorted(rows, key=lambda row: row["occurred_at"], reverse=True)[:limit]

    def update_transaction(self, transaction_id: str, category: str, note: Optional[str]) -> bool:
        for row in self.transactions.values():
            if row["id"] == transaction_id:
                row["category"] = category
                row["note"] = note
                return True
        return False


class SupabaseStore:
    """ใช้ PostgREST ของ Supabase โดยตรง เพื่อลดการพึ่งพาไลบรารี"""

    def __init__(self, base_url: str, api_key: str, client: Optional[httpx.Client] = None) -> None:
        self._client = client or httpx.Client(
            base_url=f"{base_url.rstrip('/')}/rest/v1",
            headers={
                "apikey": api_key,
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            timeout=10.0,
        )

    def save_raw(self, source: str, raw_message: str) -> str:
        resp = self._client.post(
            "/raw_notifications",
            json={"source": source, "raw_message": raw_message, "parse_status": "PENDING"},
            headers={"Prefer": "return=representation"},
        )
        resp.raise_for_status()
        return resp.json()[0]["id"]

    def set_raw_status(self, raw_id: str, parse_status: str, error_reason: Optional[str]) -> None:
        resp = self._client.patch(
            "/raw_notifications",
            params={"id": f"eq.{raw_id}"},
            json={"parse_status": parse_status, "error_reason": error_reason},
        )
        resp.raise_for_status()

    def insert_transaction(self, raw_id: str, tx: ParsedTransaction) -> bool:
        resp = self._client.post(
            "/transactions",
            params={"on_conflict": "dedup_hash"},
            headers={"Prefer": "resolution=ignore-duplicates,return=representation"},
            json={
                "raw_id": raw_id,
                "tx_type": tx.tx_type,
                "amount": str(tx.amount),
                "account_mask": tx.account_mask,
                "occurred_at": tx.occurred_at.isoformat(),
                "available_balance": str(tx.available_balance),
                "dedup_hash": tx.dedup_hash,
            },
        )
        resp.raise_for_status()
        return len(resp.json()) > 0

    def list_transactions(
        self,
        limit: int = 200,
        tx_type: Optional[str] = None,
        category: Optional[str] = None,
    ) -> list[dict]:
        params = {
            "select": "id,tx_type,amount,account_mask,occurred_at,available_balance,dedup_hash,category,note",
            "order": "occurred_at.desc",
            "limit": str(limit),
        }
        if tx_type:
            params["tx_type"] = f"eq.{tx_type}"
        if category:
            params["category"] = f"eq.{category}"
        resp = self._client.get(
            "/transactions",
            params=params,
        )
        resp.raise_for_status()
        return resp.json()

    def update_transaction(self, transaction_id: str, category: str, note: Optional[str]) -> bool:
        resp = self._client.patch(
            "/transactions",
            params={"id": f"eq.{transaction_id}"},
            json={"category": category, "note": note},
            headers={"Prefer": "return=representation"},
        )
        resp.raise_for_status()
        return len(resp.json()) > 0
