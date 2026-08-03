import base64
import json

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from custom_components.mytnb.mytnb_api.client import MyTNBClient, _unwrap_asmx
from custom_components.mytnb.mytnb_api.exceptions import MyTNBAuthenticationError
from custom_components.mytnb.mytnb_api.models import Account, Bill, UsageSummary
from custom_components.mytnb.mytnb_api.security import get_encrypted_request


def test_unwrap_plain_d_object():
    assert _unwrap_asmx({"d": {"status": "success"}}) == {"status": "success"}


def test_unwrap_json_string_d_object():
    assert _unwrap_asmx({"d": '{"status":"success","data":{"x":1}}'}) == {
        "status": "success",
        "data": {"x": 1},
    }


def test_unwrap_array_d_object():
    assert _unwrap_asmx({"d": [{"x": 1}]}) == {"data": [{"x": 1}]}


def test_optional_gateway_headers_are_sent():
    class Response:
        status_code = 200
        text = json.dumps({"d": {"ok": True}})

        def json(self):
            return {"d": {"ok": True}}

    class Session:
        def __init__(self):
            self.headers = None

        def post(self, url, json, headers, timeout):
            self.headers = headers
            return Response()

    session = Session()
    client = MyTNBClient(
        session=session,
        x_api_key="x-key",
        api_key="api-key",
        api_key_id="api-key-id",
    )

    assert client.post_asmx("/v7/mytnbws.asmx/GetAccountsV4", {}) == {"ok": True}
    assert session.headers["x-api-key"] == "x-key"
    assert session.headers["ApiKey"] == "api-key"
    assert session.headers["apiKeyID"] == "api-key-id"


def test_identity_gateway_header_can_differ_from_core_header():
    class Response:
        status_code = 200
        text = json.dumps({"statusDetail": {"code": "7200"}, "content": {"accessToken": "token"}})

        def json(self):
            return {"statusDetail": {"code": "7200"}, "content": {"accessToken": "token"}}

    class Session:
        def __init__(self):
            self.headers = None

        def post(self, url, json, headers, timeout):
            self.headers = headers
            return Response()

    session = Session()
    client = MyTNBClient(session=session, x_api_key="core-key", identity_x_api_key="identity-key")

    assert client.post_identity_plain("/Identity/GenerateAccessToken?environment=Prod", {})["content"]["accessToken"] == "token"
    assert session.headers["x-api-key"] == "identity-key"


def test_get_encrypted_request_matches_current_app_shape():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    wrapped = get_encrypted_request({"UserName": "example", "n": 1}, public_key_xml=_public_key_xml(private_key))

    assert set(wrapped) == {"dt"}
    assert set(wrapped["dt"]) == {"ae", "ak", "av"}

    aes_key = private_key.decrypt(
        base64.b64decode(wrapped["dt"]["ak"]),
        padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA1()), algorithm=hashes.SHA1(), label=None),
    )
    iv = base64.b64decode(wrapped["dt"]["av"])
    decryptor = Cipher(algorithms.AES(aes_key), modes.CBC(iv)).decryptor()
    padded = decryptor.update(base64.b64decode(wrapped["dt"]["ae"])) + decryptor.finalize()
    plaintext = padded[: -padded[-1]].decode("utf-8")

    assert json.loads(plaintext) == {"UserName": "example", "n": 1}


def test_post_core_sends_encrypted_body():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class Response:
        status_code = 200
        text = json.dumps({"ok": True})

        def json(self):
            return {"ok": True}

    class Session:
        def __init__(self):
            self.url = None
            self.body = None

        def post(self, url, json, headers, timeout):
            self.url = url
            self.body = json
            return Response()

    session = Session()
    client = MyTNBClient(session=session, public_key_xml=_public_key_xml(private_key))

    assert client.post_core("/v3/account/GetAccount", {"x": 1}) == {"ok": True}
    assert session.url == "https://api.mytnb.com.my/core/api/v3/account/GetAccount"
    assert set(session.body["dt"]) == {"ae", "ak", "av"}


