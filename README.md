# PaySplit

PaySplit is a salary-splitting web app for Nigerian salary earners. A confirmed salary deposit is received into a dedicated collection account and distributed across purpose-based Wallets and external Beneficiaries using fixed-amount and percentage rules.

The repository contains the member workspace, administrator workspace, HTTP API, SQLite database, provider adapters, migrations, and automated tests. The frontend is plain HTML, CSS, and JavaScript with inline SVG icons, so there is no build step and no image or asset pipeline.

> This project is configured for sandbox/demo use. HePaid, Paystack, Didit, Supabase, and ZeptoMail settings are test credentials unless you deliberately replace them with production credentials and complete the provider's production review.

> [Note]
> **A free Render deployment is demo-only. Its filesystem is ephemeral, so the SQLite database and all accounts, rules, transactions, and KYC records may reset after a restart, redeploy, or idle spin-down.** For durable data, use a paid Render instance with a persistent disk, a container host with a persistent volume, or a VM with durable storage.

## Contents

- [Demo video](#demo-video)
- [Implemented features](#implemented-features)
- [Architecture](#architecture)
- [Tool choices](TOOL_CHOICES.md)
- [Project structure](#project-structure)
- [Run locally](#run-locally)
- [Environment variables](#environment-variables)
- [Create an administrator](#create-an-administrator)
- [Core workflows](#core-workflows)
- [Email and account confirmation](#email-and-account-confirmation)
- [KYC and biometric liveness](#kyc-and-biometric-liveness)
- [HePaid payments and payouts](#hepaid-payments-and-payouts)
- [Optional Supabase Auth](#optional-supabase-auth)
- [Optional Paystack fallback](#optional-paystack-fallback)
- [Testing](#testing)
- [Deploy to Render](#deploy-to-render)
- [Troubleshooting](#troubleshooting)
- [Security and limitations](#security-and-limitations)
- [API documentation](#api-documentation)

## Demo video

A 3–5 minute walkthrough of the member dashboard, destinations, split rules, a completed salary split, and transaction receipts is documented in [docs/demo-video.md](docs/demo-video.md). The final recording is published as a GitHub Release asset, with an unlisted YouTube link when available.

## Implemented features

### Member workspace

- Registration, email confirmation, resend confirmation, sign-in, sign-out, and account closure.
- Duplicate-email protection using a case-insensitive unique account address.
- Password show/hide control on sign-in screens.
- Seven-day hashed browser sessions with server-side expiry and revocation.
- Light and dark theme selection, saved in `localStorage` and shared across pages.
- Responsive mobile navigation and layouts.
- Country and phone profile setup with Nigerian salary-market defaults.
- Dashboard showing salary-account information, balances, active rules, destinations, recent activity, and setup progress.
- Didit hosted identity verification with Nigerian BVN/NIN lookup and camera liveness.
- Mobile-friendly KYC handoff: the provider opens in the active browser tab and the verified session URL survives refreshes.
- Salary Wallets with names, categories, optional targets, descriptions, balances, and returns to the salary account.
- External Beneficiaries with bank resolution, account-name confirmation, masked account numbers, and payout linking.
- Fixed-amount and percentage split rules with priorities, draft/review/activate/pause/archive states, and one active rule per destination.
- Automatic monthly salary split, manual **Run Now**, split review, and split history.
- Checkout and salary reconciliation through HePaid, with Paystack retained as a fallback.
- Transactions with filters, receipts, CSV/PDF split reports, and salary-account statements.
- Notifications for splits, transfers, refunds, verification results, and sign-ins, with optional email delivery.
- Account-data export and audit events.

### Administrator workspace

- Administrator-only sign-in at `/pages/admin-login.html`.
- No public administrator sign-up. Administrators are created with a CLI command.
- Password reset through email when a sender is configured, or by rerunning the CLI on the host.
- Verified/unverified member counts and separate provider/demo salary totals.
- Member search, profile review, KYC status, salary account, active rules, and transaction history.
- Test salary pay-in for verified members.
- Salary history with administrator, amount, reference, split status, and execution breakdown.
- Role checks enforced by the backend, not only hidden in the UI.

### Providers

- Local PaySplit Auth for account creation and confirmation links.
- Optional Supabase Auth.
- ZeptoMail through the HTTPS API or SMTP, with Resend as an optional fallback.
- Didit Test Mode for hosted identity lookup and active liveness.
- Dojah webhook adapter retained as an alternative KYC provider.
- HePaid Test Mode for checkout, virtual salary accounts, transfers, and optional signed webhooks.
- Paystack retained for the legacy demo, dedicated-account fallback, and payout reconciliation.

## Architecture

The Python standard library serves both the static frontend and the JSON API from one process. SQLite provides transactions, unique constraints, lease-based job processing, and the ledger. Provider calls are isolated in `backend/app/integrations/`.

Key design choices:

- No npm, bundler, framework, or frontend build step.
- Server-side authorization for every member and administrator route.
- Integer-kobo ledger records for money movements.
- SQLite migrations applied automatically at startup.
- A background worker inside the web process checks pending salary accounts, splits, payouts, and notification emails every 30 seconds.
- A manual `--pending` command runs the same queued work once.
- Provider secrets are read from environment variables and are never sent to the browser.

## Project structure

```text
backend/
  app/
    main.py                 HTTP server, routing, static files, health check
    routes.py               API route table
    auth.py                 registration, login, confirmation, sessions
    admin.py                administrator API
    config.py               environment settings and provider selection
    database.py             SQLite connection and migration runner
    integrations/           HePaid, Paystack, Didit, Dojah, Supabase, email
    models/                 users, wallets, rules, beneficiaries, ledger, audit
    services/               salary, split, payout, KYC, notifications, documents
    tasks/                  admin creation and scheduled job runner
  migrations/               ordered SQLite migrations
  tests/                    backend integration and business-rule tests
frontend/
  index.html                entry cover
  pages/                    landing, auth, dashboard, KYC, settings, admin
  js/                       page logic, API client, theme, UI helpers
  styles.css               shared application styles
  app.css                  dashboard, KYC, auth, and responsive styling
  landing.css              landing-page styling
docs/
  prd-v1.2-coverage.md      requirement-to-implementation matrix
openapi.yaml                API contract
TOOL_CHOICES.md             tool, provider, platform, and framework rationale
README.md                   setup, operation, testing, and deployment guide
```

## Run locally

Requirements:

- Python 3.10 or newer
- SQLite 3.35 or newer
- No third-party Python packages

Start in demo mode:

```sh
python3 backend/app/main.py
```

Open <http://localhost:3000>. The database is created at `backend/paysplit.sqlite3`, and migrations run automatically.

To load provider settings from `backend/.env`:

```sh
set -a
. backend/.env
set +a
python3 backend/app/main.py
```

The application does not automatically read `.env`; it reads the process environment. On a host such as Render, add the values through the service's environment-variable settings instead.

Useful local settings:

```sh
PORT=3001 python3 backend/app/main.py
PAYSplit_DB=/tmp/paysplit-test.sqlite3 python3 backend/app/main.py
```

If port `3000` is already in use, stop the old process or choose another port with `PORT`.

## Environment variables

Copy `backend/.env.example` to the ignored `backend/.env` for local use. Never commit `backend/.env` or paste real secrets into the README, source code, screenshots, or chat.

### Core

| Variable | Required | Purpose |
| --- | --- | --- |
| `PORT` | Host-dependent | HTTP port. Render supplies this automatically. |
| `PAYSplit_DB` | Recommended on hosts | SQLite file path. Use persistent storage in production or on paid Render instances. |
| `PAYSplit_PUBLIC_URL` | Yes for account emails | Public app origin used in confirmation and reset links, for example `https://your-app.onrender.com`. |
| `AUTH_PROVIDER` | Yes | `local` for PaySplit Auth, or `supabase` for Supabase Auth. Defaults to `local`. |
| `PAYSplit_LEGACY_DEMO` | Optional | Set to `1` only for compatibility tests that use the older demo/self-funding API. |

### Email and ZeptoMail

| Variable | Required | Purpose |
| --- | --- | --- |
| `SMTP_HOST` | Yes for SMTP | Defaults to `smtp.zeptomail.com`. |
| `SMTP_PORT` | Yes for SMTP | `465` for SSL or `587` for TLS. |
| `SMTP_SECURITY` | Yes for SMTP | `ssl` or `starttls`. |
| `SMTP_USERNAME` | Yes for ZeptoMail | `emailapikey`. |
| `SMTP_PASSWORD` | Yes | ZeptoMail Send Mail Token. Also reused by the HTTPS API unless `ZEPTOMAIL_API_TOKEN` is set. |
| `EMAIL_FROM` | Yes | Verified sender, for example `PaySplit <no-reply@talentnation.ai>`. The address must use the verified domain. |
| `EMAIL_TRANSPORT` | Optional | `auto`, `smtp`, or `zeptomail`. Render defaults to HTTPS automatically. |
| `SMTP_TIMEOUT` | Optional | SMTP connection timeout in seconds. Defaults to `5`. |
| `ZEPTOMAIL_API_TOKEN` | Optional | Separate HTTPS API token when it differs from `SMTP_PASSWORD`. |
| `ZEPTOMAIL_API_URL` | Optional | Defaults to `https://api.zeptomail.com/v1.1/email`. |
| `RESEND_API_KEY` | Optional | Fallback email provider when no SMTP/ZeptoMail sender is configured. |

PaySplit uses the HTTPS API first when it detects Render or Vercel, because those hosts commonly block outbound SMTP ports. Other hosts try SMTP first and fall back to HTTPS after a connection failure. Set `EMAIL_TRANSPORT=zeptomail` to force HTTPS or `EMAIL_TRANSPORT=smtp` to force SMTP.

### Didit KYC

| Variable | Required | Purpose |
| --- | --- | --- |
| `DIDIT_SANDBOX_API_KEY` | Yes for hosted KYC | Didit sandbox API key with session access. |
| `DIDIT_SANDBOX_WORKFLOW_ID` | Yes for hosted KYC | Published workflow containing Nigerian ID lookup and active liveness. |
| `DIDIT_SANDBOX_SCENARIO` | Optional | `approve` by default. Can be set to a Didit test failure scenario. |
| `DIDIT_BVN_WORKFLOW_ID` | Optional | Separate Nigeria BVN workflow. |
| `DIDIT_NIN_WORKFLOW_ID` | Optional | Separate Nigeria NIN workflow. |
| `PAYSplit_KYC_REGIONS` | Optional | JSON map for additional approved regional workflows. |

### HePaid

| Variable | Required | Purpose |
| --- | --- | --- |
| `HEPAID_SECRET_KEY` | Yes | HePaid test secret key. |
| `HEPAID_BASE_URL` | Yes | HePaid test API base URL. |
| `HEPAID_CALLBACK_URL` | Yes for checkout | Deployed return URL, for example `https://your-app.onrender.com/pages/dashboard.html`. |
| `HEPAID_TEST_IDENTITY_TYPE` | Yes for test virtual accounts | Usually `Bvn`. Never use a real identity number. |
| `HEPAID_TEST_IDENTITY_NUMBER` | Yes for test virtual accounts | Test-only BVN/NIN used for sandbox provisioning. |
| `PAYMENT_PROVIDER` | Yes | Set to `hepaid` for checkout. |
| `SALARY_PROVIDER` | Yes | Set to `hepaid` for virtual salary accounts. |
| `PAYOUT_PROVIDER` | Yes | Set to `hepaid` for beneficiary transfers. |
| `HEPAID_WEBHOOK_SECRET` | Optional | Required only for signed webhook reconciliation from the HePaid console. |

### Supabase Auth

| Variable | Required | Purpose |
| --- | --- | --- |
| `SUPABASE_URL` | Only for Supabase Auth | Project URL. |
| `SUPABASE_ANON_KEY` | Only for Supabase Auth | Publishable/anon key from the same project. |
| `AUTH_PROVIDER=supabase` | Only for Supabase Auth | Explicitly enables Supabase Auth. Adding the URL and key alone does not switch providers. |

### Paystack fallback

| Variable | Required | Purpose |
| --- | --- | --- |
| `PAYSTACK_TEST_SECRET_KEY` | Optional | Test secret key for Paystack fallback flows. |
| `PAYSTACK_DVA_BANK` | Optional | Bank slug supported by the Paystack test business. |
| `PAYSTACK_CALLBACK_URL` | Optional | Checkout return URL. |

### Optional KYC adapters

| Variable | Purpose |
| --- | --- |
| `DOJAH_APP_ID`, `DOJAH_PUBLIC_KEY`, `DOJAH_WIDGET_ID`, `DOJAH_WEBHOOK_SECRET` | Legacy Dojah widget and webhook integration. |
| `NINJA_API_KEY` | Marks Ninja as configured; Ninja is not a complete KYC path without its workflow integration. |

## Create an administrator

Administrators cannot sign up through the public site. Create or reset one with the CLI using the same database and email environment as the running server:

```sh
python3 -m backend.app.tasks.admin --email admin@example.test --name "PaySplit Admin"
```

The command prompts twice for the password. Rerun it to reset an existing administrator's password. It also revokes that administrator's existing sessions.

For a deployed service, run the command through a Render Shell or another process that can access the same persistent `PAYSplit_DB`. Creating an administrator against your local database will not affect a separately deployed database.

Administrator links:

- Sign in: `/pages/admin-login.html`
- Workspace: `/pages/admin.html`
- Forgot password: select **Forgot password?** on the sign-in page. Emailed reset links use `/pages/admin-login.html#reset=TOKEN`.

## Core workflows

### Registration and sign-in

1. Open the cover at `/` and continue to the landing page.
2. Select **Get Started** and create an account with first name, last name, email, and password.
3. Open the newest confirmation link from the email. In local demo mode, use **Confirm demo email** when no sender is configured.
4. Sign in with the confirmed email and password.
5. Complete country, phone, and expected-payday details in **Settings** or during onboarding.

An existing email cannot be used to create a second account. Registration with a pending, unverified address requires the same password and follows the resend flow. Confirmation resends are limited to once every 60 seconds per account.

### Salary account

1. Complete profile and KYC requirements.
2. Open the dashboard and allow the salary account to provision, or use the manual setup/check action.
3. With HePaid configured, the account is requested through the HePaid virtual-account endpoint using the test identity settings.
4. Confirmed deposits can trigger the eligible monthly split. Additional deposits remain available in the salary account.
5. The dashboard's **Check for salary** action reconciles HePaid virtual-account transactions without requiring a webhook secret.

### Wallets and rules

1. Create a Wallet with a name, category, optional target, and optional description.
2. Create a Beneficiary and confirm the resolved account name.
3. Open the destination's rule page, choose fixed amount or percentage, and set a priority.
4. Review and activate the rule.
5. The first confirmed monthly salary payment can execute the active rules automatically. **Run Now** handles a queued confirmed payment manually.

Priority `1` runs first. Equal priorities run in creation order. Percentage rules are rounded to the nearest kobo, with leftover kobo assigned to the largest fractional shares. An unaffordable rule is skipped and recorded without blocking lower-priority rules.

### Beneficiaries and payouts

1. Choose a supported bank, enter the account number, and review the resolved account name.
2. Save the Beneficiary and link it to the payout provider when prompted.
3. Use the Beneficiary in a rule.
4. Pending transfers are retried by the background worker or by **Transactions → Refresh payouts**.
5. A verified failure or reversal returns the reserved funds once. An uncertain attempt keeps its reference and funds reserved until the provider gives a definitive result.

### Transactions, receipts, and notifications

- Search transactions by reference or description.
- Filter by type, status, destination, and inclusive Nigerian dates.
- Download individual successful receipts.
- Export split reports and salary-account statements as CSV or PDF.
- Open **Notifications** for split results, transfer delays, refunds, verification results, and sign-ins.
- Configure automatic notification emails under **Settings → Notifications**.

### Appearance and mobile behavior

- Use the sun/moon button in the navigation, sidebar, or auth header to switch themes.
- The preference is stored under `paysplit_theme` and restored on every page.
- Layouts adapt to phone widths, including the landing page, auth screens, dashboard, rules, KYC, and settings.
- On phones, Didit opens in the same tab so the camera permission belongs to the active, visible page.

## Email and account confirmation

Local PaySplit Auth is the default. The confirmation email contains a clickable link to:

```text
https://YOUR-ORIGIN/pages/login.html#verify-email=TOKEN
```

Set `PAYSplit_PUBLIC_URL` to the deployed HTTPS origin before testing registration. If it remains `http://localhost:3000`, remote users receive unusable localhost links.

### ZeptoMail setup

1. Verify the `talentnation.ai` sender domain in ZeptoMail.
2. Set `EMAIL_FROM` to an address on that domain, such as `PaySplit <no-reply@talentnation.ai>`. The display name can be `PaySplit`; the address must be authorized by ZeptoMail.
3. Set `SMTP_HOST=smtp.zeptomail.com`, `SMTP_PORT=465`, `SMTP_SECURITY=ssl`, `SMTP_USERNAME=emailapikey`, and `SMTP_PASSWORD` to the Send Mail Token.
4. On Render, leave `EMAIL_TRANSPORT=auto` or set `EMAIL_TRANSPORT=zeptomail` to use HTTPS first.
5. Restart or redeploy after changing email settings.
6. Confirm `/api/health` returns `"emailConfigured": true`.

Common delivery checks:

- Check spam/junk and the newest message, not an older link.
- Wait 60 seconds before requesting another resend.
- Confirm `PAYSplit_PUBLIC_URL` is HTTPS and matches the deployed origin.
- Confirm the ZeptoMail token has Send Mail permission.
- Check Render logs for `zeptomail_auth_failed`, `zeptomail_rejected`, or SMTP failures.
- A provider request ID means PaySplit handed the message to ZeptoMail; any remaining delay is in the provider's delivery pipeline.

## KYC and biometric liveness

PaySplit uses Didit's hosted camera check for biometric liveness. This is not fingerprint or Face ID login for the PaySplit account.

### Didit workflow setup

1. Open the Didit Business Console and switch to **Test mode**.
2. Create a workflow under **Workflows → New workflow → Verifying users**.
3. Add **ID Verification**, enable Nigeria and **ID lookup**, and require **Liveness → Active Liveness**.
4. Publish the workflow and copy its Workflow ID.
5. Copy a sandbox API key with session access.
6. Set `DIDIT_SANDBOX_API_KEY` and `DIDIT_SANDBOX_WORKFLOW_ID` in the environment.
7. Restart and check `/api/health` for `"kycProvider": "didit"` and `"kycConfigured": true`.

### Member flow

1. Save a supported country and phone number.
2. Open **Complete KYC** from the dashboard or verification prompt.
3. Choose BVN or NIN, accept consent, and select **Start verification**.
4. On desktop, select **Open secure verification**. On mobile, PaySplit opens Didit in the same tab.
5. Allow camera access and complete the identity and liveness steps.
6. Return to PaySplit and select **Refresh status**.
7. Both Identity and Camera liveness must show **Passed** before financial actions unlock.

Use fictional test identity data with the required 11 digits. Never submit a real BVN, NIN, or identity document to a sandbox test.

PaySplit accepts an approval only when the provider confirms the signed-in user's session, the configured workflow, the Nigerian registry lookup, and liveness. A pending review, declined liveness, expired session, or incomplete workflow keeps salary activation and money movement locked. Draft destinations and rules can still be saved.

## HePaid payments and payouts

Set:

```dotenv
PAYMENT_PROVIDER=hepaid
SALARY_PROVIDER=hepaid
PAYOUT_PROVIDER=hepaid
HEPAID_SECRET_KEY=your-hepaid-test-secret
HEPAID_BASE_URL=https://hepaid-be-dev-14573850302.europe-west1.run.app/v1
HEPAID_CALLBACK_URL=https://your-app.onrender.com/pages/dashboard.html
HEPAID_TEST_IDENTITY_TYPE=Bvn
HEPAID_TEST_IDENTITY_NUMBER=22222222222
```

Important behavior:

- Hosted checkout amounts must be at least **₦20**.
- Checkout results are verified through HePaid's verify endpoint.
- Salary deposits can be reconciled through the virtual-account transactions endpoint.
- Signed webhooks are optional for the test flow. Without console access and `HEPAID_WEBHOOK_SECRET`, use checkout verification and **Check for salary**.
- HePaid currently does not allow unrestricted business self-registration. A new business needs an invitation from HePaid or organizer access. If you only have the supplied test API key, use the API-driven checkout and reconciliation flows rather than the console.
- HePaid's deployed environment is a test environment. Do not treat its balances or transfers as production money.

## Optional Supabase Auth

Local PaySplit Auth is recommended and is the default. Supabase Auth is opt-in:

1. Set `AUTH_PROVIDER=supabase`, `SUPABASE_URL`, and `SUPABASE_ANON_KEY` from the same project.
2. In Supabase, open **Authentication → URL Configuration**.
3. Set **Site URL** to `https://YOUR-ORIGIN`.
4. Add `https://YOUR-ORIGIN/pages/login.html?confirmed=1` to **Redirect URLs**.
5. Enable email confirmation.
6. Configure custom SMTP if you need delivery to arbitrary inboxes. Supabase's built-in sender is restricted and rate-limited.
7. Open **Authentication → Email Templates → Confirm signup** and make sure the body contains a clickable link:

```html
<a href="{{ .ConfirmationURL }}">Set up my PaySplit profile</a>
```

8. Save, redeploy PaySplit, and test with a separate email address from any existing local-mode account.

If confirmation mail is missing in Supabase mode, inspect **Authentication → Users** and **Auth Logs**. PaySplit does not control Supabase's built-in email quota.

## Optional Paystack fallback

Paystack is not required when HePaid is the configured provider. To use it:

1. Set `PAYSTACK_TEST_SECRET_KEY` and `PAYSTACK_DVA_BANK`.
2. Set the Paystack webhook to `https://YOUR-ORIGIN/api/payments/webhook`.
3. Set `PAYSTACK_CALLBACK_URL` to the deployed return URL.
4. Restart or redeploy.

The API reports safe error messages for Paystack authentication, permissions, provisioning, and rate-limit failures. Check the corresponding Paystack test business when a bank slug or dedicated account is rejected.

## Testing

Run the complete backend suite:

```sh
python3 -B -m unittest discover -s backend/tests -v
```

The suite uses temporary databases and mocked provider responses. It covers:

- Registration, duplicate emails, confirmation links, resends, sessions, and account deletion.
- Supabase and email-delivery error handling, including Render HTTPS-first delivery.
- Didit session ownership, pending review, liveness, stale decisions, and split gating.
- Salary-account provisioning, checkout verification, salary reconciliation, and payout refunding.
- Split priority, percentage rounding, concurrent execution, ledger integrity, and Wallet returns.
- Beneficiaries, rules, notifications, exports, administrator access, and audit behavior.

Run queued work once with the same environment as the app:

```sh
python3 -m backend.app.tasks.scheduled_splits --pending
```

### Manual smoke test checklist

1. **Health:** open `/api/health` and confirm `ok`, provider mode, auth provider, email configuration, and KYC configuration.
2. **Registration:** create a new account; check the confirmation link; try the same email again and confirm it is rejected.
3. **Resend:** request a resend once, wait 60 seconds, and request again; confirm only the newest link works.
4. **Login:** verify the email/password form appears before dashboard access and the eye button reveals/hides the password.
5. **Theme:** switch between light and dark mode on multiple pages and reload to confirm the choice persists.
6. **Profile:** save country, phone, and expected salary day; confirm invalid phone numbers are rejected.
7. **KYC:** complete Didit identity and active liveness on mobile Chrome/Safari; confirm unverified accounts cannot move money.
8. **Destination:** create a Wallet and a Beneficiary; confirm masked account numbers and resolved account names.
9. **Rules:** create fixed and percentage rules, change priority, review, activate, pause, and archive.
10. **Salary:** provision the test salary account, confirm a test salary, review the split, and check the receipt.
11. **Payout:** run a linked Beneficiary transfer and confirm pending, completed, failed, and refunded states reconcile.
12. **Exports:** download a receipt, split report, and salary statement in CSV and PDF.
13. **Admin:** create an administrator with the CLI, sign in at `/pages/admin-login.html`, inspect a member, and submit a test pay-in.
14. **Unauthorized access:** try member API routes with an admin token and admin routes with a member token; both should be rejected.

## Deploy to Render

Render is the reference deployment target because it can run the Python server and attach a persistent disk. **The free Render plan is suitable for a demo only.** Free services cannot attach a persistent disk: their filesystem is temporary, so the database and all account, split-rule, transaction, and KYC data may reset after a restart, redeploy, or idle spin-down. Do not use a free Render deployment as the system of record for real users or money.

### 1. Push the repository

Commit and push the current code to GitHub. Do not commit `backend/.env` or any real secret.

### 2. Create the web service

1. Open the Render Dashboard.
2. Select **New → Web Service**.
3. Connect the GitHub repository and branch.
4. Choose the Python runtime.
5. Set **Build Command** to an empty value or `echo "No build step required"`.
6. Set **Start Command** to:

```sh
python3 backend/app/main.py
```

7. Set **Health Check Path** to `/api/health`.

### 3. Add environment variables

Add the required secrets and origins under **Environment**. At minimum for the current sandbox configuration:

```dotenv
AUTH_PROVIDER=local
PAYSplit_PUBLIC_URL=https://YOUR-RENDER-URL
HEPAID_SECRET_KEY=your-hepaid-test-key
HEPAID_BASE_URL=https://hepaid-be-dev-14573850302.europe-west1.run.app/v1
HEPAID_CALLBACK_URL=https://YOUR-RENDER-URL/pages/dashboard.html
HEPAID_TEST_IDENTITY_TYPE=Bvn
HEPAID_TEST_IDENTITY_NUMBER=22222222222
PAYMENT_PROVIDER=hepaid
SALARY_PROVIDER=hepaid
PAYOUT_PROVIDER=hepaid
DIDIT_SANDBOX_API_KEY=your-didit-sandbox-key
DIDIT_SANDBOX_WORKFLOW_ID=your-didit-workflow-id
DIDIT_SANDBOX_SCENARIO=approve
SMTP_HOST=smtp.zeptomail.com
SMTP_PORT=465
SMTP_SECURITY=ssl
SMTP_USERNAME=emailapikey
SMTP_PASSWORD=your-zeptomail-send-mail-token
EMAIL_FROM=PaySplit <no-reply@talentnation.ai>
EMAIL_TRANSPORT=auto
```

Replace every placeholder. Do not set `PORT` unless Render asks you to; Render supplies it.

### 4. Deploy and check health

Deploy, wait for the build and start logs to succeed, then open:

```text
https://YOUR-RENDER-URL/api/health
```

A configured sandbox deployment should resemble:

```json
{
  "ok": true,
  "providerMode": "hepaid-test",
  "authProvider": "local",
  "emailConfigured": true,
  "kycProvider": "didit",
  "kycConfigured": true
}
```

If `providerMode` says `demo`, the provider environment variables were not loaded. If `emailConfigured` is false, `SMTP_PASSWORD`, `EMAIL_FROM`, or another email setting is missing. If `kycConfigured` is false, the Didit key or workflow ID is missing.

### 5. Choose persistent storage

#### Paid Render instance with a disk

1. Open the service.
2. Open **Settings → Disks**.
3. Select **Add Disk**.
4. Name it `paysplit-data`.
5. Set the mount path to `/var/data`.
6. Add `PAYSplit_DB=/var/data/paysplit.sqlite3` under **Environment**.
7. Redeploy once.

The disk option is not shown on free instances. Do not use a path inside the temporary source checkout if you need data to survive redeploys.

#### Free Render instance (demo only)

**The app will run on the free plan, but persistence is not guaranteed. Data may reset without warning.** The database, registered users, sessions, split rules, balances, transaction history, KYC records, and administrator account can all disappear after a restart, redeploy, or idle spin-down. Treat every free deployment as disposable and use it only for demos, screenshots, or repeatable test accounts.

For a stable submission or any deployment where data must survive, choose one of these instead:

- A paid Render instance with a disk mounted at `/var/data` and `PAYSplit_DB=/var/data/paysplit.sqlite3`.
- A container host with a persistent volume, such as Railway with a volume mounted at `/data` and `PAYSplit_DB=/data/paysplit.sqlite3`.
- A small VM with durable block storage, such as an Oracle Cloud Always Free VM, with the SQLite file stored outside the application checkout.

Verify persistence before creating important test data by recording a new account or transaction, restarting or redeploying the service, and confirming that the record still exists.

Vercel is not a drop-in replacement for this SQLite-backed service because serverless invocations do not provide durable local filesystem storage. A Render service with a disk, a VM, or another persistent container host is a better fit for the current architecture.

### 6. Configure the public URLs

After Render gives you the final HTTPS address:

1. Set `PAYSplit_PUBLIC_URL=https://YOUR-RENDER-URL` in Render.
2. Set `HEPAID_CALLBACK_URL=https://YOUR-RENDER-URL/pages/dashboard.html`.
3. If using Supabase Auth, set its Site URL to the same origin and allow `https://YOUR-RENDER-URL/pages/login.html?confirmed=1` as a redirect URL.
4. Save and redeploy so confirmation emails no longer point to localhost.

### 7. Deploy future changes

Push commits to the connected branch. If auto-deploy is enabled, Render rebuilds and restarts the service automatically. Migrations in `backend/migrations/` run during startup. Recheck `/api/health` after each provider or environment change.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `Address already in use` | Stop the existing server or start with another port, for example `PORT=3001 python3 backend/app/main.py`. |
| Confirmation email is delayed or missing | Confirm `/api/health` has `emailConfigured: true`; verify `SMTP_PASSWORD` and `EMAIL_FROM`; leave `EMAIL_TRANSPORT=auto` on Render; wait 60 seconds between resends; check spam and ZeptoMail/Render logs. |
| Email links open localhost | Set `PAYSplit_PUBLIC_URL` to the deployed HTTPS origin and redeploy. |
| `smtp_connect_failed` on Render | Render blocks SMTP; use `EMAIL_TRANSPORT=auto` or `zeptomail` and verify the ZeptoMail token. |
| `email provider could not send this message` | Check the sender domain, API/SMTP token, recipient address, and provider logs. The backend returns a safe error code for the failing stage. |
| Supabase says auth needs an HTTPS project URL | Use the deployed origin for Supabase Site URL and redirect URLs; verify the URL/key belong to the same project. |
| Supabase confirmation email is missing | Configure Supabase custom SMTP, check **Auth → Users** and **Auth Logs**, and make the Confirm-signup template an actual anchor. |
| KYC says “Action required” | Add both `DIDIT_SANDBOX_API_KEY` and `DIDIT_SANDBOX_WORKFLOW_ID`; confirm the workflow is published and includes Nigerian ID lookup plus active liveness. |
| Mobile camera/liveness does not start | Open the deployed HTTPS site in Chrome or Safari, not an in-app browser; allow camera access; use the same-tab **Open secure verification** action and then **Refresh status**. |
| HePaid will not let you register | HePaid currently requires an invitation or organizer access. Use the supplied test API key for API flows if it is valid, and use verification plus **Check for salary** when no webhook secret is available. |
| Checkout is rejected below ₦20 | PaySplit and HePaid require a minimum checkout of ₦20. |
| HePaid webhook secret is unavailable | Signed webhooks are optional for the test flow. Confirm checkout through the verify endpoint and reconcile salary with **Check for salary**. |
| Render data disappears after restart | The service is on ephemeral storage. Attach a paid persistent disk at `/var/data` and set `PAYSplit_DB=/var/data/paysplit.sqlite3`. |
| Administrator cannot sign up | Administrators are intentionally CLI-created. Run `python3 -m backend.app.tasks.admin --email ...` with the deployed database settings. |
| Duplicate email is rejected | This is expected. Use the existing account, confirm the address, or sign in and request a new confirmation email. |
| User was signed out | Sessions expire after seven days or when explicitly revoked. Sign in again. |

## Security and limitations

- Passwords use scrypt hashing; browser sessions are stored as hashes and expire after seven days.
- All member and administrator authorization is enforced server-side.
- Sensitive provider credentials are read only from the backend environment.
- Raw BVN/NIN and camera media are handled by the KYC provider; PaySplit stores the session result and status.
- Account numbers are masked in list views.
- Account export and closure follow the signed-in user's scope; closure revokes sessions and retains ledger records for audit.
- Rate limiting is applied to public and sensitive write routes.
- `backend/.env` is ignored by Git and should remain permission-restricted.
- SQLite is appropriate for this single-service project and test deployment but is not a horizontally scaled production database.
- Native device biometric login (Face ID/fingerprint) is not implemented; Didit active liveness is the biometric step in KYC.
- Member password changes and self-service password recovery are not exposed in this build. Administrators can reset an administrator password with the CLI or the email reset flow.
- Additional countries require their own KYC workflow, phone rules, payment rails, and compliance decisions. Nigeria is the configured salary market.
- HePaid and other provider environments are sandbox/test environments. Complete production onboarding, webhook verification, reconciliation, monitoring, and compliance review before handling real money.

## API documentation

- OpenAPI contract: [`openapi.yaml`](openapi.yaml)
- PRD acceptance matrix: [`docs/prd-v1.2-coverage.md`](docs/prd-v1.2-coverage.md)
- Health check: `GET /api/health`

The route table lives in `backend/app/routes.py`. Public browser routes serve files from `frontend/`; protected API routes require a bearer session token.
