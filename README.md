# myTNB for Home Assistant

Read-only Home Assistant custom integration for Malaysia myTNB electricity
accounts.

This repository is prepared for HACS and exposes linked TNB accounts as sensors
for current usage, bill-so-far, projected cost, billing cycle dates, and latest
bill information.

The integration polls myTNB hourly by default. The interval is adjustable from
the integration options, with a conservative 15 minute minimum.

## Status

This is an early skeleton around the working read-only myTNB API client. The
client has been live-tested against myTNB 4.1.1 with sanitized output:

- linked accounts returned
- current usage returned
- current kWh normalized
- bill-so-far and projected cost normalized
- billing cycle dates normalized
- latest bill amount/date/number normalized

No write/payment/profile-changing endpoints are implemented.

## Sensors

The initial sensor set is created per linked account:

- current usage, in kWh
- bill so far, in MYR
- projected bill, in MYR
- latest bill amount, in MYR
- latest bill date

Additional cycle and bill metadata is exposed as non-sensitive state attributes.
Raw API payloads are kept inside the Python client for diagnostics but are not
published as Home Assistant entity attributes.

Data is refreshed by a Home Assistant `DataUpdateCoordinator`, so all account
sensors update together on the configured interval.

## Installation

### HACS Development Install

1. Add this repository as a custom HACS integration repository.
2. Install `myTNB`.
3. Restart Home Assistant.
4. Add the integration from **Settings -> Devices & services -> Add Integration -> myTNB**.

### Manual Install

Copy `custom_components/mytnb` into your Home Assistant
`config/custom_components/` directory and restart Home Assistant.

## Configuration

The config flow asks for:

- myTNB username
- myTNB password
- app API key ID
- core `x-api-key`
- identity `x-api-key`, optional
- device ID, optional
- FCM token, optional
- app/version fields, optional
- public key XML

The recovered app constants are intentionally not documented in this public
README. Keep them in Home Assistant secrets or the config entry, and do not log
them. The repository does not bundle recovered key material.

After setup, open the integration options to adjust the polling interval. The
default is `60` minutes.

## Developer Setup

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e . pytest
pytest -q
```

The vendored API client lives in:

```text
custom_components/mytnb/mytnb_api/
```

The reverse-engineering notes live in:

```text
docs/mytnb-apk-rest-api-analysis.md
```

## CLI

The moved API client still includes the diagnostic CLI entry point when the repo
is installed as an editable Python project:

```bash
mytnb accounts
mytnb summary
mytnb summary --all
mytnb usage --account-number 220000000000
mytnb last-bill --account-number 220000000000
```

`mytnb summary --all` is the best shape for the Home Assistant coordinator
refresh: it logs in once, reads linked accounts, then returns one read-only
summary per account.

## API Notes

Current myTNB 4.1.1 requests use the app wrapper shape
`{"dt":{"ae","ak","av"}}`, matching the app's encrypted request manager:
compact JSON payload, AES-CBC with a fresh key/IV, and RSA OAEP-SHA1 encryption
of the AES key.

Current usage responses place important values under `data.OtherUsageMetrics`:

- `Usage[]` key `CURRENTUSAGE` -> `current_usage_kwh`
- `Cost[]` key `CURRENTCOST` -> `current_cost`
- `Cost[]` key `PROJECTEDCOST` -> `projected_cost`
- `CurrentCycleStartDate` and billing end fields -> cycle date fields

Legacy response field fallbacks remain in the client for older response shapes.

## Safety

The integration intentionally does not expose destructive or state-changing
endpoints such as payments, account linking/removal, profile updates,
notification preference changes, feedback submission, SMR submission, or
appointment changes.

Do not publish account numbers, raw live payloads, bill values, passwords,
tokens, API keys, recovered constants, or device identifiers in issues or logs.