def test_login_uses_current_nested_v4_request_shape():
    class Client(MyTNBClient):
        def __init__(self):
            super().__init__(
                username="user@example.test",
                password="secret",
                device_id="device-1",
                fcm_token="fcm-1",
                api_key_id="api-key-id",
            )
            self.service_name = None
            self.request = None

        def post_v7_service(self, service_name, request):
            self.service_name = service_name
            self.request = request
            return {"status": "success", "data": {"userID": "user-id"}}

    client = Client()
    client.login()

    assert client.service_name == "IsUserAuthV4"
    assert client.request == {
        "usrInf": {
            "eid": "user@example.test",
            "sspuid": "",
            "did": "device-1",
            "ft": "fcm-1",
            "lang": "EN",
            "sec_auth_k1": "api-key-id",
            "sec_auth_k2": "",
            "ses_param1": "",
            "ses_param2": "",
        },
        "deviceInf": {
            "DeviceId": "device-1",
            "AppVersion": "4.1.1",
            "OsType": "1",
            "OsVersion": "Android",
            "DeviceDesc": "EN",
        },
        "password": "secret",
    }


def test_ensure_login_retries_transient_auth_failure(monkeypatch):
    class Client(MyTNBClient):
        def __init__(self):
            super().__init__(username="user@example.test", password="secret")
            self.attempts = 0

        def login(self):
            self.attempts += 1
            if self.attempts == 1:
                raise MyTNBAuthenticationError("Sorry, something went wrong. Please try again later.")
            self.user = {"UserID": "user-id"}
            return {"status": "success"}

    monkeypatch.setattr("custom_components.mytnb.mytnb_api.client.time.sleep", lambda seconds: None)
    client = Client()

    client._ensure_login()

    assert client.attempts == 2
    assert client.user == {"UserID": "user-id"}


def test_accounts_request_includes_current_usrinf_v4_and_deviceinf():
    class Client(MyTNBClient):
        def __init__(self):
            super().__init__(
                username="user@example.test",
                password="secret",
                device_id="device-1",
                fcm_token="fcm-1",
                api_key_id="api-key-id",
            )
            self.user = {"UserID": "user-id", "DisplayName": "Example User"}
            self.path = None
            self.request = None

        def post_core(self, path, request):
            self.path = path
            self.request = request
            return {"data": []}

    client = Client()

    assert client.get_accounts() == []
    assert client.path == "/v3/account/GetAccount"
    assert client.request["usrInf"] == {
        "eid": "user@example.test",
        "sspuid": "user-id",
        "did": "device-1",
        "ft": "fcm-1",
        "lang": "EN",
        "sec_auth_k1": "api-key-id",
        "sec_auth_k2": "",
        "ses_param1": "Example User",
        "ses_param2": "",
        "IsWhiteList": False,
    }
    assert client.request["deviceInf"] == {
        "DeviceId": "device-1",
        "AppVersion": "4.1.1",
        "OsType": "1",
        "OsVersion": "Android",
        "DeviceDesc": "",
        "VersionCode": "1491",
    }
    assert client.request["featureInfo"] == []


def test_parse_current_account_record_shape():
    client = MyTNBClient()

    account = client._parse_account(
        {
            "accNum": "123456789012",
            "ownerName": "Owner",
            "accDesc": "Billing Nickname",
            "accountTypeId": "1",
            "isOwned": True,
            "SmartMeterCode": "SMR",
        }
    )

    assert account.account_number == "123456789012"
    assert account.name == "Owner"
    assert account.nickname == "Billing Nickname"
    assert account.account_type == "1"
    assert account.is_owned is True
    assert account.smart_meter_code == "SMR"


