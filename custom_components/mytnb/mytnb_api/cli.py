"""Command-line interface for mytnb-api."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from dataclasses import is_dataclass
from typing import Any

from .client import DEFAULT_APP_BASE_URL, DEFAULT_BASE_URL, DEFAULT_CORE_BASE_URL, MyTNBClient
from .exceptions import MyTNBError
from .secrets import load_openclaw_auth_profile


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = args.func(args)
    except MyTNBError as exc:
        print(f"mytnb: {exc}", file=sys.stderr)
        return 1
    if result is not None:
        print_json(result)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only myTNB API CLI")
    parser.add_argument("--base-url", default=os.getenv("MYTNB_BASE_URL"))
    parser.add_argument("--app-base-url", default=os.getenv("MYTNB_APP_BASE_URL"))
    parser.add_argument("--core-base-url", default=os.getenv("MYTNB_CORE_BASE_URL"))
    parser.add_argument("--username", default=os.getenv("MYTNB_USERNAME"))
    parser.add_argument("--password", default=os.getenv("MYTNB_PASSWORD"))
    parser.add_argument("--device-id", default=os.getenv("MYTNB_DEVICE_ID"), help=argparse.SUPPRESS)
    parser.add_argument("--fcm-token", default=os.getenv("MYTNB_FCM_TOKEN"), help=argparse.SUPPRESS)
    parser.add_argument("--app-version", default=os.getenv("MYTNB_APP_VERSION"), help=argparse.SUPPRESS)
    parser.add_argument("--version-code", default=os.getenv("MYTNB_VERSION_CODE"), help=argparse.SUPPRESS)
    parser.add_argument("--os-version", default=os.getenv("MYTNB_OS_VERSION"), help=argparse.SUPPRESS)
    parser.add_argument("--device-desc", default=os.getenv("MYTNB_DEVICE_DESC"), help=argparse.SUPPRESS)
    parser.add_argument("--timeout", type=float, default=float(os.getenv("MYTNB_TIMEOUT", "30")))
    parser.add_argument("--x-api-key", default=os.getenv("MYTNB_X_API_KEY"), help=argparse.SUPPRESS)
    parser.add_argument("--identity-x-api-key", default=os.getenv("MYTNB_IDENTITY_X_API_KEY"), help=argparse.SUPPRESS)
    parser.add_argument("--api-key", default=os.getenv("MYTNB_API_KEY"), help=argparse.SUPPRESS)
    parser.add_argument("--api-key-id", default=os.getenv("MYTNB_API_KEY_ID"), help=argparse.SUPPRESS)
    parser.add_argument("--public-key-xml", default=os.getenv("MYTNB_PUBLIC_KEY_XML"), help=argparse.SUPPRESS)
    parser.add_argument("--legacy-unencrypted", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--profile", default=os.getenv("MYTNB_PROFILE", "mytnb"), help="OpenClaw auth profile name")
    parser.add_argument("--secrets-file", default=os.getenv("OPENCLAW_SECRETS_FILE"), help="OpenClaw secrets file path")
    parser.add_argument("--no-secrets", action="store_true", help="Do not read OpenClaw secrets.json")

    subparsers = parser.add_subparsers(required=True)

    login = subparsers.add_parser("login", help="Authenticate and print the non-secret response")
    login.set_defaults(func=lambda args: client_from_args(args).login())

    token = subparsers.add_parser("tokens", help="Authenticate and generate access tokens")
    token.set_defaults(func=cmd_tokens)

    accounts = subparsers.add_parser("accounts", help="List linked accounts")
    accounts.set_defaults(func=lambda args: client_from_args(args).get_accounts())

    usage = subparsers.add_parser("usage", help="Read current usage for one account")
    usage.add_argument("--account-number")
    usage.set_defaults(func=cmd_usage)

    bill = subparsers.add_parser("last-bill", help="Read latest bill info for one account")
    bill.add_argument("--account-number")
    bill.set_defaults(func=cmd_last_bill)

    summary = subparsers.add_parser("summary", help="Read account, usage, latest bill, due, and status")
    summary.add_argument("--account-number")
    summary.add_argument("--all", action="store_true", help="Read summaries for all linked accounts")
    summary.set_defaults(func=cmd_summary)

    raw = subparsers.add_parser("raw", help="Call an allowed read-only endpoint and print raw normalized JSON")
    raw.add_argument("endpoint", choices=["accounts", "usage", "last-bill", "due", "status"])
    raw.add_argument("--account-number")
    raw.set_defaults(func=cmd_raw)

    return parser


def client_from_args(args: argparse.Namespace) -> MyTNBClient:
    profile: dict[str, Any] = {}
    if not args.no_secrets:
        profile = load_openclaw_auth_profile(args.profile, secrets_file=args.secrets_file)
    username = args.username or profile.get("username")
    password = args.password or profile.get("password")
    if username and not password:
        password = getpass.getpass("myTNB password: ")
    return MyTNBClient(
        username=username,
        password=password,
        base_url=args.base_url or profile.get("baseUrl") or DEFAULT_BASE_URL,
        app_base_url=args.app_base_url or profile.get("appBaseUrl") or DEFAULT_APP_BASE_URL,
        core_base_url=args.core_base_url or profile.get("coreBaseUrl") or DEFAULT_CORE_BASE_URL,
        timeout=args.timeout,
        device_id=args.device_id or profile.get("deviceId") or profile.get("device_id"),
        fcm_token=args.fcm_token or profile.get("fcmToken") or profile.get("fcm_token"),
        app_version=args.app_version or profile.get("appVersion") or profile.get("app_version") or "4.1.1",
        version_code=args.version_code or profile.get("versionCode") or profile.get("version_code") or "1491",
        os_version=args.os_version or profile.get("osVersion") or profile.get("os_version") or "Android",
        device_desc=args.device_desc or profile.get("deviceDesc") or profile.get("device_desc") or "",
        x_api_key=args.x_api_key or profile.get("xApiKey") or profile.get("x_api_key"),
        identity_x_api_key=(
            args.identity_x_api_key
            or profile.get("identityXApiKey")
            or profile.get("identity_x_api_key")
            or profile.get("identityXAPIKey")
        ),
        api_key=args.api_key or profile.get("apiKey") or profile.get("api_key"),
        api_key_id=args.api_key_id or profile.get("apiKeyID") or profile.get("apiKeyId") or profile.get("api_key_id"),
        public_key_xml=args.public_key_xml or profile.get("publicKeyXml"),
        encrypted=not args.legacy_unencrypted,
    )


def cmd_usage(args: argparse.Namespace) -> Any:
    client = client_from_args(args)
    account = select_account_number(client, args.account_number)
    return client.get_usage(
        account.account_number,
        is_owned=account.is_owned,
        account_type=account.account_type,
        smart_meter_code=account.smart_meter_code,
    )


def cmd_tokens(args: argparse.Namespace) -> Any:
    client = client_from_args(args)
    client.login()
    access_token = client.generate_access_token()
    user_service_access_token = client.get_user_service_access_token()
    return {
        "accessToken": {"present": bool(access_token), "length": len(access_token)},
        "userServiceAccessToken": {"present": bool(user_service_access_token), "length": len(user_service_access_token)},
    }


def cmd_last_bill(args: argparse.Namespace) -> Any:
    client = client_from_args(args)
    account = select_account_number(client, args.account_number)
    return client.get_last_bill(account.account_number, is_owned=account.is_owned)


def cmd_summary(args: argparse.Namespace) -> Any:
    client = client_from_args(args)
    if args.all:
        if args.account_number:
            raise MyTNBError("--all cannot be combined with --account-number")
        return client.get_summaries()
    return client.get_summary(args.account_number)


def cmd_raw(args: argparse.Namespace) -> Any:
    client = client_from_args(args)
    if args.endpoint == "accounts":
        return [to_jsonable(account) for account in client.get_accounts()]
    account = select_account_number(client, args.account_number)
    if args.endpoint == "usage":
        return client.get_usage(
            account.account_number,
            is_owned=account.is_owned,
            account_type=account.account_type,
            smart_meter_code=account.smart_meter_code,
        ).raw
    if args.endpoint == "last-bill":
        return client.get_bill_history(account.account_number, is_owned=account.is_owned)
    if args.endpoint == "due":
        return client.get_account_due_amount(account.account_number, is_owned=account.is_owned)
    if args.endpoint == "status":
        return client.get_account_status(account.account_number, is_owned=account.is_owned)
    raise AssertionError(args.endpoint)


def select_account_number(client: MyTNBClient, account_number: str | None):
    accounts = client.get_accounts()
    if account_number is None:
        if not accounts:
            raise MyTNBError("no accounts returned")
        return accounts[0]
    for account in accounts:
        if account.account_number == account_number:
            return account
    raise MyTNBError(f"account {account_number} was not returned by account list")


def print_json(value: Any) -> None:
    print(json.dumps(to_jsonable(value), indent=2, sort_keys=True))


def to_jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return {name: to_jsonable(getattr(value, name)) for name in value.__dataclass_fields__}
    if isinstance(value, list):
        return [to_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    return value


if __name__ == "__main__":
    raise SystemExit(main())
