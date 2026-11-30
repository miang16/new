# Field Pro — New Mian High Cool | Haier ESC

Local working starter project, version 0.2.0. Includes a responsive technician web interface, admin dashboard, persistent SQLite database, and native Android source (Java + WebView + foreground service + Bluetooth Classic ESC/POS). Currency PKR, reporting timezone Asia/Karachi. No actual employee data is included.

## Run on Windows (fastest)
1. Install Python 3.10 or later from python.org (enable Python launcher / PATH during setup).
2. Extract the entire ZIP into one folder. Double-click `START_WINDOWS.bat`, or open a command prompt in that folder and run `py -3 server.py`.
3. Open http://127.0.0.1:8080 in Chrome or Edge. Keep the server window open. No pip dependencies.
4. Sign in with a demo account. Open a private/incognito window to use the other role simultaneously.

| Role | Username | Password |
|---|---|---|
| Admin | admin | Admin123! |
| Technician | tech1 | Tech123! |
| Technician | tech2 | Tech123! |
| Technician | tech3 | Tech123! |

Linux/macOS: `python3 server.py` or `./start.sh`. Local data persists in `fieldpro.sqlite3`. To start fresh, stop the server and move the database and WAL/SHM files together to a backup folder (do not do this with live business records).

## Try the workflow
- Technician: generate an invoice with complaint number, customer, spare parts, quantity, visit / home service / other charges, discount and payment method. Save it, then open the receipt; 58mm or 80mm browser print styles are provided. Select the correct paper in the system print dialog.
- Technician: submit expenses named Petrol (500), Shock (3000), Food (200) as separate entries.
- Admin: approve/reject expenses and record cash submitted. Reports show individual sales, total expenses, approved expenses, cash sales, cash submitted, selected-period balance and cumulative outstanding. Bank-transfer/unpaid invoices contribute to sales but not cash collected. All amounts are stored in integer paisa.
- Admin: create technician accounts, assign complaints, link detected stops to complaint numbers, export financial CSV, review alerts.
- Technician: explicitly start duty and allow location. The admin's Live tracking page refreshes every five seconds; a map (Leaflet / OpenStreetMap, requires internet) shows available coordinates, stop markers and safe zone circles. For a 24-hour route click the technician route button. If map loading fails the tracking status/coordinates remain accessible.
- Admin: create a safe zone by importing an exact Google Maps pin, clicking the live OpenStreetMap map, or entering coordinates, default 10m. The app suppresses location within or potentially overlapping the safe zone (reported uncertainty is included conservatively), not recording route points there. Admin receives safe-zone status; assigned zone centers are visible to admin. Entry/exit logs are not a separate feature yet.
- End duty on the technician device to stop sharing; the server enforces an automatic 12-hour expiry. Browser tracking can be interrupted when minimized/closed; use Android for foreground-service tracking.

## Google Maps safe zones (new in v0.2)
1. Admin > Live tracking > Create safe zone > Open Google Maps.
2. Find the intended location. Right-click the exact location in desktop Google Maps and copy the latitude/longitude, or long-press the map in the Google Maps phone app and copy the pin coordinates. Expanded Google Maps URLs containing an exact pin are also supported. Open shortened links first, then copy the actual pin coordinates. A map viewport URL alone does not specify a safe zone center and is rejected.
3. Paste into Google Maps pin link or coordinates and click Use Google Maps pin. The form fills latitude/longitude. Preview selected pin opens it in Google Maps for verification.
4. Enter a name, leave radius at 10 meters, click Create zone. The backend saves real coordinates. All on-duty apps receive the approved zone; the admin live map displays the radius. No Google API key needed for this pin import. The dashboard live map remains Leaflet/OpenStreetMap; this is not an embedded Google Maps SDK integration.

## Android APK build (not compiled in this environment)
The source is ready for a build attempt. This environment lacks the Android SDK, Gradle and external build-tool downloads; no APK has been generated or tested on a phone here.

### Option A: Android Studio on Windows
1. Install Android Studio with SDK Platform 35 and JDK 17 (or a compatible Android Studio JDK). Open the `android` folder as a project. Android Gradle Plugin 8.7.3 uses Gradle 8.9. No Gradle wrapper included; configure local Gradle 8.9 in Android Studio if requested. Let Gradle sync.
2. Build > Generate App Bundles or APKs > Generate APKs (wording may vary by IDE). The debug APK output is `android/app/build/outputs/apk/debug/app-debug.apk`. Alternatively, run `BUILD_APK_WINDOWS.bat` after installing Gradle 8.9, JDK 17 and Android SDK 35.
3. Transfer the debug APK to an Android 8+ phone, allow installation from the file source if prompted, and install it. Do not use a debug build for production.

### Option B: GitHub Actions (no SDK installation on your PC)
Create a private GitHub repository, upload the contents of this project folder (including hidden `.github/workflows/android-apk.yml`), then open Actions > Build Field Pro APK > Run workflow. Download the `Field-Pro-Android-debug` artifact from the successful run, unzip it, and install `app-debug.apk`. This workflow has not been executed here and requires GitHub Actions access. It does not deploy the backend.