def test_read_endpoint_request_shapes_match_current_app():
    class Client(MyTNBClient):
        def __init__(self):
            super().__init__(
                username="user@example.test",
                password="secret",
                device_id="device-1",
                api_key_id="api-key-id",
            )
            self.user = {"UserID": "user-id"}
            self.calls = []

        def post_v7_service(self, service_name, request):
            self.calls.append((service_name, request))
            return {"data": {}}

    client = Client()

    client.get_account_due_amount("123456789012", is_owned=False)
    client.get_account_status("123456789012", is_owned=True)
    client.get_usage("123456789012", is_owned=True, account_type="1")
    client.get_usage("123456789012", is_owned=True, smart_meter_code="SMR")
    client.get_bill_history("123456789012", is_owned=False)

    due, status, usage, smart_usage, fallback_usage, bill = client.calls
    assert due == (
        "GetAccountDueAmount",
        {"contractAccount": "123456789012", "isOwnedAccount": False, "usrInf": client._user_info()},
    )
    assert status == (
        "GetAccountStatus",
        {"contractAccount": "123456789012", "isOwner": True, "usrInf": client._user_info()},
    )
    assert usage == (
        "GetAccountUsage",
        {"contractAccount": "123456789012", "isOwner": True, "usrInf": client._user_info(), "accountType": "1"},
    )
    assert smart_usage == (
        "GetAccountUsageSmart",
        {"contractAccount": "123456789012", "isOwner": True, "metercode": "SMR", "usrInf": client._user_info()},
    )
    assert fallback_usage == (
        "GetAccountUsage",
        {"contractAccount": "123456789012", "isOwner": True, "usrInf": client._user_info(), "accountType": ""},
    )
    assert bill == (
        "GetBillHistory",
        {"usrInf": client._user_info(), "contractAccount": "123456789012", "isOwnedAccount": False},
    )


def test_last_bill_reads_current_amount_key():
    class Client(MyTNBClient):
        def get_bill_history(self, account_number, *, is_owned=None):
            return {"data": [{"AmPayable": "123.45", "DtBill": "2026-08-01", "NrBill": "BILL"}]}

    bill = Client().get_last_bill("123456789012")

    assert bill.amount == 123.45
    assert bill.bill_date == "2026-08-01"
    assert bill.bill_number == "BILL"


def test_usage_reads_current_app_other_usage_metrics():
    class Client(MyTNBClient):
        def __init__(self):
            super().__init__(username="user@example.test", password="secret")
            self.user = {"UserID": "user-id"}

        def post_v7_service(self, service_name, request):
            assert service_name == "GetAccountUsage"
            return {
                "data": {
                    "OtherUsageMetrics": {
                        "Usage": [
                            {"Key": "CURRENTUSAGE", "Value": "123", "ValueUnit": "kWh"},
                            {"Key": "AVERAGEUSAGE", "Value": "45", "ValueUnit": "kWh"},
                        ],
                        "Cost": [
                            {"Key": "CURRENTCOST", "Value": "67.89", "ValueUnit": "RM"},
                            {"Key": "PROJECTEDCOST", "Value": "101.11", "ValueUnit": "RM"},
                        ],
                        "CurrentCycleStartDate": "2026-08-01",
                    },
                    "ByMonth": {"CurrentBillingEndDate": "2026-08-31"},
                }
            }

    usage = Client().get_usage("123456789012", account_type="1")

    assert usage.current_usage_kwh == 123
    assert usage.average_usage_kwh == 45
    assert usage.current_cost == 67.89
    assert usage.projected_cost == 101.11
    assert usage.cycle_start_date == "2026-08-01"
    assert usage.cycle_end_date == "2026-08-31"
    assert usage.unit == "kWh"


def test_usage_keeps_zero_metric_values_and_alt_metric_shape():
    class Client(MyTNBClient):
        def __init__(self):
            super().__init__(username="user@example.test", password="secret")
            self.user = {"UserID": "user-id"}

        def post_v7_service(self, service_name, request):
            assert service_name == "GetAccountUsage"
            return {
                "data": {
                    "OtherUsageMetrics": {
                        "usage": [{"Type": "CURRENT_USAGE", "Amount": "0 kWh", "Unit": "kWh"}],
                        "cost": [
                            {"Name": "CURRENT_COST", "Amount": "RM 0.00"},
                            {"Name": "PROJECTED_COST", "Amount": "RM 0.00"},
                        ],
                    }
                }
            }

    usage = Client().get_usage("123456789012", account_type="1")

    assert usage.current_usage_kwh == 0
    assert usage.current_cost == 0
    assert usage.projected_cost == 0
    assert usage.unit == "kWh"


