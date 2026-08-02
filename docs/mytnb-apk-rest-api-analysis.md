# myTNB APK REST/API Reverse Engineering

Static analysis target set:

- Newer APK: `apk/myTNB 4.1.1.apk`, version `4.1.1`, build `1491`, SHA-256 `d6958f2464fbfe03735ab717ccdaea47f11b0e4c38a76713779331c6826694ce`
- Newer full split package: `apk/myTNB_com,mytnb,mytnb_4,1,1.apks`, version `4.1.1`, build `1491`
- Older full APK: `apk/com-mytnb-mytnb-616-65717462-2cd9b1f8feb9ba8718a3c3fb2a125a87.apk`, package `com.mytnb.mytnb`, versionName `v3.0.1`, versionCode `616`, SHA-256 `f55a8362c8c0e059a2e4952d60c91db94a0bfcff6557df164273e15281313d6e`
- Analysis roots: `apk-analysis/mytnb-4.1.1/`, `apk-analysis/mytnb-4.1.1-apks/`, and `apk-analysis/mytnb-616/`
- Analysis date: `2026-08-01`

This document is static reverse-engineering only. It does not include live credentials, live account data, token values, API keys beyond public configuration names, or customer PII. The older APK contains raw sample response files with realistic-looking names, IC numbers, account numbers, and addresses; those were intentionally not copied into this report.

## Executive Summary

The newly uploaded APK is older, but it is the useful one. Unlike the 4.1.1 APK, it is a monolithic Xamarin Android package that includes `assemblies/assemblies.blob`, `assemblies/assemblies.manifest`, and native Xamarin runtime libraries for all ABIs. Decoding the Xamarin `XABA` assembly store recovered clean .NET assemblies including:

- `myTNB.Mobile.dll` - shared managers, API interfaces, AWS/API/Sitecore service clients, request/response models.
- `myTNB-Android.dll` - Android screens/presenters plus many app-specific API interfaces.
- `Refit.dll`, `Newtonsoft.Json.dll`, `System.Net.Http.dll`, JWT libraries, Sitecore SDK, Firebase libraries.

High-confidence results from the older APK:

- `149` HTTP method/path bindings were recovered from Refit attributes, with `142` unique paths.
- Most legacy customer/account/payment/SMR/feedback calls are JSON-over-ASMX endpoints under `/v7/mytnbws.asmx/...`.
- Billing receipt calls use `/v5/my_BillingSSP.asmx/...` and one device update path uses lowercase `/v5/my_billingssp.asmx/...`.
- Newer services use JSON REST paths under `https://api.mytnb.com.my`, including Identity, Account, Eligibility, BillRendering, AutoOptInSchedule, and `myhome`/application status paths.
- Sitecore content/auth is present via `https://sitecore.tnb.com.my/` and `/sitecore/api/ssc/auth/login`.
- Google Maps/Places/Geocode calls are made against `https://maps.googleapis.com`.

The initial 4.1.1 base APK was useful as architecture evidence but did not carry
the managed API client payload. The older APK provided the first route catalog,
and the later full 4.1.1 split package provided the current encrypted wrapper
and payload shapes needed for the working read-only client.

## Current Read-Only Wrapper Status

Follow-up analysis of the full myTNB 4.1.1 split package recovered the current
managed payload and request wrapper. The read-only Python implementation lives
in `mytnb-wrapper/` and is prepared as a future Home Assistant integration
dependency.

Implemented read-only API flow:

- Login posts the current nested `IsUserAuthV4` request shape to
  `https://mytnbapp.tnb.com.my/v7/mytnbws.asmx/IsUserAuthV4`.
- Current app requests are wrapped as `{"dt":{"ae","ak","av"}}`, matching
  `APISecurityManager.GetEncryptedRequest`: compact JSON payload, AES-CBC with
  a fresh key/IV, and RSA OAEP-SHA1 encryption of the AES key.
- Account list uses `POST https://api.mytnb.com.my/core/api/v3/account/GetAccount`
  with encrypted JSON and `featureInfo: []`.
- Read-only service calls currently covered:
  `GetAccountUsage`, `GetAccountUsageSmart`, `GetAccountDueAmount`,
  `GetAccountStatus`, and `GetBillHistory`.
- Identity/token diagnostics are implemented for
  `/Identity/GenerateAccessToken?environment=Prod` and
  `/general/user-svc/api/v1/token/GetAccessToken?environment=Prod`.

Current request payload details used by the wrapper:

| Call | Current request details |
|---|---|
| `IsUserAuthV4` | Nested `usrInf`, `deviceInf`, and `password`. `usrInf.sec_auth_k1` must use the current app global API key id constant. |
| `/v3/account/GetAccount` | `LastSyncDateTime`, current `usrInf`, `deviceInf`, and `featureInfo: []`. |
| `GetAccountDueAmount` | `contractAccount`, `isOwnedAccount`, `usrInf`. |
| `GetAccountStatus` | `contractAccount`, `isOwner`, `usrInf`. |
| `GetAccountUsage` | `contractAccount`, `isOwner`, `usrInf`, `accountType`. |
| `GetAccountUsageSmart` | `contractAccount`, `isOwner`, `metercode`, `usrInf`. |
| `GetBillHistory` | `usrInf`, `contractAccount`, `isOwnedAccount`. |

