"""Small normalized models for Home Assistant friendly read operations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class Account:
    """A linked myTNB contract/account as returned by account-list APIs."""

    account_number: str
    name: str | None = None
    nickname: str | None = None
    account_type: str | None = None
    is_owned: bool | None = None
    smart_meter_code: str | None = None
    raw: dict[str, Any] | None = None


@dataclass(slots=True)
class Bill:
    """Latest known bill information."""

    account_number: str
    amount: float | None = None
    bill_date: str | None = None
    due_date: str | None = None
    bill_number: str | None = None
    raw: dict[str, Any] | None = None


@dataclass(slots=True)
class UsageSummary:
    """Current usage summary where the backend returns smart/current cycle data."""

    account_number: str
    current_usage_kwh: float | None = None
    average_usage_kwh: float | None = None
    current_cost: float | None = None
    projected_cost: float | None = None
    cycle_start_date: str | None = None
    cycle_end_date: str | None = None
    unit: str | None = None
    raw: dict[str, Any] | None = None