def test_smart_usage_without_values_falls_back_to_regular_usage():
    class Client(MyTNBClient):
        def __init__(self):
            super().__init__(username="user@example.test", password="secret")
            self.user = {"UserID": "user-id"}
            self.calls = []

        def post_v7_service(self, service_name, request):
            self.calls.append(service_name)
            if service_name == "GetAccountUsageSmart":
                return {"data": {"message": "No usage data"}}
            assert service_name == "GetAccountUsage"
            return {
                "data": {
                    "OtherUsageMetrics": {
                        "Usage": [{"Key": "CURRENTUSAGE", "Value": "123", "ValueUnit": "kWh"}],
                        "Cost": [{"Key": "CURRENTCOST", "Value": "45.67", "ValueUnit": "RM"}],
                    }
                }
            }

    client = Client()
    usage = client.get_usage(
        "123456789012",
        is_owned=True,
        account_type="1",
        smart_meter_code="SMR",
    )

    assert usage.current_usage_kwh == 123
    assert usage.current_cost == 45.67
    assert usage.unit == "kWh"
    assert client.calls == ["GetAccountUsageSmart", "GetAccountUsage"]
    assert usage.raw == {
        "data": {
            "OtherUsageMetrics": {
                "Usage": [{"Key": "CURRENTUSAGE", "Value": "123", "ValueUnit": "kWh"}],
                "Cost": [{"Key": "CURRENTCOST", "Value": "45.67", "ValueUnit": "RM"}],
            }
        }
    }


def test_smart_usage_keeps_reported_display_units():
    class Client(MyTNBClient):
        def __init__(self):
            super().__init__(username="user@example.test", password="secret")
            self.user = {"UserID": "user-id"}

        def post_v7_service(self, service_name, request):
            if service_name == "GetAccountUsage":
                return {"data": {}}
            assert service_name == "GetAccountUsageSmart"
            return {
                "data": {
                    "OtherUsageMetrics": {
                        "Usage": [
                            {"Key": "CURRENTUSAGE", "Value": "14150", "ValueUnit": "kWh"},
                            {"Key": "AVERAGEUSAGE", "Value": "0%", "ValueUnit": "%"},
                        ],
                        "Cost": [
                            {"Key": "CURRENTCOST", "Value": "1482.80", "ValueUnit": "RM"},
                            {"Key": "PROJECTEDCOST", "Value": "1520.00", "ValueUnit": "RM"},
                        ],
                    }
                }
            }

    usage = Client().get_usage("123456789012", smart_meter_code="SMR")

    assert usage.current_usage_kwh == 14150
    assert usage.current_cost == 1482.80
    assert usage.projected_cost == 1520.00
    assert usage.unit == "kWh"


def test_smart_usage_prefers_regular_current_kwh_when_available():
    class Client(MyTNBClient):
        def __init__(self):
            super().__init__(username="user@example.test", password="secret")
            self.user = {"UserID": "user-id"}

        def post_v7_service(self, service_name, request):
            if service_name == "GetAccountUsageSmart":
                return {
                    "data": {
                        "OtherUsageMetrics": {
                            "Usage": [{"Key": "CURRENTUSAGE", "Value": "518", "ValueUnit": "kWh"}],
                            "Cost": [
                                {"Key": "CURRENTCOST", "Value": "175.76", "ValueUnit": "RM"},
                                {"Key": "PROJECTEDCOST", "Value": "227.45", "ValueUnit": "RM"},
                            ],
                        }
                    }
                }
            assert service_name == "GetAccountUsage"
            return {
                "data": {
                    "OtherUsageMetrics": {
                        "Usage": [{"Key": "CURRENTUSAGE", "Value": "815", "ValueUnit": "kWh"}],
                        "Cost": [{"Key": "CURRENTCOST", "Value": "249.80", "ValueUnit": "RM"}],
                    }
                }
            }

    usage = Client().get_usage("123456789012", smart_meter_code="SMR")

    assert usage.current_usage_kwh == 815
    assert usage.current_cost == 175.76
    assert usage.projected_cost == 227.45