### Connect real technician phones to a test server
1. On your PC, double-click `START_LAN_TEST.bat`. Keep the window open. It prints your IP configuration and starts the Python test server on all network interfaces. Use sample data only on a trusted private network; allow TCP 8080 on private networks if Windows Firewall prompts.
2. Connect phones and PC to the same Wi-Fi. On the phone, open Field Pro and enter the PC Wi-Fi IPv4 address as a URL with port 8080 (example only: `http://192.168.1.100:8080`). The address is configurable in the app; no APK rebuild is needed. Use Server settings to change it after ending duty. The emulator can use `http://10.0.2.2:8080`.
3. Log in as tech1 / Tech123! or another demo technician. On PC open http://127.0.0.1:8080 and sign in as admin / Admin123!.
4. Try Start duty and grant precise location permission; test outside, create a safe zone, switch GPS off, create an invoice, pair printer and print. Wi-Fi LAN only works while the phone can reach your PC. For road tests outside this network, deploy the backend securely over HTTPS and enter that server URL instead. Release builds require HTTPS; debug builds permit private LAN HTTP for testing only. Do not use real employee/customer data on the local development server.

Start duty in the visible app. The service requests location updates and sends status on a roughly 5-second schedule, with a persistent foreground notification. Device GPS settings and runtime permissions apply. Android may stop the service if the user force-stops it, or restrict it depending on battery/device settings. App does not bypass user control or auto-start secretly. Resume tracking explicitly when needed. GPS status/offline alerts appear in the admin dashboard; there is no Firebase push, SMS or WhatsApp delivery yet. The browser uses a ~10s heartbeat while active and cannot reliably distinguish a disabled GPS toggle from unavailable location.

Pair a Bluetooth Classic SPP ESC/POS thermal printer in Android Settings first. Open a saved invoice in the app and choose Bluetooth print, grant Bluetooth permission, select a paired printer. The bridge sends ESC/POS initialization and receipt text via RFCOMM. ASCII text is used (non-ASCII may be replaced); printer compatibility and formatting must be verified on actual 58/80mm devices. BLE-only and vendor-proprietary printers are not supported by this starter.

## Tracking rules and limits
- 30-minute stop: each high-quality (<=10m accuracy) server reading must stay within 10m of the first point, with no heartbeat gap over 90s. A single visit is recorded when the threshold is reached. Movement, low-quality location, safe zone or offline resets the candidate; the visit closes. A stop is not proof of a customer job and must be reviewed/linkable.
- Approximate readings (10–50m accuracy) can show a current location but cannot make stop markers; poorer readings are suppressed. Device and server both filter safe zones. The server also protects against stale zone configurations. Maps use 5-second polling, not WebSockets.
- GPS disable detection is best-effort while connected; a missing heartbeat is detected after ~90s plus the maintenance interval. An immediate alert is not possible while the phone has no internet. No push notifications to an admin's phone yet.
- The 10m requirement is intentionally strict and can miss stops indoors. Android recommends larger geofences: https://developer.android.com/develop/sensors-and-location/location/geofencing . Field Pro uses continuous readings instead of standard Android geofencing. Test on actual phones before field use.
- Duty tracking is opt-in and visible. Only designated admins should access GPS history. Location points/visits are deleted after 30 days and alerts after 90 days. Communicate tracking policy to staff. Safe zones are global in this version, not per technician.

## Deployment and remaining scope
The included server is a local-development Python HTTP server, not hardened for public internet. Before real deployment use HTTPS and a production-grade application server/reverse proxy, rate limiting, restricted network access, backups, audit logs, session hardening, real account lifecycle, employee policy and device tests. To create a clean non-demo database set `FIELDPRO_DEMO=0`, set a strong `FIELDPRO_ADMIN_PASSWORD`, and point `FIELDPRO_DB` to a new database before first run. Admin can create technician accounts. Demo credentials are not suitable for live use. The login UI displays demo hints; remove them for production.

Implemented: separate roles, invoice generation/history, expense submission and review, cash ledger and sales, job assignment, tracking/stop/safe zone logic, dashboard alerts, route history, CSV reports and revenue KPI progress. Native app source integrates the same screens with the tracking and printing bridge.

Not implemented yet: compiled or signed release APK or Play Store publishing, private hosted server, Firebase push, offline invoice/expense sync, receipt photo uploads, invoice voiding/editing, price catalog controls, full inventory and payroll/KPI scoring, customer signature/OTP, CRM/Dataverse integration, safe-zone entry/exit ledger, automatic clock-based shifts beyond the 12h cap. These are follow-on items, not claimed as delivered. No automatic Haier CRM access is attempted.

## Tests
`python -m unittest discover -s tests -v` (four tests: finance/idempotency, account isolation, tracking and safe-zone logic, uncertain GPS and heartbeat gaps). HTTP API integration tested against a running local server (sign-in, invoice, expense review, totals and GPS alert). `node --check web/app.js` passed. Automated browser navigation was blocked by the environment; full UI, map tiles, Android build, physical GPS and printer testing remain outstanding.

Version 0.2 tests: `node tests/test_google_pin.js` (eight pin-import checks), `node --check web/app.js`, and four Python backend tests passed. New Android configuration changes have not been compiled.