Current normalized wrapper outputs:

| Model/field | Source shape |
|---|---|
| `Account.account_number` | Account list `accNum`/legacy account-number variants. |
| `Account.account_type` | Account list `accountTypeId`/legacy account-type variants. |
| `Account.is_owned` | Account list ownership flag. |
| `Account.smart_meter_code` | Account list smart-meter code, when present. |
| `UsageSummary.current_usage_kwh` | `data.OtherUsageMetrics.Usage[]` item with `Key=CURRENTUSAGE`; legacy usage-total fallbacks retained. |
| `UsageSummary.current_cost` | `data.OtherUsageMetrics.Cost[]` item with `Key=CURRENTCOST`; legacy amount fallbacks retained. |
| `UsageSummary.projected_cost` | `data.OtherUsageMetrics.Cost[]` item with `Key=PROJECTEDCOST`. |
| `UsageSummary.cycle_start_date` | `CurrentCycleStartDate` / billing start fallback fields. |
| `UsageSummary.cycle_end_date` | `CurrentBillingEndDate` / billing end fallback fields. |
| `Bill.amount` | Bill history `AmPayable`/legacy amount variants. |
| `Bill.bill_date` | Bill history `DtBill`/legacy bill-date variants. |
| `Bill.bill_number` | Bill history `NrBill`/legacy bill-number variants. |

CLI surface:

```bash
mytnb accounts
mytnb usage --account-number 220000000000
mytnb last-bill --account-number 220000000000
mytnb summary
mytnb summary --all
```

`mytnb summary --all` is the recommended shape for a Home Assistant-style
coordinator refresh because it logs in once, lists linked accounts, and returns
one read-only summary per account.

Live verification was intentionally sanitized: two linked account summaries
were returned with normalized current kWh, bill-so-far, projected cost, billing
cycle dates, and last-bill fields present. This report does not include account
numbers, raw live payloads, bill values, token values, passwords, API keys, or
recovered secret constants.

## Tooling And Extraction Notes

Commands and tooling used:

```bash
apktool d -f -o apk-analysis/mytnb-616/apktool 'apk/com-mytnb-mytnb-616-65717462-2cd9b1f8feb9ba8718a3c3fb2a125a87.apk'
unzip -o 'apk/com-mytnb-mytnb-616-65717462-2cd9b1f8feb9ba8718a3c3fb2a125a87.apk' 'assemblies/*' -d apk-analysis/mytnb-616/raw
```

Tool versions:

- apktool `2.7.0-dirty`
- jadx `1.5.6`
- Python metadata helpers in isolated venv: `dnfile 0.18.0`, `lz4 4.4.5`, `pefile 2024.8.26`

The assembly blob format was decoded as:

- Blob magic: `XABA`
- Header: 20 bytes
- Entry count: 147
- Entry descriptor size: 24 bytes
- Assembly payload records: `XALZ` header + LZ4 block
- Decompressed records are normal PE32 Mono/.NET DLLs

## APK Architecture Comparison

| Area | v4.1.1 base APK | v3.0.1 uploaded APK |
|---|---|---|
| Packaging | Split-install base APK | Monolithic APK |
| Version/build | `4.1.1` / `1491` | `v3.0.1` / `616` |
| Required split types | `base__abi`, `base__density` | None visible |
| Native libs | Not in base payload | `libxamarin-app.so`, Mono runtime libs, SQLite/OpenCV/card.io libs for multiple ABIs |
| Managed payload | Referenced but missing | `assemblies.blob` + `assemblies.manifest` present |
| REST extraction | Not possible route-by-route | Successful Refit route recovery |
| Manifest security flags | `allowBackup=false`, `usesCleartextTraffic=false` | `allowBackup=true`, `usesCleartextTraffic=true`, `extractNativeLibs=true` |

## Network Architecture

The app uses several API families:

| Family | Main evidence | Likely base host |
|---|---|---|
| Legacy myTNB ASMX | Refit methods under `/v7/mytnbws.asmx/...` | `https://api.mytnb.com.my` or ASMX staging/prod base selected by config |
| Billing SSP | `/v5/my_BillingSSP.asmx/...` and `/v5/my_billingssp.asmx/...` | Same API base family |
| AWS/newer REST | `/Identity`, `/general/user-svc`, `/Account/api`, `/Eligibility`, `/BillRendering`, `/AutoOptInSchedule`, `/myhome/...` | `https://api.mytnb.com.my`, staging/core variants also present |
| Core/API prefix routes | `/{urlPrefix}/ApplicationStatus`, scheduler, rating, payment, home services | Runtime `urlPrefix` under API/core base |
| Sitecore CMS | `/sitecore/api/ssc/auth/login`, `/sitecore/content/myTNBapp/...` | `https://sitecore.tnb.com.my/` |
| Google Maps | `/maps/api/place/...`, `/maps/api/geocode/json` | `https://maps.googleapis.com` |
| WebView/SSO | `myhome`, DBR, OVIS, payment deep links | `https://myhome.mytnb.com.my`, `https://dbr.mytnb.com.my`, `https://mytnbappwv.ovis.tnb.com.my` |

## Hosts And Environment Strings