def test_usage_does_not_treat_historical_month_totals_as_current_values():
    class Client(MyTNBClient):
        def __init__(self):
            super().__init__(username="user@example.test", password="secret")
            self.user = {"UserID": "user-id"}

        def post_v7_service(self, service_name, request):
            assert service_name == "GetAccountUsage"
            return {
                "data": {
                    "ByMonth": {
                        "Months": [
                            {
                                "UsageTotal": "682",
                                "AmountTotal": "249.80",
                                "UsageUnit": "kWh",
                                "BillingStartDate": "20260103",
                                "BillingEndDate": "20260202",
                            },
                            {
                                "UsageTotal": "527",
                                "AmountTotal": "181.65",
                                "UsageUnit": "kWh",
                                "BillingStartDate": "20260603",
                                "BillingEndDate": "20260702",
                            },
                        ]
                    }
                }
            }

    usage = Client().get_usage("123456789012")

    assert usage.current_usage_kwh is None
    assert usage.current_cost is None
    assert usage.projected_cost is None


def test_get_summaries_reuses_returned_accounts():
    class Client(MyTNBClient):
        def __init__(self):
            super().__init__()
            self.seen_accounts = []

        def get_accounts(self):
            return [
                self._parse_account({"accNum": "123456789013", "ownerName": "A"}),
                self._parse_account({"accNum": "123456789014", "ownerName": "B"}),
            ]

        def get_account_summary(self, account):
            self.seen_accounts.append(account.account_number)
            return {"account": {"account_number": account.account_number}}

    client = Client()

    assert client.get_summaries() == [
        {"account": {"account_number": "123456789013"}},
        {"account": {"account_number": "123456789014"}},
    ]
    assert client.seen_accounts == ["123456789013", "123456789014"]


def test_summary_only_calls_sensor_backing_endpoints():
    class Client(MyTNBClient):
        def __init__(self):
            super().__init__()
            self.calls = []

        def get_usage(self, account_number, *, is_owned=None, account_type=None, smart_meter_code=None):
            self.calls.append("usage")
            return UsageSummary(account_number=account_number)

        def get_last_bill(self, account_number, *, is_owned=None):
            self.calls.append("last_bill")
            return Bill(account_number=account_number)

        def get_account_due_amount(self, account_number, *, is_owned=None):
            raise AssertionError("summary should not call due amount")

        def get_account_status(self, account_number, *, is_owned=None):
            raise AssertionError("summary should not call account status")

    client = Client()
    summary = client.get_account_summary(Account(account_number="123456789012", is_owned=True))

    assert client.calls == ["usage", "last_bill"]
    assert set(summary) == {"account", "usage", "last_bill"}


def test_token_methods_store_returned_tokens():
    class Client(MyTNBClient):
        def __init__(self):
            super().__init__(username="user@example.test", password="secret")
            self.user = {"userID": "user-id"}

        def post_identity_plain(self, path, request):
            assert path == "/Identity/GenerateAccessToken?environment=Prod"
            assert request == {"Channel": "myTNB_API_Mobile", "UserId": "user-id"}
            return {"statusDetail": {"code": "7200"}, "content": {"accessToken": "access-token"}}

        def post_user_service_token_plain(self, path, request):
            assert path == "/general/user-svc/api/v1/token/GetAccessToken?environment=Prod"
            assert request == {"Channel": "myTNB_API_Mobile", "UserId": "user-id"}
            return {"statusDetail": {"code": "7200"}, "content": {"accessToken": "user-service-token"}}

    client = Client()

    assert client.generate_access_token() == "access-token"
    assert client.get_user_service_access_token() == "user-service-token"
    assert client.access_token == "access-token"
    assert client.user_service_access_token == "user-service-token"


def _public_key_xml(private_key) -> str:
    numbers = private_key.public_key().public_numbers()
    modulus = numbers.n.to_bytes((numbers.n.bit_length() + 7) // 8, "big")
    exponent = numbers.e.to_bytes((numbers.e.bit_length() + 7) // 8, "big")
    return (
        "<RSAKeyValue>"
        f"<Modulus>{base64.b64encode(modulus).decode('ascii')}</Modulus>"
        f"<Exponent>{base64.b64encode(exponent).decode('ascii')}</Exponent>"
        "</RSAKeyValue>"
    )
