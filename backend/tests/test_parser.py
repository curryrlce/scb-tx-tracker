from datetime import datetime
from decimal import Decimal

import pytest

from app.parser import BANGKOK_TZ, ParseError, compute_dedup_hash, parse_notification

INCOME = "รายการเงินเข้า 12,500.00 บาท จากบัญชี X-0000 วันที่ 05/12/2026 @09:30 ยอดเงินที่ใช้ได้ 14,200.25 บาท"
EXPENSE = "รายการเงินออก 200.25 บาท จากบัญชี X-0000 วันที่ 06/12/2026 @16:45 ยอดเงินที่ใช้ได้ 13,301.25 บาท"
UNRELATED = "ขอบคุณที่ใช้บริการ SCB Connect สอบถามข้อมูลเพิ่มเติมโทร 02-777-7777"


def test_income_is_parsed():
    tx = parse_notification(INCOME)
    assert tx.tx_type == "INCOME"
    assert tx.amount == Decimal("12500.00")
    assert tx.account_mask == "X-0000"
    assert tx.occurred_at == datetime(2026, 12, 5, 9, 30, tzinfo=BANGKOK_TZ)
    assert tx.available_balance == Decimal("14200.25")


def test_expense_without_thousand_separator():
    tx = parse_notification(EXPENSE)
    assert tx.tx_type == "EXPENSE"
    assert tx.amount == Decimal("200.25")
    assert tx.available_balance == Decimal("13301.25")


def test_surrounding_whitespace_is_ignored():
    tx = parse_notification(f"\n  {INCOME}  \n")
    assert tx.amount == Decimal("12500.00")


def test_unrelated_message_raises():
    with pytest.raises(ParseError):
        parse_notification(UNRELATED)


def test_invalid_calendar_date_raises():
    bad = INCOME.replace("05/12/2026", "31/02/2026")
    with pytest.raises(ParseError):
        parse_notification(bad)


def test_thai_digits_are_rejected():
    bad = INCOME.replace("12,500.00", "๑๒,๕๐๐.๐๐")
    with pytest.raises(ParseError):
        parse_notification(bad)


def test_dedup_hash_is_stable_for_same_message():
    assert parse_notification(INCOME).dedup_hash == parse_notification(INCOME).dedup_hash


def test_dedup_hash_changes_when_amount_changes():
    other = INCOME.replace("12,500.00", "12,500.01")
    assert parse_notification(INCOME).dedup_hash != parse_notification(other).dedup_hash


def test_dedup_hash_matches_manual_computation():
    tx = parse_notification(EXPENSE)
    expected = compute_dedup_hash(
        "EXPENSE",
        Decimal("200.25"),
        "X-0000",
        datetime(2026, 12, 6, 16, 45, tzinfo=BANGKOK_TZ),
        Decimal("13301.25"),
    )
    assert tx.dedup_hash == expected
    assert len(tx.dedup_hash) == 64