High-signal host/base URL strings recovered from decoded assemblies:

| Host/base URL | Purpose/notes |
|---|---|
| `https://api.mytnb.com.my` | Production API base. |
| `https://api.mytnb.com.my/core/api` | Production core API base. |
| `https://api.mytnb.com.my/Identity/api/v1` | Identity/access-token service base. |
| `https://api.mytnb.com.my/Eligibility/api/v1` | Eligibility service base. |
| `https://api.mytnb.com.my/BillRendering/api/v1` | Digital bill rendering service base. |
| `https://api.mytnb.com.my/StagedData/api/v1` | Staged data service base. |
| `https://stagingapi.mytnb.com.my/asmx` | Staging ASMX base. |
| `https://stagingapi.mytnb.com.my/asmx-97` | Staging ASMX variant. |
| `https://stagingapi.mytnb.com.my/asmx-98` | Staging ASMX variant. |
| `https://stagingapi.mytnb.com.my/core/api` | Staging core API. |
| `https://mytnb-core-staging-362772745.ap-southeast-1.elb.amazonaws.com/api` | AWS ELB staging core API. |
| `https://mobiletestingws.tnb.com.my` and `http://mobiletestingws.tnb.com.my/api` | Mobile testing API host. |
| `http://10.215.128.162:99`, `http://10.215.128.191:88/89/97/99`, `http://10.215.70.246/`, `http://10.215.70.248/` | Internal/dev network hosts. |
| `https://sitecore.tnb.com.my/` | Sitecore CMS/content API. |
| `https://maps.googleapis.com` | Maps/Places/Geocode API. |
| `https://mytnbapp.tnb.com.my` | App/web host. |
| `https://mytnbappwv.ovis.tnb.com.my`, `http://dev-mytnbappwv.tnbovis.com`, `http://qa-mytnbappwv.tnbovis.com` | OVIS WebView hosts. |
| `https://dbr.mytnb.com.my/DigitalBill/Start`, `https://dbr.mytnb.com.my/PaperBill/OptIn`, `https://dbr.mytnb.com.my/Sso?s={0}` | Digital bill rendering and SSO web flows. |
| `https://myhome.mytnb.com.my/Sso?s={0}` | myHome SSO web flow. |
| `https://mytnbapp.page.link` | Firebase Dynamic Links host. |

Auth/header-related strings:

- `Authorization`
- `Bearer `
- `Content-Type: application/json`
- `Content-Type:application/json; charset=utf-8`
- `Content-Type: application/pdf`
- `x-api-key`
- `API_KEY_ID`
- `accessToken`, `AccessToken`, `UserServiceAccessToken`
- `TNBTOKEN_SUBJECT`, `TNBTOKEN_SUBJECT_V2`
- `MYTNBAPP_SSMR_OCR_`

## Endpoint Catalog: Newer REST/AWS/Core APIs

These routes are recovered from Refit attributes in `myTNB.Mobile.dll` and selected Android interfaces. Paths containing `{urlPrefix}` are runtime-composed prefixes.

