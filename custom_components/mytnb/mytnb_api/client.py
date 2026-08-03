"""Read-only myTNB API client.

The endpoint list and request names were recovered from the Android APK. This
client intentionally wraps only non-destructive APIs and keeps raw responses
available because the legacy ASMX layer has a few wrapper variants.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Iterable
from typing import Any

import requests

from .exceptions import MyTNBAuthenticationError, MyTNBResponseError
from .models import Account, Bill, UsageSummary
from .security import get_encrypted_request

DEFAULT_BASE_URL = "https://api.mytnb.com.my"
DEFAULT_APP_BASE_URL = "https://mytnbapp.tnb.com.my"
DEFAULT_CORE_BASE_URL = "https://api.mytnb.com.my/core/api"
DEFAULT_TIMEOUT = 30.0
DEFAULT_APP_VERSION = "4.1.1"
DEFAULT_VERSION_CODE = "1491"
DEFAULT_OS_TYPE_ANDROID = "1"

LOGGER = logging.getLogger(__name__)


class MyTNBClient:
    """Small read-only client for selected myTNB app APIs."""

    def __init__(
        self,
        username: str | None = None,
        password: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        app_base_url: str = DEFAULT_APP_BASE_URL,
        core_base_url: str = DEFAULT_CORE_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        session: requests.Session | None = None,
        device_id: str | None = None,
        fcm_token: str | None = None,
        app_version: str = DEFAULT_APP_VERSION,
        version_code: str = DEFAULT_VERSION_CODE,
        os_version: str = "Android",
        device_desc: str = "",
        x_api_key: str | None = None,
        identity_x_api_key: str | None = None,
        api_key: str | None = None,
        api_key_id: str | None = None,
        public_key_xml: str | None = None,
        encrypted: bool = True,
    ) -> None:
        self.username = username
        self.password = password
        self.base_url = base_url.rstrip("/")
        self.app_base_url = app_base_url.rstrip("/")
        self.core_base_url = core_base_url.rstrip("/")
        self.timeout = timeout
        self.device_id = device_id or str(uuid.uuid4())
        self.fcm_token = fcm_token or ""
        self.app_version = app_version
        self.version_code = version_code
        self.os_version = os_version
        self.device_desc = device_desc
        self.x_api_key = x_api_key
        self.identity_x_api_key = identity_x_api_key
        self.api_key = api_key
        self.api_key_id = api_key_id
        self.public_key_xml = public_key_xml
        self.encrypted = encrypted
        self.session = session or requests.Session()
        self.user: dict[str, Any] | None = None
        self.access_token: str | None = None
        self.user_service_access_token: str | None = None

    def login(self) -> dict[str, Any]:
        """Authenticate with the legacy app login endpoint."""

        if not self.username or not self.password:
            raise MyTNBAuthenticationError("username and password are required")

        request = {
            "usrInf": self._login_user_info(),
            "deviceInf": self._login_device_info(),
            "password": self.password,
        }
        data = self.post_v7_service("IsUserAuthV4", request)
        status = _find_first(data, ("status", "Status"))
        is_error = _find_first(data, ("isError", "IsError"))
        error_code = _find_first(data, ("ErrorCode", "errorCode"))
        message = _find_first(data, ("message", "Message")) or ""
        display_message = _find_first(data, ("DisplayMessage", "ErrorMessage"))
        if _truthy(is_error) or str(status).lower() == "fail" or (error_code and str(error_code) != "7200"):
            message = str(display_message or message or "login failed")
            raise MyTNBAuthenticationError(str(message or "login failed"))
        self.user = _first_dict(_find_first(data, ("data", "Data"))) or _first_dict(data)
        return data

    def generate_access_token(self) -> str:
        """Generate the AWS identity access token used by current myTNB builds."""

        self._ensure_login()
        data = self.post_identity_plain(
            "/Identity/GenerateAccessToken?environment=Prod",
            self._access_token_request(),
        )
        self._raise_if_error(data, "access token generation failed")
        token = _to_str(_find_first(data, ("AccessToken", "accessToken")))
        if not token:
            raise MyTNBAuthenticationError("access token was not returned")
        self.access_token = token
        return token

    def get_user_service_access_token(self) -> str:
        """Generate the user-service access token used by newer myTNB services."""

        self._ensure_login()
        if not self.access_token:
            self.generate_access_token()
        data = self.post_user_service_token_plain(
            "/general/user-svc/api/v1/token/GetAccessToken?environment=Prod",
            self._access_token_request(),
        )
        self._raise_if_error(data, "user service access token generation failed")
        token = _to_str(_find_first(data, ("AccessToken", "accessToken")))
        if not token:
            raise MyTNBAuthenticationError("user service access token was not returned")
        self.user_service_access_token = token
        return token

    def get_accounts(self) -> list[Account]:
        """Return linked accounts for the authenticated user."""

        self._ensure_login()
        request = {
            "LastSyncDateTime": "",
            "usrInf": self._user_info_v4(),
            "deviceInf": self._device_info(),
            "featureInfo": [],
        }
        raw = self.post_core("/v3/account/GetAccount", request)
        items = list(_iter_dicts(_find_first(raw, ("data", "Data", "AccountList", "accounts", "Accounts")) or raw))
        accounts = [self._parse_account(item) for item in items]
        return [account for account in accounts if account.account_number]

    def get_account_due_amount(self, account_number: str, *, is_owned: bool | None = None) -> dict[str, Any]:
        """Read due amount information for one account."""

        self._ensure_login()
        request = {
            "contractAccount": account_number,
            "isOwnedAccount": self._owned_value(is_owned),
            "usrInf": self._user_info(),
        }
        return self.post_v7_service("GetAccountDueAmount", request)

    def get_account_status(self, account_number: str, *, is_owned: bool | None = None) -> dict[str, Any]:
        """Read installation/account status for one account."""

        self._ensure_login()
        request = {
            "contractAccount": account_number,
            "isOwner": self._owned_value(is_owned),
            "usrInf": self._user_info(),
        }
        return self.post_v7_service("GetAccountStatus", request)

    def get_usage(
        self,
        account_number: str,
        *,
        is_owned: bool | None = None,
        account_type: str | None = None,
        smart_meter_code: str | None = None,
    ) -> UsageSummary:
        """Read usage for one account and normalize common current-cycle fields."""

        self._ensure_login()
        service_name = "GetAccountUsageSmart" if smart_meter_code else "GetAccountUsage"
        if smart_meter_code:
            request = {
                "contractAccount": account_number,
                "isOwner": self._owned_value(is_owned),
                "metercode": smart_meter_code,
                "usrInf": self._user_info(),
            }
            raw = self.post_v7_service(service_name, request)
        else:
            request = {
                "contractAccount": account_number,
                "isOwner": self._owned_value(is_owned),
                "usrInf": self._user_info(),
                "accountType": account_type or "",
            }
            raw = self.post_v7_service(service_name, request)
        usage = _usage_summary_from_raw(account_number, raw)

        if smart_meter_code and not _has_usage_values(usage):
            LOGGER.debug(
                "%s returned no usage values for myTNB account ending %s; falling back to GetAccountUsage. Response shape: %s",
                service_name,
                _account_suffix(account_number),
                _payload_shape(raw),
            )
            service_name = "GetAccountUsage"
            raw = self.post_v7_service(
                service_name,
                {
                    "contractAccount": account_number,
                    "isOwner": self._owned_value(is_owned),
                    "usrInf": self._user_info(),
                    "accountType": account_type or "",
                },
            )
            usage = _usage_summary_from_raw(account_number, raw)

        if smart_meter_code and service_name == "GetAccountUsageSmart":
            regular_raw = self.post_v7_service(
                "GetAccountUsage",
                {
                    "contractAccount": account_number,
                    "isOwner": self._owned_value(is_owned),
                    "usrInf": self._user_info(),
                    "accountType": account_type or "",
                },
            )
            regular_usage = _usage_summary_from_raw(account_number, regular_raw)
            LOGGER.debug(
                "GetAccountUsage comparison for smart myTNB account ending %s: fields=%s details=%s response_shape=%s",
                _account_suffix(account_number),
                _usage_field_presence(regular_usage),
                _usage_debug_details(regular_usage.raw),
                _payload_shape(regular_usage.raw),
            )
            usage = _merge_regular_usage_into_smart_usage(usage, regular_usage)

        LOGGER.debug(
            "%s usage parse for myTNB account ending %s: fields=%s details=%s response_shape=%s",
            service_name,
            _account_suffix(account_number),
            _usage_field_presence(usage),
            _usage_debug_details(usage.raw),
            _payload_shape(usage.raw),
        )
        if not _has_usage_values(usage):
            LOGGER.debug(
                "%s returned no usage values for myTNB account ending %s. Response shape: %s",
                service_name,
                _account_suffix(account_number),
                _payload_shape(usage.raw),
            )
        return usage

    def get_bill_history(self, account_number: str, *, is_owned: bool | None = None) -> dict[str, Any]:
        """Read bill history for one account."""

        self._ensure_login()
        request = {
            "usrInf": self._user_info(),
            "contractAccount": account_number,
            "isOwnedAccount": self._owned_value(is_owned),
        }
        return self.post_v7_service("GetBillHistory", request)

    def get_last_bill(self, account_number: str, *, is_owned: bool | None = None) -> Bill:
        """Return the first/latest bill-like record from bill history."""

        raw = self.get_bill_history(account_number, is_owned=is_owned)
        candidates = list(_iter_dicts(_find_first(raw, ("BillHistory", "BillingHistoryDataList", "data", "Data")) or raw))
        bill = candidates[0] if candidates else _first_dict(raw) or {}
        return Bill(
            account_number=account_number,
            amount=_to_float(_find_first(bill, ("Amount", "AmountTotal", "AmountDue", "TotalAmount", "AmPayable"))),
            bill_date=_to_str(_find_first(bill, ("DtBill", "BillDate", "DateBill", "DocumentDate", "Date"))),
            due_date=_to_str(_find_first(bill, ("DueDate", "BillDueDate", "PaymentDueDate", "DatePaymentDue"))),
            bill_number=_to_str(_find_first(bill, ("NrBill", "BillNumber", "BillNo"))),
            raw=raw,
        )

    def get_summary(self, account_number: str | None = None) -> dict[str, Any]:
        """Return account, usage, and latest bill data."""

        accounts = self.get_accounts()
        account = self._select_account(accounts, account_number)
        return self.get_account_summary(account)

    def get_summaries(self) -> list[dict[str, Any]]:
        """Return read-only summaries for every linked account."""

        return [self.get_account_summary(account) for account in self.get_accounts()]

    def get_account_summary(self, account: Account) -> dict[str, Any]:
        """Return account, usage, and latest bill data for an account."""

        usage = self.get_usage(
            account.account_number,
            is_owned=account.is_owned,
            account_type=account.account_type,
            smart_meter_code=account.smart_meter_code,
        )
        last_bill = self.get_last_bill(account.account_number, is_owned=account.is_owned)
        return {
            "account": _dataclass_dict(account),
            "usage": _dataclass_dict(usage),
            "last_bill": _dataclass_dict(last_bill),
        }

    def post_v7_service(self, service_name: str, request: dict[str, Any]) -> dict[str, Any]:
        """POST to the current app V7 service wrapper."""

        return self.post_encrypted(f"{self.app_base_url}/v7/mytnbws.asmx/{service_name}", request)

    def post_core(self, path: str, request: dict[str, Any]) -> dict[str, Any]:
        """POST to the current app core API wrapper."""

        return self.post_encrypted(f"{self.core_base_url}{path}", request, include_x_api_key=False)

    def post_identity_plain(self, path: str, request: dict[str, Any]) -> dict[str, Any]:
        """POST plain JSON to the identity token API."""

        return self.post_json_url(f"https://api.mytnb.com.my/Identity/api/v1{path}", request, identity=True)

    def post_user_service_token_plain(self, path: str, request: dict[str, Any]) -> dict[str, Any]:
        """POST plain JSON to the user-service token API."""

        return self.post_json_url(f"{self.base_url}{path}", request, identity=True)

    def post_encrypted(self, url: str, request: dict[str, Any], *, include_x_api_key: bool = True) -> dict[str, Any]:
        """POST using the encrypted request body used by current myTNB builds."""

        if not self.encrypted:
            return self.post_json_url(url, request, include_x_api_key=include_x_api_key)
        wrapped = get_encrypted_request(request, public_key_xml=self.public_key_xml)
        return self.post_json_url(url, wrapped, include_x_api_key=include_x_api_key)

    def post_asmx(self, path: str, request: dict[str, Any]) -> dict[str, Any]:
        """POST JSON to a legacy ASMX-style endpoint and unwrap `d` when present."""

        return self.post_asmx_url(f"{self.base_url}{path}", request)

    def post_asmx_url(self, url: str, request: dict[str, Any]) -> dict[str, Any]:
        """POST JSON and unwrap `d` when present."""

        return self.post_json_url(url, request)

    def post_json_url(
        self,
        url: str,
        request: dict[str, Any],
        *,
        identity: bool = False,
        include_x_api_key: bool = True,
    ) -> dict[str, Any]:
        """POST JSON and unwrap `d` when present."""

        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "myTNB/4.1.1 Android",
        }
        x_api_key = self.identity_x_api_key if identity and self.identity_x_api_key else self.x_api_key
        if include_x_api_key and x_api_key:
            headers["x-api-key"] = x_api_key
        if self.api_key:
            headers["ApiKey"] = self.api_key
        if self.api_key_id:
            headers["apiKeyID"] = self.api_key_id

        response = self.session.post(
            url,
            json=request,
            headers=headers,
            timeout=self.timeout,
        )
        if response.status_code >= 400:
            raise MyTNBResponseError(f"{url} returned HTTP {response.status_code}: {response.text[:300]}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise MyTNBResponseError(f"{url} did not return JSON") from exc
        return _unwrap_asmx(payload)

    def _ensure_login(self) -> None:
        if self.user is None:
            for attempt in range(3):
                try:
                    self.login()
                    return
                except MyTNBAuthenticationError:
                    if attempt == 2:
                        raise
                    time.sleep(1)

    def _device_info(self) -> dict[str, Any]:
        return {
            "DeviceId": self.device_id,
            "AppVersion": self.app_version,
            "OsType": DEFAULT_OS_TYPE_ANDROID,
            "OsVersion": self.os_version,
            "DeviceDesc": self.device_desc,
            "VersionCode": self.version_code,
        }

    def _login_device_info(self) -> dict[str, Any]:
        return {
            "DeviceId": self.device_id,
            "AppVersion": self.app_version,
            "OsType": DEFAULT_OS_TYPE_ANDROID,
            "OsVersion": self.os_version,
            "DeviceDesc": "EN",
        }

    def _login_user_info(self) -> dict[str, Any]:
        return {
            "eid": self.username or "",
            "sspuid": "",
            "did": self.device_id,
            "ft": self.fcm_token,
            "lang": "EN",
            "sec_auth_k1": self.api_key_id or "",
            "sec_auth_k2": "",
            "ses_param1": "",
            "ses_param2": "",
        }

    def _user_info(self) -> dict[str, Any]:
        user_id = _to_str(_find_first(self.user or {}, ("userID", "UserID", "userId", "UserId"))) or ""
        return {
            "eid": self.username or "",
            "sspuid": user_id,
            "did": self.device_id,
            "ft": self.fcm_token,
            "lang": "EN",
            "sec_auth_k1": self.api_key_id or "",
            "sec_auth_k2": "",
            "ses_param1": "",
            "ses_param2": "",
        }

    def _user_info_v4(self) -> dict[str, Any]:
        user_id = _to_str(_find_first(self.user or {}, ("userID", "UserID", "userId", "UserId"))) or ""
        display_name = _to_str(_find_first(self.user or {}, ("displayName", "DisplayName", "name", "Name"))) or ""
        is_white_list = bool(_find_first(self.user or {}, ("IsWhiteList", "isWhiteList")))
        return {
            "eid": self.username or "",
            "sspuid": user_id,
            "did": self.device_id,
            "ft": self.fcm_token,
            "lang": "EN",
            "sec_auth_k1": self.api_key_id or "",
            "sec_auth_k2": "",
            "ses_param1": display_name,
            "ses_param2": "",
            "IsWhiteList": is_white_list,
        }

    def _access_token_request(self) -> dict[str, Any]:
        return {
            "Channel": "myTNB_API_Mobile",
            "UserId": _to_str(_find_first(self.user or {}, ("userID", "UserID", "userId", "UserId"))) or "",
        }

    def _raise_if_error(self, data: dict[str, Any], default_message: str) -> None:
        error_code = _find_first(data, ("ErrorCode", "errorCode"))
        is_error = _find_first(data, ("isError", "IsError"))
        status = _find_first(data, ("status", "Status"))
        if _truthy(is_error) or str(status).lower() == "fail" or (error_code and str(error_code) != "7200"):
            message = _find_first(data, ("DisplayMessage", "ErrorMessage", "message", "Message")) or default_message
            raise MyTNBAuthenticationError(str(message))

    def _parse_account(self, item: dict[str, Any]) -> Account:
        return Account(
            account_number=_to_str(
                _find_first(item, ("AccountNumber", "accountNumber", "accountNum", "accNum", "ContractAccount", "AccountNo"))
            )
            or "",
            name=_to_str(_find_first(item, ("AccountName", "accountName", "accountOwnerName", "ownerName", "accName"))),
            nickname=_to_str(
                _find_first(
                    item,
                    (
                        "AccountNickName",
                        "accountNickName",
                        "AccountNickname",
                        "accountNickname",
                        "NickName",
                        "nickName",
                        "nickname",
                        "AccountLabel",
                        "accountLabel",
                        "AccountDescription",
                        "accountDescription",
                        "AccountDesc",
                        "accountDesc",
                        "accDesc",
                    ),
                )
            ),
            account_type=_to_str(_find_first(item, ("AccountType", "accountType", "AccountTypeId", "accountTypeId"))),
            is_owned=_to_bool_or_none(_find_first(item, ("IsOwnedAccount", "isOwnedAccount", "isOwned"))),
            smart_meter_code=_to_str(_find_first(item, ("SmartMeterCode", "smartMeterCode", "metercode", "MeterCode"))),
            raw=item,
        )

    def _owned_value(self, value: bool | None) -> bool:
        return bool(value) if value is not None else True

    def _select_account(self, accounts: list[Account], account_number: str | None) -> Account:
        if not accounts:
            raise MyTNBResponseError("no accounts returned")
        if account_number is None:
            return accounts[0]
        for account in accounts:
            if account.account_number == account_number:
                return account
        raise MyTNBResponseError(f"account {account_number} was not returned by account list")


def _unwrap_asmx(payload: Any) -> dict[str, Any]:
    if isinstance(payload, dict) and "d" in payload:
        value = payload["d"]
        if isinstance(value, str):
            try:
                decoded = json.loads(value)
            except ValueError:
                return {"d": value}
            return decoded if isinstance(decoded, dict) else {"data": decoded}
        if isinstance(value, dict):
            return value
        if isinstance(value, list):
            return {"data": value}
    return payload if isinstance(payload, dict) else {"data": payload}


def _usage_data(raw: dict[str, Any]) -> Any:
    return _find_first(raw, ("data", "Data", "UsageHistoryData", "SMUsageHistoryData")) or raw


def _usage_summary_from_raw(account_number: str, raw: dict[str, Any]) -> UsageSummary:
    data = _usage_data(raw)
    current_usage_kwh = _metric_value(data, "Usage", ("CURRENTUSAGE",))
    if current_usage_kwh is None:
        current_usage_kwh = _to_float(
            _find_current_value(data, ("CurrentUsageKWH", "CurrentUsage", "ElectricUsage"))
        )
    current_usage_unit = (
        _metric_unit(data, "Usage", ("CURRENTUSAGE",))
        or _to_str(_find_first(data, ("UsageUnit", "Unit")))
    )
    current_cost = _metric_value(data, "Cost", ("CURRENTCOST",))
    if current_cost is None:
        current_cost = _to_float(_find_current_value(data, ("CurrentCost", "ElectricCost")))
    projected_cost = _metric_value(data, "Cost", ("PROJECTEDCOST",))
    return UsageSummary(
        account_number=account_number,
        current_usage_kwh=current_usage_kwh,
        average_usage_kwh=_metric_value(data, "Usage", ("AVERAGEUSAGE",)),
        current_cost=current_cost,
        projected_cost=projected_cost,
        cycle_start_date=_to_str(
            _find_first(data, ("CurrentCycleStartDate", "CurrentBillingStartDate", "BillingStartDate", "StartDate", "Date"))
        ),
        cycle_end_date=_to_str(_find_first(data, ("CurrentBillingEndDate", "BillingEndDate", "EndDate"))),
        unit=current_usage_unit,
        raw=raw,
    )


def _has_usage_values(usage: UsageSummary) -> bool:
    return any(
        value is not None
        for value in (
            usage.current_usage_kwh,
            usage.average_usage_kwh,
            usage.current_cost,
            usage.projected_cost,
            usage.cycle_start_date,
            usage.cycle_end_date,
        )
    )


def _merge_regular_usage_into_smart_usage(smart_usage: UsageSummary, regular_usage: UsageSummary) -> UsageSummary:
    if regular_usage.current_usage_kwh is not None:
        smart_usage.current_usage_kwh = regular_usage.current_usage_kwh
    if smart_usage.current_cost is None:
        smart_usage.current_cost = regular_usage.current_cost
    if smart_usage.projected_cost is None:
        smart_usage.projected_cost = regular_usage.projected_cost
    if smart_usage.cycle_start_date is None:
        smart_usage.cycle_start_date = regular_usage.cycle_start_date
    if smart_usage.cycle_end_date is None:
        smart_usage.cycle_end_date = regular_usage.cycle_end_date
    if smart_usage.unit is None:
        smart_usage.unit = regular_usage.unit
    return smart_usage


def _usage_field_presence(usage: UsageSummary) -> dict[str, bool]:
    return {
        "current_usage_kwh": usage.current_usage_kwh is not None,
        "average_usage_kwh": usage.average_usage_kwh is not None,
        "current_cost": usage.current_cost is not None,
        "projected_cost": usage.projected_cost is not None,
        "cycle_start_date": usage.cycle_start_date is not None,
        "cycle_end_date": usage.cycle_end_date is not None,
        "unit": usage.unit is not None,
    }


def _usage_debug_details(raw: dict[str, Any] | None) -> dict[str, Any]:
    if not raw:
        return {}
    data = _usage_data(raw)
    metrics = _find_first(data, ("OtherUsageMetrics", "otherUsageMetrics"))
    by_month = _first_dict(_find_first(data, ("ByMonth", "byMonth")))
    by_day = _find_first(data, ("ByDay", "byDay"))
    by_day_items = [item for item in by_day if isinstance(item, dict)] if isinstance(by_day, list) else []
    return {
        "other_usage_metrics": _metrics_debug_details(metrics),
        "current_cycle": _to_str(_find_first(data, ("CurrentCycle", "currentCycle"))),
        "date_range": _to_str(_find_first(data, ("DateRange", "dateRange"))),
        "by_month": _period_debug_details(by_month, "Months"),
        "by_day": [_period_debug_details(item, "Days") for item in by_day_items[:2]],
    }


def _metrics_debug_details(metrics: Any) -> dict[str, Any]:
    if not isinstance(metrics, dict):
        return {}
    return {
        str(section): [
            {
                "key": _to_str(_find_first(item, ("Key", "key", "Type", "type", "Name", "name"))),
                "value": _to_str(_find_first(item, ("Value", "value", "Amount", "amount", "Usage", "usage"))),
                "unit": _to_str(_find_first(item, ("ValueUnit", "valueUnit", "Unit", "unit"))),
            }
            for item in items[:6]
            if isinstance(item, dict)
        ]
        for section, items in metrics.items()
        if isinstance(items, list)
    }


def _period_debug_details(period: dict[str, Any] | None, item_key: str) -> dict[str, Any]:
    if not isinstance(period, dict):
        return {}
    items = period.get(item_key) or period.get(item_key.lower())
    return {
        "range": _to_str(_find_first(period, ("Range", "range"))),
        "index": _to_str(_find_first(period, ("Index", "index"))),
        "items_length": len(items) if isinstance(items, list) else None,
        "first_item": _scalar_dict(items[0]) if isinstance(items, list) and items else None,
        "last_item": _scalar_dict(items[-1]) if isinstance(items, list) and items else None,
    }


def _scalar_dict(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    return {
        str(key): child
        for key, child in value.items()
        if child is None or isinstance(child, (str, int, float, bool))
    }


def _metric_value(data: Any, section: str, keys: Iterable[str]) -> float | None:
    metric = _find_metric(data, section, keys)
    return _to_float(_find_first(metric, ("Value", "value", "Amount", "amount", "Usage", "usage")) if metric else None)


def _metric_unit(data: Any, section: str, keys: Iterable[str]) -> str | None:
    metric = _find_metric(data, section, keys)
    return _to_str(_find_first(metric, ("ValueUnit", "valueUnit", "Unit", "unit")) if metric else None)


def _find_current_value(data: Any, keys: Iterable[str]) -> Any:
    if not isinstance(data, dict):
        return None
    for key in keys:
        if key in data:
            return data[key]
    for container_key in ("Current", "current", "CurrentCycle", "currentCycle", "CurrentBill", "currentBill"):
        container = data.get(container_key)
        if isinstance(container, dict):
            for key in keys:
                if key in container:
                    return container[key]
    return None


def _find_metric(data: Any, section: str, keys: Iterable[str]) -> dict[str, Any] | None:
    metrics = _find_first(data, ("OtherUsageMetrics", "otherUsageMetrics"))
    if not isinstance(metrics, dict):
        return None
    items = metrics.get(section) or metrics.get(section.lower())
    if not isinstance(items, list):
        return None
    wanted = {_normalize_metric_key(key) for key in keys}
    for item in items:
        if not isinstance(item, dict):
            continue
        key = _to_str(_find_first(item, ("Key", "key", "Type", "type", "Name", "name")))
        if key and _normalize_metric_key(key) in wanted:
            return item
    return None


def _normalize_metric_key(value: Any) -> str:
    return "".join(ch for ch in str(value).upper() if ch.isalnum())


def _find_first(value: Any, keys: Iterable[str]) -> Any:
    if isinstance(value, dict):
        for key in keys:
            if key in value:
                return value[key]
        for child in value.values():
            found = _find_first(child, keys)
            if found is not None:
                return found
    elif isinstance(value, list):
        for child in value:
            found = _find_first(child, keys)
            if found is not None:
                return found
    return None


def _iter_dicts(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _iter_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from _iter_dicts(child)


def _first_dict(value: Any) -> dict[str, Any] | None:
    return next(_iter_dicts(value), None)


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "y"}


def _to_bool_or_none(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"true", "1", "yes", "y"}:
        return True
    if text in {"false", "0", "no", "n"}:
        return False
    return None


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        text = str(value).strip().replace(",", "").replace("RM", "").replace("kWh", "").strip()
        if text.endswith("%"):
            text = text[:-1].strip()
        return float(text)
    except (TypeError, ValueError):
        return None


def _to_str(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


def _account_suffix(account_number: str) -> str:
    return account_number[-4:] if len(account_number) > 4 else "unknown"


def _payload_shape(value: Any, *, depth: int = 0) -> Any:
    if depth >= 4:
        return type(value).__name__
    if isinstance(value, dict):
        return {str(key): _payload_shape(child, depth=depth + 1) for key, child in value.items()}
    if isinstance(value, list):
        if not value:
            return []
        return [{"length": len(value), "item": _payload_shape(value[0], depth=depth + 1)}]
    return type(value).__name__


def _dataclass_dict(value: Any) -> dict[str, Any]:
    return {name: getattr(value, name) for name in value.__dataclass_fields__}
