"""Pydantic models สำหรับ request และ response ของ API"""

from decimal import Decimal
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


class IngestRequest(BaseModel):
    source: str = Field(default="line_scb_connect", max_length=32)
    message: str = Field(min_length=1, max_length=2000)
    timestamp: Optional[datetime] = None


class TransactionOut(BaseModel):
    id: Optional[str] = None
    tx_type: Literal["INCOME", "EXPENSE"]
    amount: Decimal
    account_mask: str
    occurred_at: datetime
    available_balance: Decimal
    dedup_hash: str
    category: str = "Uncategorized"
    note: Optional[str] = None


class TransactionListOut(BaseModel):
    items: list[TransactionOut]
    total: int


class TransactionUpdate(BaseModel):
    category: str = Field(min_length=1, max_length=64)
    note: Optional[str] = Field(default=None, max_length=500)


class IngestResponse(BaseModel):
    status: Literal["saved", "duplicate", "failed"]
    raw_id: str
    transaction: Optional[TransactionOut] = None
    error_reason: Optional[str] = None