| Verb | Path | Client method | Source |
|---|---|---|---|
| `POST` | `/Eligibility/api/v1/Eligibility/GetEligibility` | `IEligibilityService.PostEligibility` | shared `myTNB.Mobile.dll` |
| `GET` | `/billrendering/{ca}` | `IDBRService.GetBillRendering` | shared `myTNB.Mobile.dll` |
| `POST` | `/BillRendering/GetMultiple` | `IDBRService.PostMultiBillRendering` | shared `myTNB.Mobile.dll` |
| `POST` | `/BillRendering/BREligibilityIndicators` | `IDBRService.PostBREligibilityIndicators` | shared `myTNB.Mobile.dll` |
| `POST` | `/AutoOptInSchedule/GetAutoOptInCa` | `IDBRService.PostGetAutoOptInCa` | shared `myTNB.Mobile.dll` |
| `PATCH` | `/AutoOptInSchedule/UpdateAutoOptInCa` | `IDBRService.PatchUpdateAutoOptInCa` | shared `myTNB.Mobile.dll` |
| `POST` | `/myhome/nc-svc/api/v1/NC/DeleteDraft?referenceNo={referenceNo}` | `IApplicationStatusService.PostDeleteNCDraft` | shared `myTNB.Mobile.dll` |
| `POST` | `/myhome/nc-svc/api/v1/NC/GetNCDraftApplications` | `IApplicationStatusService.PostGetNCDraftApplications` | shared `myTNB.Mobile.dll` |
| `POST` | `/Account/api/v1/AccountDetails/AccountStatement` | `IAccountStatementService.PostAccountStatement` | shared `myTNB.Mobile.dll` |
| `POST` | `/Account/api/v1/AccountDetails/AccountStatementNotification` | `IAccountStatementService.PostAccountStatementNotification` | shared `myTNB.Mobile.dll` |
| `POST` | `/Identity/GenerateAccessToken` | `IAccessTokenService.GenerateAccessToken` | shared `myTNB.Mobile.dll` |
| `POST` | `/general/user-svc/api/v1/token/GetAccessToken` | `IAccessTokenService.GetUserServiceAccessToken` | shared `myTNB.Mobile.dll` |
| `POST` | `/v3/launch/GetAppLaunchMasterData` | `IServiceV6.GetAppLaunchMasterDataAWS` | Android `myTNB-Android.dll` |
| `POST` | `/v3/account/Getaccount` | `IServiceV6.GetCustomerAccountListAppLaunch` | Android `myTNB-Android.dll` |
| `POST` | `/v2/UserInfo/UpdateUserInfoDevice` | `IServiceV6.UpdateUserInfoDevice` | Android `myTNB-Android.dll` |
| `POST` | `/v2/UserInfo/GetIdentificationNo` | `IServiceV6.GetIdentificationNo` | Android `myTNB-Android.dll` |
| `POST` | `/{urlPrefix}/sitecore/api/ssc/auth/login` | `IAuthenticateService.OnLogin` | shared `myTNB.Mobile.dll` |
| `GET` | `/{urlPrefix}/AvailableAppointment?businessArea={businessArea}` | `ISchedulerService.GetAvailableAppointment` | shared `myTNB.Mobile.dll` |
| `POST` | `/{urlPrefix}/SetAppointment` | `ISchedulerService.SetAppointment` | shared `myTNB.Mobile.dll` |
| `GET` | `/{urlPrefix}/CustomerRatingMaster?categoryID={categoryID}` | `IRatingService.GetCustomerRatingMaster` | shared `myTNB.Mobile.dll` |
| `POST` | `/{urlPrefix}/SubmitRating` | `IRatingService.SubmitRating` | shared `myTNB.Mobile.dll` |
| `POST` | `/{urlPrefix}/ApplicationPayment` | `IPaymentService.ApplicationPayment` | shared `myTNB.Mobile.dll` |
| `POST` | `/{urlPrefix}/GetApplicationsPaidDetails` | `IPaymentService.GetApplicationsPaidDetails` | shared `myTNB.Mobile.dll` |
| `GET` | `/{urlPrefix}/GetTaxInvoiceForApplicationPayment?srNumber={srNumber}` | `IPaymentService.GetTaxInvoice` | shared `myTNB.Mobile.dll` |
| `POST` | `/{urlPrefix}/GetServicesV4` | `IHomeService.PostServices` | shared `myTNB.Mobile.dll` |
| `POST` | `/{urlPrefix}/SaveFeatureInfo` | `IFeatureInfoService.SaveFeatureInfo` | shared `myTNB.Mobile.dll` |
| `GET` | `/{urlPrefix}/SearchApplicationType?lang={language}` | `IApplicationStatusService.SearchApplicationType` | shared `myTNB.Mobile.dll` |
| `GET` | `/{urlPrefix}/ApplicationStatus?lang={language}&applicationType={applicationType}&searchType={searchType}&searchTerm={searchTerm}` | `IApplicationStatusService.GetApplicationStatus` | shared `myTNB.Mobile.dll` |
| `POST` | `/{urlPrefix}/SaveApplication` | `IApplicationStatusService.SaveApplication` | shared `myTNB.Mobile.dll` |
| `GET` | `/{urlPrefix}/AllApplications?lang={language}&Page={page}&Limit={limit}&SortBy={sortBy}&SortDirection={sortDirection}&ReferenceNo={referenceNo}&SrNo={srNo}&ApplicationType={applicationType}&StatusId={statusId}&StatusDescription={statusDescription}&CreatedDateFrom={createdDateFrom}&CreatedDateTo={createdDateTo}` | `IApplicationStatusService.GetAllApplications` | shared `myTNB.Mobile.dll` |
| `GET` | `/{urlPrefix}/ApplicationDetail?lang={language}&applicationType={applicationType}&searchTerm={searchTerm}&system={system}` | `IApplicationStatusService.GetApplicationDetail` | shared `myTNB.Mobile.dll` |
| `POST` | `/{urlPrefix}/RemoveApplication` | `IApplicationStatusService.RemoveApplication` | shared `myTNB.Mobile.dll` |
| `GET` | `/{urlPrefix}/SearchApplicationByCA?CANumber={accountNumber}` | `IApplicationStatusService.GetApplicationsByCA` | shared `myTNB.Mobile.dll` |
| `GET` | `/{urlPrefix}/SyncSrApplication` | `IApplicationStatusService.SyncSRApplication` | shared `myTNB.Mobile.dll` |

## Endpoint Catalog: Legacy ASMX And Billing APIs

These routes are mostly JSON-over-ASMX style calls. The Refit interfaces mark them as HTTP `POST` even when the name is `Get...`.

