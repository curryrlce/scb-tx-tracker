"""แกะข้อความแจ้งเตือน SCB Connect ให้เป็นข้อมูลธุรกรรม"""

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

PARSER_VERSION = "1.0.0"
BANGKOK_TZ = timezone(timedelta(hours=7))

# ใช้ [0-9] แทน \d เพื่อไม่ให้ตัวเลขไทยหลุดเข้ามา
SCB_PATTERN = re.compile(
    r"รายการ(?P<direction>เงินเข้า|เงินออก)\s+"
    r"(?P<amount>[0-9,]+\.[0-9]{2})\s+บาท\s+"
    r"จากบัญชี\s+(?P<account>X-[0-9]{4})\s+"
    r"วันที่\s+(?P<date>[0-9]{2}/[0-9]{2}/[0-9]{4})\s+"
    r"@(?P<time>[0-9]{2}:[0-9]{2})\s+"
    r"ยอดเงินที่ใช้ได้\s+(?P<balance>[0-9,]+\.[0-9]{2})\s+บาท"
)


class ParseError(ValueError):
    """ข้อความไม่ตรงรูปแบบธุรกรรม หรือค่าในข้อความไม่ถูกต้อง"""


@dataclass(frozen=True)
class ParsedTransaction:
    tx_type: str  # "INCOME" หรือ "EXPENSE"
    amount: Decimal
    account_mask: str
    occurred_at: datetime
    available_balance: Decimal
    dedup_hash: str


def _to_decimal(raw: str) -> Decimal:
    try:
        return Decimal(raw.replace(",", ""))
    except InvalidOperation as exc:
        raise ParseError(f"invalid amount: {raw}") from exc


def compute_dedup_hash(
    tx_type: str,
    amount: Decimal,
    account_mask: str,
    occurred_at: datetime,
    available_balance: Decimal,
) -> str:
    key = "|".join(
        [
            tx_type,
            f"{amount:.2f}",
            account_mask,
            occurred_at.isoformat(),
            f"{available_balance:.2f}",
        ]
    )
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def parse_notification(text: str) -> ParsedTransaction:
    match = SCB_PATTERN.fullmatch(text.strip())
    if match is None:
        raise ParseError("Message does not match SCB Connect transaction pattern")

    tx_type = "INCOME" if match.group("direction") == "เงินเข้า" else "EXPENSE"
    amount = _to_decimal(match.group("amount"))
    balance = _to_decimal(match.group("balance"))

    day, month, year = (int(p) for p in match.group("date").split("/"))
    hour, minute = (int(p) for p in match.group("time").split(":"))
    try:
        occurred_at = datetime(year, month, day, hour, minute, tzinfo=BANGKOK_TZ)
    except ValueError as exc:
        raise ParseError(f"invalid date or time: {exc}") from exc

    account_mask = match.group("account")
    return ParsedTransaction(
        tx_type=tx_type,
        amount=amount,
        account_mask=account_mask,
        occurred_at=occurred_at,
        available_balance=balance,
        dedup_hash=compute_dedup_hash(tx_type, amount, account_mask, occurred_at, balance),
    )