| Verb | Path | Client method | Source |
|---|---|---|---|
| `POST` | `/v7/mytnbws.asmx/SubmitSMRMeterReading` | `SubmitMeterReadingApi.SubmitSMRMeetingReading` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetMeterReadingOCRValue` | `SubmitMeterReadingApi.GetMeterReadingOCRValue` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetCARegisteredContactInfo` | `CARegisteredContactInfoApi.GetRegisteredContactInfo` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetCAContactDetails` | `SMRregistrationApi.GetRegisteredContactInfo` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SubmitSMRApplication` | `SMRregistrationApi.SubmitSMRApplication` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetAccountsSMREligibility` | `SMRregistrationApi.GetAccountsSMREligibility` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetCAContactDetails` | `SSMRTerminateApi.GetRegisteredContactInfo` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetSMRTerminationReasons` | `SSMRTerminateApi.GetSMRTerminationReasons` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SubmitSMRApplication` | `SSMRTerminateApi.SubmitSMRApplication` | Android `myTNB-Android.dll` |
| `POST` | `/v5/my_BillingSSP.asmx/GetMultiReceiptByTransId` | `GetMultiReceiptByTransId.GetMultiReceiptByTransId` | Android `myTNB-Android.dll` |
| `POST` | `/v5/my_BillingSSP.asmx/GetReceipt` | `GetReceiptApi.GetReceipt` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetLanguagePreference` | `IAccountAPI.GetLanguagePreference` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SaveLanguagePreference` | `IAccountAPI.SaveLanguagePreference` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetAppLaunchMasterData` | `IServiceV6.GetAppLaunchMasterData` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetAccountsV4` | `IServiceV6.GetCustomerAccountList` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/AddTNBAccountToUserReg` | `IServiceV6.AddAccountToCustomer` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/ValidateManualAccountLinking` | `IServiceV6.ValidateManualAccount` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetSearchForAccount` | `IServiceV6.GetSearchForAccount` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetPhoneVerifyStatus` | `IServiceV6.PhoneVerifyStatus` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetAppNotificationChannels` | `IServiceV6.AppNotificationChannels` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetAppNotificationTypes` | `IServiceV6.AppNotificationTypes` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetCustomerAccountsForICNum` | `IServiceV6.CustomerAccountsForICNum` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SubmitFeedback` | `IServiceV6.SubmitFeedback` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SubmitFeedbackWithContactDetails` | `IServiceV6.SubmitEnquiry` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SubmitEnquiry` | `IServiceV6.SubmitEnquiryWithType` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetSubmittedFeedbackList` | `IServiceV6.SubmittedFeedbackList` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetOvervoltageClaimDetail` | `IServiceV6.OvervoltageClaimDetail` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/TriggerOVISServices` | `IServiceV6.TriggerOVISServices` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetLocationsByKeyword` | `IServiceV6.LocationsByKeyword` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/IsUserAuthV2` | `IServiceV6.UserAuthenticate` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/IsUserAuthV4` | `IServiceV6.UserAuthenticateLoginNew` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/CancelInvitation_OT` | `IServiceV6.CancelInvitation_OT` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SendReInviteEmail` | `IServiceV6.SendReInviteEmail` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/AddUserAccess_OT` | `IServiceV6.AddUserAcess_OT` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/RemoveUserAccess_OT` | `IServiceV6.RemoveUserAcess_OT` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetAccountActivityLogList` | `IServiceV6.GetAccountActivityLogList` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/UpdateAccountAccessRight` | `IServiceV6.UpdateAccountAccessRight` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/AddAccountsV4` | `IServiceV6.AddMultipleAccounts_OT` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/ValidateManualAccountLinking_OT` | `IServiceV6.ValidateManualAccount_OT` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetAccountAccessRightList` | `IServiceV6.GetAccountAccessRightList` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetAccountAccessRight` | `IServiceV6.GetAccountAccessRight` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetReviewAccount` | `IServiceV6.GetReviewAccount` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/CreateNewUserWithTokenV2` | `IServiceV6.CreateNewUserWithToken_OT` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetRegisteredUserV2` | `IServiceV6.UserAuthenticateEmail` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetRegisteredUserV2` | `IServiceV6.UserAuthenticateID` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/UpdateIdentificationNoV2` | `IServiceV6.UserUpdateIdentifcationNo` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/UpdateUserInfo` | `IServiceV6.UserUpdateName` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SaveUserNotificationTypePreferenceV3` | `IServiceV6.SaveUserNotificationTypePreference` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SaveUserNotificationChannelPreferenceV3` | `IServiceV6.SaveUserNotificationChannelPreference` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetUserNotificationTypePreferencesV4` | `IServiceV6.UserNotificationTypePreferences` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetUserNotificationChannelPreferences` | `IServiceV6.UserNotificationChannelPreferences` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SendRegistrationTokenSMS_OT` | `IServiceV6.SendRegistrationTokenSMS` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetRegisteredCards` | `IServiceV6.GetRegisteredCards` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetSubmittedFeedbackDetails` | `IServiceV6.SubmittedFeedbackDetails` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetSubmittedFeedbackWithContactDetails` | `IServiceV6.SubmittedFeedbackContactDetails` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/CreateNewUserWithToken` | `IServiceV6.CreateNewUserWithToken` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SendResetPasswordCode` | `IServiceV6.SendResetPasswordCode` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/ResetPasswordWithToken` | `IServiceV6.ResetPasswordWithToken` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/LogoutUser` | `IServiceV6.LogoutUser` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/RemoveRegisteredCard` | `IServiceV6.RemoveRegisteredCard` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/ChangeNewPassword` | `IServiceV6.ChangeNewPassword` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SendResetPasswordCode_OT` | `IServiceV6.SendResetPasswordCode_OT` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SendEmailVerification` | `IServiceV6.SendEmailVerification` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SendUpdatePhoneTokenSMSV2` | `IServiceV6.SendUpdatePhoneTokenSMSV2` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/UpdatePhoneNumber` | `IServiceV6.UpdatePhoneNumber` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SubmitRateUs` | `IServiceV6.SubmitRateUs` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SubmitRateUsV2` | `IServiceV6.SubmitRateUsV2` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/UpdateLinkedAccountNickName` | `IServiceV6.UpdateLinkedAccountNickName` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetRateUsQuestions` | `IServiceV6.GetRateUsQuestions` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/ShowEnergyBudgetRatingPage` | `IServiceV6.ShowEnergyBudgetRatingPage` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/ExperienceRatingUserLeaveOut` | `IServiceV6.ExperienceRatingUserLeaveOut` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetLanguagePreference` | `IServiceV6.GetLanguagePreference` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SaveLanguagePreferenceV2` | `IServiceV6.SaveLanguagePreference` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetBillHistory` | `IServiceV6.GetBillHistory` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/RemoveAccountV4` | `IServiceV6.RemoveAccount` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SaveEnergyBudget` | `IServiceV6.SaveEnergyBudget` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetLocations` | `IServiceV6.GetLocations` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetLocationsByKeyword` | `IServiceV6.GetLocationsByKeyword` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetPaymentReceipt` | `IServiceV6.GetPaymentReceipt` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetUserNotifications` | `IServiceV6.GetUserNotifications` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetUserNotificationsV2` | `IServiceV6.GetUserNotificationsV2` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetNotificationDetailedInfo_V2` | `IServiceV6.GetNotificationDetails` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetNotificationDetailsByRequestId` | `IServiceV6.GetNotificationDetailsByRequestId` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetSubscriptionStatus` | `IServiceV6.GetUserServiceDistruptionSub` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/ServiceDisruptionInfo` | `IServiceV6.ServiceDisruptionInfo` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/SDSubmitRateUs` | `IServiceV6.SDSubmitRateUs` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/ShowSDRatingPage` | `IServiceV6.ShowSDRatingPage` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/DeleteUserNotification` | `IServiceV6.DeleteUserNotification` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/ReadUserNotification` | `IServiceV6.ReadUserNotification` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/AddAccountsV3` | `IServiceV6.AddMultipleAccounts` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetAccountsCharges` | `IServiceV6.GetAccountsCharges` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetAccountBillPayHistoryV4` | `IServiceV6.GetAccountBillPayHistory` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetPaymentTransactionId` | `IServiceV6.GetPaymentTransactionId` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/UpdateUserStatusActivate` | `IServiceV6.UpdateUserStatusActivate` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/UpdateUserStatusDeactivate` | `IServiceV6.UpdateUserStatusDeactivate` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/NCAutoAddAccounts` | `IServiceV6.NCAutoAddAccounts` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/UpdateRewards` | `IAddUpdateRewardApi.AddUpdateReward` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetUserRewards` | `IGetUserRewardsApi.GetUserRewards` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetServicesV3` | `IGetServiceApi.GetService` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetAccountsSMRStatus` | `IAccountsSMRStatusApi.AccountsSMRStatusApi` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetIsSmrApplyAllowed` | `IGetIsSmrApplyAllowedApi.GetIsSmrApplyAllowed` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetAccountDueAmount` | `IAmountDueApi.GetAccountDueAmount` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetAccountUsage` | `IUsageHistoryApi.DoQuery` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetAccountUsageSmart` | `IUsageHistoryApi.DoSMQueryV2` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetAccountStatus` | `IGetInstallationDetailsApi.GetInstallationDetails` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetSMRAccountActivityInfo` | `ISMRAccountActivityInfoApi.GetSMRAccountActivityInfo` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/CheckPendingPayments` | `IPaymentStatusApi.GetCheckPendingPayments` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetAccountsBillSummary` | `ISummaryDashBoard.GetLinkedAccountsSummaryInfo` | Android `myTNB-Android.dll` |
| `POST` | `/GetAccountType` | `GetAccounts.GetAccountTypes` | Android `myTNB-Android.dll` |
| `POST` | `/v7/mytnbws.asmx/GetAppLaunchMasterData` | `GetMasterDataApi.GetAppLaunchMasterData` | Android `myTNB-Android.dll` |
| `POST` | `/v5/my_billingssp.asmx/UpdateAppUserDevices` | `IUpdateAppUserDeviceApi.UpdateAppUserDevice` | Android `myTNB-Android.dll` |

## Endpoint Catalog: Sitecore And Google APIs

| Verb | Path | Client method | Source |
|---|---|---|---|
| `GET` | `/maps/api/place/nearbysearch/json` | `GetGoogleLocationApi.GetLocationsFromGoogle` | Android `myTNB-Android.dll` |
| `GET` | `/maps/api/place/details/json` | `GetGoogleLocationDetailsApi.GetLocationDetailsFromGoogle` | Android `myTNB-Android.dll` |
| `GET` | `/maps/api/geocode/json` | `IFeedbackPreloginFaultyStreetLampsApi.ReverseGeocode` | Android `myTNB-Android.dll` |
| `GET` | `/maps/api/geocode/json` | `IFeedbackLoginFaultyStreetLampsApi.ReverseGeocode` | Android `myTNB-Android.dll` |

## Functional Grouping

| Domain | Representative routes |
|---|---|
| Authentication/identity | `/v7/mytnbws.asmx/IsUserAuthV2`, `/v7/mytnbws.asmx/IsUserAuthV4`, `/Identity/GenerateAccessToken`, `/general/user-svc/api/v1/token/GetAccessToken`, `/v7/mytnbws.asmx/CreateNewUserWithToken`, `/v7/mytnbws.asmx/ResetPasswordWithToken` |
| Account linking/access | `/v7/mytnbws.asmx/GetAccountsV4`, `/v3/account/Getaccount`, `/v7/mytnbws.asmx/AddTNBAccountToUserReg`, `/v7/mytnbws.asmx/AddAccountsV3`, `/v7/mytnbws.asmx/AddAccountsV4`, `/v7/mytnbws.asmx/ValidateManualAccountLinking`, `/v7/mytnbws.asmx/GetAccountAccessRight` |
| Billing/payment | `/v7/mytnbws.asmx/GetAccountsCharges`, `/v7/mytnbws.asmx/GetAccountDueAmount`, `/v7/mytnbws.asmx/GetBillHistory`, `/v7/mytnbws.asmx/GetAccountBillPayHistoryV4`, `/v7/mytnbws.asmx/GetPaymentTransactionId`, `/v5/my_BillingSSP.asmx/GetReceipt` |
| Digital bill rendering/account statement | `/billrendering/{ca}`, `/BillRendering/GetMultiple`, `/BillRendering/BREligibilityIndicators`, `/Account/api/v1/AccountDetails/AccountStatement`, `/Account/api/v1/AccountDetails/AccountStatementNotification` |
| Self meter reading | `/v7/mytnbws.asmx/GetAccountsSMREligibility`, `/v7/mytnbws.asmx/SubmitSMRApplication`, `/v7/mytnbws.asmx/SubmitSMRMeterReading`, `/v7/mytnbws.asmx/GetMeterReadingOCRValue`, `/v7/mytnbws.asmx/GetSMRTerminationReasons`, `/v7/mytnbws.asmx/GetSMRAccountActivityInfo` |
| Usage/energy budget | `/v7/mytnbws.asmx/GetAccountUsage`, `/v7/mytnbws.asmx/GetAccountUsageSmart`, `/v7/mytnbws.asmx/SaveEnergyBudget`, `/v7/mytnbws.asmx/ShowEnergyBudgetRatingPage` |
| Notifications/preferences | `/v7/mytnbws.asmx/GetUserNotifications`, `/v7/mytnbws.asmx/GetUserNotificationsV2`, `/v7/mytnbws.asmx/DeleteUserNotification`, `/v7/mytnbws.asmx/ReadUserNotification`, `/v7/mytnbws.asmx/GetAppNotificationChannels`, `/v7/mytnbws.asmx/SaveUserNotificationTypePreferenceV3` |
| Feedback/enquiry/service disruption | `/v7/mytnbws.asmx/SubmitFeedback`, `/v7/mytnbws.asmx/SubmitFeedbackWithContactDetails`, `/v7/mytnbws.asmx/SubmitEnquiry`, `/v7/mytnbws.asmx/GetSubmittedFeedbackList`, `/v7/mytnbws.asmx/ServiceDisruptionInfo`, `/v7/mytnbws.asmx/SDSubmitRateUs` |
| New connection/application status | `/{urlPrefix}/ApplicationStatus`, `/{urlPrefix}/ApplicationDetail`, `/{urlPrefix}/AllApplications`, `/{urlPrefix}/SaveApplication`, `/myhome/nc-svc/api/v1/NC/GetNCDraftApplications`, `/myhome/nc-svc/api/v1/NC/DeleteDraft` |
| Scheduler/rating/home services | `/{urlPrefix}/AvailableAppointment`, `/{urlPrefix}/SetAppointment`, `/{urlPrefix}/CustomerRatingMaster`, `/{urlPrefix}/SubmitRating`, `/{urlPrefix}/GetServicesV4`, `/v7/mytnbws.asmx/GetServicesV3` |
| Locations/maps | `/v7/mytnbws.asmx/GetLocations`, `/v7/mytnbws.asmx/GetLocationsByKeyword`, `/maps/api/place/nearbysearch/json`, `/maps/api/place/details/json`, `/maps/api/geocode/json` |

## Request/Response Model Evidence

The APK contains model classes next to the API interfaces. Important recovered request/response families include:

- `myTNB.Mobile.API.Models.Scheduler.*`: available appointments and set appointment.
- `myTNB.Mobile.API.Models.Rating.*`: customer rating master and submit rating.
- `myTNB.Mobile.API.Models.Payment.*`: application payment, paid details, tax invoice.
- `myTNB.Mobile.API.Models.Home.PostServices.*`: app home service list/device/user info wrapper.
- `myTNB.Mobile.API.Models.ApplicationStatus.*`: application search/status/detail, save/remove/sync, payment details, connection charge details, progress/status tracker.
- `myTNB.Mobile.AWS.Models.AccessToken.*`: access-token request/response and token model.
- `myTNB.Mobile.AWS.Models.AccountStatement.*`: account statement request, notification request, and response model.
- `myTNB.Mobile.AWS.Models.DBR.*`: bill rendering, multi-bill rendering, contract accounts, previous bill rendering.
- `myTNB_Android.Src.SSMR.*`: SMR application, contact info, meter reading submission, OCR image/value response, termination reasons.
- `myTNB_Android.Src.MultipleAccountPayment.*`: due amounts, payment initiation, registered cards, submit payment, receipt/payment result.
- `myTNB_Android.Src.AddAccount.*`: account detail, add account, add multiple accounts, validate manual account, BCRM account, account response v5/v6.
- `myTNB_Android.Src.Base.*`: common API request/response wrappers, account management, service response, bill tooltip.

Bundled raw response samples confirm these wrapper shapes:

| Sample file | Schema notes |
|---|---|
| `userloginresponsev4.txt` | Legacy ASMX wrapper `d` containing an array of `iCoreEntity3.iUser` entries with `userID`, `displayName`, `userName`, `email`, `lastLoginDate`, `isError`, `message`. PII omitted here. |
| `userloginresponsev5.txt` | ASMX `d` value is itself a JSON string containing `status`, `isError`, `message`, and nested `data`. |
| `getcustomerbillingaccountlistresponse*.txt` | Billing account list wrapper containing account number/description, current charge, registration/ownership/payment flags. PII omitted. |
| `getaccountbillingdetailsresponse*.txt` | Billing account detail wrapper with account number/name/ID fields, charges, bill dates, supply status, station/address fields. PII omitted. |
| `getusagehistoryresponse.txt` | Usage graph wrapper with `ByMonth` and `ByDay` ranges and amount/date entries. |
| `getservicesv3.txt` | Service catalog wrapper listing service IDs/names, icon IDs, descriptions, order, enabled flag, and app-version targeting. |

## Security Observations

Observed in v3.0.1 uploaded APK:

- `android:allowBackup="true"`.
- `android:usesCleartextTraffic="true"`.
- Internal HTTP hosts and staging endpoints are present in decoded strings.
- Public config includes Google/Firebase/Huawei-style API key names and public mobile app IDs; these are expected in mobile APKs and are not equivalent to private backend credentials.
- Auth flow uses bearer/access-token concepts and generated token endpoints, including `/Identity/GenerateAccessToken` and `/general/user-svc/api/v1/token/GetAccessToken`.
- Many ASMX Refit methods include `HeadersAttribute`; raw header array contents need deeper attribute-array decoding, but string evidence shows JSON content type and authorization/bearer/x-api-key usage.
- No live bearer tokens, private customer credentials, or server-side secrets were found in the recovered route strings.

Observed in v4.1.1 base APK:

- `allowBackup=false`, `usesCleartextTraffic=false`.
- Split package expects missing ABI/density payloads.
- Managed route implementation is absent from the base APK, but `myTNB.dll`, `Refit.dll`, `RestSharp.dll`, JWT, Firebase, and Sitecore assemblies are referenced.

## Confidence And Gaps

| Finding | Confidence | Notes |
|---|---:|---|
| v3.0.1 full APK contains recoverable managed API code | High | `XABA`/`XALZ` assembly store decoded into valid .NET DLLs. |
| Refit route table is accurate for the older APK | High | Paths and verbs are taken directly from Refit attributes. |
| Base URLs are accurate as app strings | High | Recovered from decoded assemblies; runtime selection may depend on environment/config. |
| Legacy ASMX calls are POST JSON calls | High | Refit attributes use `PostAttribute`; JSON content-type string present. |
| Current 4.1.1 read-only wrapper flow works for covered calls | High | Sanitized live probes returned linked accounts, usage, due/status, and bill history through the Python wrapper. |
| Exact request body fields for every endpoint | Medium | Model classes are present, but full decompiled signatures/field mapping were not exhaustively transcribed into this page. |
| Header values for every endpoint | Medium-low | Header attributes are present, but array-style attribute arguments need deeper decoding to map per-method headers. |
| Current production app still uses every older endpoint | Low-medium | v3.0.1 is older than 4.1.1; treat endpoint catalog as historical/current-candidate, not guaranteed current prod behavior. |

## Reproduction Checklist

1. Extract the APK with apktool.
2. Extract `assemblies/assemblies.blob` and `assemblies/assemblies.manifest`.
3. Parse `assemblies.blob` as `XABA`: 20-byte header, 147 24-byte descriptors.
4. For each descriptor, take `data_offset`/`data_size`, verify `XALZ`, read decompressed size at record offset `+8`, then LZ4-decompress from record offset `+12`.
5. Run metadata extraction over `myTNB.Mobile.dll` and `myTNB-Android.dll`.
6. Resolve Refit custom attributes on MethodDef rows to build method/path/verb tables.
7. Correlate method names and model namespaces to functional domains.

## Bottom Line

The older uploaded APK provided the first complete historical route catalog for
myTNB v3.0.1, including legacy ASMX, billing, account, payment, SMR,
application status, token, Sitecore, and Google Maps endpoints. The later full
4.1.1 split package filled in the current encrypted request wrapper and payload
details needed for the working read-only Python client. The practical supported
surface today is deliberately narrow: login, linked accounts, usage, due/status,
and latest bill data, with raw responses retained for diagnostics and normalized
fields suitable for a future Home Assistant integration.
