# PaySplit

PaySplit receives confirmed salary in a dedicated Nigerian collection account and allocates it to purpose-based Wallets and external Beneficiaries. Users configure fixed-amount and percentage rules, review each monthly split, and see how much remains in their salary account.

This repository contains the web app, API, and provider adapters for the Talent Nation Full Stack Engineer assessment. The local walkthrough uses simulated funds. Real-sandbox validation and submission deliverables are listed below.

## Run the app

From the repository root, start the server with Python 3.10 or newer and SQLite 3.35 or newer. The local app uses the standard library and needs no package installation.

```sh
python3 backend/app/main.py
```

The app stores data in `backend/paysplit.sqlite3` and applies migrations on startup. Set `PORT` or `PAYSplit_DB` to change the defaults. Start with demo funds, or load your sandbox provider settings before starting the server. [PaySplit on localhost](http://localhost:3000)

## Try the assessment example

1. Choose **Open PaySplit** on the cover, then **Get Started** on the landing page. Create a member account and choose **Confirm demo email**. Sign in and complete your Nigerian profile with a demo mobile number such as `08012345678`. In **Verification**, choose BVN or NIN and enter the demo identifier `00000000000`. Check the dashboard for your salary account. Account setup runs automatically for eligible users, and the dashboard offers a manual check.
2. Create a Wallet and save three Beneficiaries. Create the rules below from their detail pages. Choose **Review and activate**, check the rule, then confirm activation.
3. Sign in to the admin workspace using the setup below. Find the verified member, review the salary account and active rules, then confirm a **₦600,000** test pay-in.

| Destination | Rule | Allocation |
| --- | --- | ---: |
| Family support | 10% of salary | ₦60,000 |
| Mother | Fixed amount | ₦100,000 |
| Brother | Fixed amount | ₦50,000 |
| Savings Wallet | Fixed amount | ₦200,000 |

The split receipt shows **₦200,000** allocated to the Wallet, **₦210,000** in simulated Beneficiary transfers, and **₦190,000** remaining in the salary account. To try **Run Now**, record the first test payment for a fresh member before activating any rules. Activate a rule, then review and confirm the queued payment from the dashboard or **Split rules**. The worker also checks queued payments every 30 seconds.

### Set up an administrator

Run the command from the project root with the same database settings as the server. Enter the password at the prompts. Reuse the command to reset an existing administrator’s password on the host. [Admin sign-in](http://localhost:3000/pages/admin-login.html)

```sh
python3 -m backend.app.tasks.admin --email admin@example.test
```

The admin workspace shows verified and unverified member counts, separate provider and demo salary totals, and filterable salary history. Open a run to see the administrator, amount, reference, and split breakdown. The test pay-in action credits verified members’ demo salary accounts. Admin password reset emails use the configured email provider and `PAYSplit_PUBLIC_URL`.

## Verify the implementation

```sh
python3 -B -m unittest discover -s backend/tests -v
```

The suite covers email confirmation, account ownership and admin roles, KYC, the assessment example, priority and rounding, concurrent automatic and manual execution, ledger entries, provider reconciliation, payout refunds, Wallet returns, notifications, and migration of existing accounts. Tests use temporary databases and controlled provider responses.

While the app is running, it checks eligible salary account setups and queued splits every 30 seconds. It also checks payouts and transactional email when providers are configured. Pending jobs persist across restarts. Run one pass from the project root with the same environment as the app.

```sh
python3 -m backend.app.tasks.scheduled_splits --pending
```

## How money moves

- **Monthly salary.** The first confirmed payment recorded for a Nigerian calendar month can trigger its monthly split. Additional salary payments for the same month are credited and remain in the salary account. The expected salary day is a reminder and uses the last day in shorter months.
- **Rules.** Percentage amounts are calculated from the confirmed salary. PaySplit rounds their combined total to the nearest kobo and gives extra kobo to the largest fractional shares. Priority 1 runs first and priority 10 runs last, with creation order used for equal priorities. A rule that exceeds the amount remaining is skipped and the next rule is evaluated. Its record shows the requested and available amounts and the reason. The migration saves previously active rules for unverified members as drafts.
- **Ledger.** Each movement stores an integer kobo amount with a debit and credit account. Wallet returns and verified payout refunds credit the salary account. Movement amounts and accounts are immutable. Existing savings entries keep their ledger account, and the migration archives duplicate rules for linked destinations.
- **Access.** PaySplit checks account ownership and admin roles on the server. Local passwords use scrypt, hashed sessions expire after seven days, and new SQLite databases are created with owner-only permissions. Saved Beneficiaries display masked account numbers. **Settings → Download account data** exports the account’s activity and audit events. Account closure revokes sessions and retains ledger records. Contact support to close an active Paystack salary account before closing the PaySplit profile.

## Tool choices

The Python standard library serves the pages and API in one process. SQLite provides write transactions and unique indexes for balances and pay cycles. Native HTML, CSS, and JavaScript keep the browser app runnable without a build step. The API handlers share one route table and one validation module. [Frontend](frontend/) · [Backend](backend/app/) · [OpenAPI contract](openapi.yaml)

PaySplit uses its own password authentication and SMTP confirmation links by default. Supabase Auth remains available with `AUTH_PROVIDER=supabase` when its SMTP and email templates are configured; adding Supabase credentials alone does not switch the auth provider. Didit Test Mode offers Nigerian NIN or BVN lookup and camera liveness in one hosted workflow. PaySplit can retrieve both decisions from its backend, including on localhost. HePaid is the primary NGN test gateway for hosted checkout, virtual salary accounts, and bank payouts; Paystack remains available as a fallback. ZeptoMail SMTP handles account links, receipts, and alerts when configured, with Resend as the fallback. Choose durable storage for the SQLite database when hosting PaySplit.

## Configure a provider sandbox

The server reads its process environment. If `backend/.env` already exists, edit it. For a fresh checkout, copy `backend/.env.example` to `backend/.env` first. Save credentials in the ignored local file and keep the example empty of secrets. Export the settings from the project root before starting the web server or scheduler. [Environment example](backend/.env.example)

```sh
set -a
. backend/.env
set +a
python3 backend/app/main.py
```

| Adapter | What is wired |
| --- | --- |
| PaySplit local auth | Registration, SMTP confirmation links, resends, and password sign-in. |
| Supabase Auth | Optional hosted auth when `AUTH_PROVIDER=supabase`; requires matching Supabase SMTP and template settings. |
| Didit Test Mode | Hosted Nigerian ID lookup and camera liveness. The backend retrieves the user's decision from Didit when they refresh or run a split. |
| Dojah (existing integration) | A widget configured for Nigerian government data and liveness can report both results to `/api/kyc/webhook`. This requires `DOJAH_APP_ID`, `DOJAH_PUBLIC_KEY`, `DOJAH_WIDGET_ID` and the subscription's `DOJAH_WEBHOOK_SECRET`. |
| HePaid | Hosted NGN checkout, virtual salary accounts, verified bank transfers, and signed webhooks in Test mode. |
| Paystack | Fallback test collection accounts, dedicated-account pay-ins, and Beneficiary payout reconciliation. |
| ZeptoMail SMTP | Local account email confirmation, admin password resets, automatic alerts and on-demand split receipts. |
| Resend | Email fallback when ZeptoMail SMTP is not configured. |

### Set up Nigerian ID and camera verification

1. Register in the Didit Business Console using an inbox you can open. Confirm your email, create a workspace, then turn on **Test mode** in the application switcher. Sandbox sessions are free. [Open Didit](https://business.didit.me/) · [Sandbox guide](https://docs.didit.me/integration/sandbox-testing)
2. In **Workflows → New workflow → Verifying users**, add **ID Verification**. In its country settings, enable **Nigeria** and **ID lookup** (non-document verification). Add **Liveness** as a required step and select **Active Liveness**. Save and publish the workflow, then copy its **Workflow ID**. The Nigerian lookup lets the user choose a NIN or BVN. PaySplit requires a separate camera result as well. [Nigerian lookup coverage](https://docs.didit.me/core-technology/id-verification/non-doc-lookup#coverage-and-sources)
3. With **Test mode** still on, open **Developers → API keys**. Copy the sandbox key with **Sessions Write** access for this workflow (includes read). In `backend/.env`, paste the values between the quotes below and save. A Ninja key belongs only in `NINJA_API_KEY`. Entering the Didit settings selects Didit for both checks. [Didit quickstart](https://docs.didit.me/getting-started/quick-start)

   ```dotenv
   DIDIT_SANDBOX_API_KEY='your-didit-sandbox-key'
   DIDIT_SANDBOX_WORKFLOW_ID='your-didit-sandbox-workflow-id'
   DIDIT_SANDBOX_SCENARIO=approve
   ```

4. Stop the running server with **Ctrl+C**, then run the four shell commands under **Configure a provider sandbox** to reload the file and restart. Run `git check-ignore backend/.env` from the project root. It should print `backend/.env`.
5. Sign in, complete your Nigerian profile and open **Verification**. Tick consent, click **Start verification**, then **Continue to Didit in a new tab**. Use fictional test details for the Nigerian lookup (the number takes 11 digits), allow camera access and follow the prompts. Return to PaySplit and click **Refresh status**. Both **Nigerian ID** and **Camera liveness** should say **Passed**. Didit runs the camera capture and simulates the verdict in Test Mode. Didit stores submitted media in its sandbox. PaySplit stores the session reference, two check results, status and update time. [PaySplit verification](http://localhost:3000/pages/kyc.html) · [Sandbox test data](https://docs.didit.me/integration/sandbox-testing)
6. To test a failure, set `DIDIT_SANDBOX_SCENARIO=decline_liveness_attack`, reload the environment, restart and use a **second PaySplit test account**. Complete the same verification flow and confirm the failed check keeps salary account provisioning locked. Restore `approve` and restart for later tests.

PaySplit accepts an approval only for the signed-in user's session in the configured workflow, with both the Nigerian registry match and liveness approval. A pending review, a failed camera check, or a finished workflow missing a required result leaves activation and execution locked. Users can still save destinations and draft rules. Set `DIDIT_BVN_WORKFLOW_ID` and `DIDIT_NIN_WORKFLOW_ID` if the approved provider workflow is separate for each identifier.

Additional approved Didit onboarding workflows can be registered in `PAYSplit_KYC_REGIONS`. Each country entry supplies a name, workflow ID, issuing-state code, full phone-number pattern, document label and liveness setting. The hosted workflow collects its required identity data and provider challenges. Nigeria is the configured salary-account market. [PRD coverage and regional configuration](docs/prd-v1.2-coverage.md)

A Ninja key alone shows **Verification setup needed**. Connecting Ninja as the ID source requires its public sandbox API documentation. The Didit workflow above works independently of Ninja.

### If a Supabase confirmation email is missing (optional Supabase mode)

Skip this section when `AUTH_PROVIDER=local`; PaySplit sends and verifies its own confirmation links in that mode.

Enable email confirmations in Supabase Auth before running the hosted onboarding flow.

1. Open the PaySplit project in Supabase and search for the exact email address under **Authentication → Users**. Select the user to check the confirmation date. If it already has a date, sign in to PaySplit with that email and password. [Supabase Users](https://supabase.com/dashboard/project/_/auth/users)
2. Check which email sender the project uses. Supabase’s built-in sender delivers only to members of the project’s organization and currently allows two emails per hour for the whole project. For a first test, use an inbox you control that is listed on the team. A PaySplit account originally created in local mode keeps its own wallet and login identity. Choose a separate address for the Supabase test. [Team members](https://supabase.com/dashboard/org/_/team) · [Supabase email limits](https://supabase.com/docs/guides/auth/auth-smtp)
3. For delivery to other inboxes, enable **Custom SMTP** in Supabase. Enter the sender address, host, port, username and password supplied by your email service, then save. PaySplit uses the same SMTP settings for its own alerts and receipts, with Resend as a fallback when configured. [Supabase SMTP settings](https://supabase.com/dashboard/project/_/auth/smtp)
4. Under **Authentication → URL Configuration**, set **Site URL** to the same HTTPS origin as `PAYSplit_PUBLIC_URL` and add `<origin>/pages/login.html?confirmed=1` to **Redirect URLs**. PaySplit sends this redirect with every signup and resend request.
5. Under **Authentication → Email Templates → Confirm signup**, make the setup action a real link. For example: `<a href="{{ .ConfirmationURL }}">Set up my PaySplit profile</a>`. Without this anchor, the email can contain the URL as plain text but many mail clients will not make it easy to click.
6. For a pending account, sign in to PaySplit and click **Resend confirmation email** once. For a new address, choose **Create an account** once. Check the inbox and spam folder, open the newest confirmation link, then sign in. **Settings → Authentication** should say `supabase`. If delivery fails, open the Auth logs and select the entry at the time of the request. [PaySplit sign-in](http://localhost:3000/pages/login.html) · [Supabase Auth logs](https://supabase.com/dashboard/project/_/logs/auth-logs)

### Configure Paystack salary collection fallback

1. Enable dedicated virtual accounts for your Test Mode business. Set `PAYSTACK_TEST_SECRET_KEY` and `PAYSTACK_DVA_BANK` to the bank slug supported by that business.
2. Set the Test Mode webhook URL to the app's HTTPS origin followed by `/api/payments/webhook`. Reload the environment and restart PaySplit. Use a verified test member to request a salary account.
3. Send a test bank transfer through Paystack’s supported sandbox flow. PaySplit verifies the signed webhook against Paystack’s transaction record, checks the customer and receiver account, posts the deposit once and queues the eligible split. [Dedicated virtual accounts](https://paystack.com/docs/payments/dedicated-virtual-accounts/)

| Message on the dashboard | Next step |
| --- | --- |
| Paystack could not authenticate PaySplit (401) | In the correct Paystack business, select **Test Mode → Settings → API Keys & Webhooks** and copy the current **Test Secret Key** to `PAYSTACK_TEST_SECRET_KEY`. Reload the environment and restart the server. |
| Paystack denied API access (403) | Check the business's test API permissions and any allowed server IPs. If the response persists, give Paystack support the time and HTTP status of the attempt. |
| Salary account provisioning fails | Check that the test business can create dedicated accounts, the configured bank slug is available, and the test customer meets Paystack’s eligibility requirements. |
| Too many requests (429) | Wait a minute and retry once. |

The earlier assessment APIs for simulated self-funding, test checkout, and manual amount-based splits are available with `PAYSplit_LEGACY_DEMO=1` for compatibility tests. The member workspace uses dedicated salary accounts.

### Configure HePaid and ZeptoMail

Set `HEPAID_SECRET_KEY` to the HePaid test secret key. Keep `PAYMENT_PROVIDER`, `SALARY_PROVIDER` and `PAYOUT_PROVIDER` set to `hepaid` to use HePaid across checkout, salary accounts and payouts.

The API key alone is enough to test the core money flow. Hosted checkout results are confirmed with HePaid's verify endpoint, and the dashboard's **Check for salary** action reconciles confirmed credits from the virtual-account transactions endpoint. Signed webhooks are recommended for production, but they need a console-created endpoint and `HEPAID_WEBHOOK_SECRET`; without console access, leave the secret empty and use the verification and salary-check actions.

HePaid checkout amounts must be at least **₦20**. PaySplit rejects smaller amounts before calling the provider so the customer sees a clear validation message instead of a gateway failure.

HePaid's test API is the only deployed environment. Its virtual-account endpoint requires a BVN or NIN. Until PaySplit captures a per-member identity number, test provisioning uses `HEPAID_TEST_IDENTITY_NUMBER`, which must contain only test data. Never use a real identity number in this setting.

For ZeptoMail, set `SMTP_HOST=smtp.zeptomail.com`, `SMTP_PORT=465`, `SMTP_SECURITY=ssl`, `SMTP_USERNAME=emailapikey`, `SMTP_PASSWORD` and `EMAIL_FROM` on the verified `talentnation.ai` domain. Use port `587` with `SMTP_SECURITY=starttls` if your host requires STARTTLS. Set `AUTH_PROVIDER=local` so account confirmation links are generated and delivered by PaySplit through this SMTP account. When SMTP is configured, it takes precedence over Resend. Supabase mode additionally needs the same SMTP details and the clickable `.ConfirmationURL` template in the Supabase dashboard.

Render Free blocks outbound SMTP ports, so PaySplit detects Render and sends confirmation and receipt emails through ZeptoMail's HTTPS API first, without waiting for an SMTP timeout. Other hosts still try SMTP first, with a five-second connection timeout and the same HTTPS fallback. The HTTPS path reuses `SMTP_PASSWORD` as the Send Mail Token; set `ZEPTOMAIL_API_TOKEN` only when the API token is different. Set `EMAIL_TRANSPORT=zeptomail` to force HTTPS or `EMAIL_TRANSPORT=smtp` to force SMTP. If the API rejects the request, check that `EMAIL_FROM` uses the verified domain and that `SMTP_PASSWORD` is still a valid ZeptoMail Send Mail Token.

### Test beneficiary payouts

1. Under **Beneficiaries**, choose the test bank and enter an account number. Review the account name returned by the configured provider and confirm it before saving. Use **Change bank details** to revalidate an earlier Beneficiary. Changing payment details pauses its rule until the member reviews and activates it again.
2. Select that beneficiary in a fixed or percentage rule. After ID verification and liveness pass, confirm a test bank transfer into the dedicated salary account. Linked Beneficiaries use HePaid or the configured Paystack fallback. The receipt shows a skipped allocation when the Beneficiary still needs a linked recipient.
3. Open **Transactions → Refresh payouts** to check pending transfers immediately. The job runner checks the same queue. PaySplit returns funds once for a verified failure or reversal, or when the provider definitively rejects the recipient on the first attempt. An uncertain attempt keeps its reference and reserved funds while PaySplit checks the provider result.

### Export receipts and statements

Under **Transactions**, search by reference or description and filter by type, status, destination and inclusive Nigerian dates. Select a successful transaction to download its receipt. Split reports include pending and skipped allocations and are available in CSV or PDF. Salary-account statements in both formats use the selected dates and include reconciled opening, credit, debit and closing amounts.

### Check notifications

Open **Notifications** to see split results, transfer delays and refunds, provider verification results, and sign-ins. Configure ZeptoMail SMTP or Resend to send alerts and receipts. Members can manage automatic email alerts under **Settings**.

### Run on a host

Start the app with `python3 backend/app/main.py`, set the host's `PORT`, and set `PAYSplit_DB` to a path on persistent storage. Set `PAYSplit_PUBLIC_URL` to the app’s HTTPS origin for account emails. Enter provider credentials as private environment variables on the host. If the HePaid console is available, register its webhook at `/api/hepaid/webhook`; otherwise the API verification and salary-check fallback remains available.

## PRD v1.2 status

[FR-01 through FR-33 acceptance matrix](docs/prd-v1.2-coverage.md)

| Area | Status |
| --- | --- |
| Member journey | Email verification, Nigerian profile and KYC, salary account details, expected salary date, Wallet targets and returns, Beneficiaries, and one editable rule per destination. |
| Salary and records | Automatic monthly split and Run Now share confirmed payment records. Transactions show skipped, pending, completed and refunded allocations. CSV and PDF exports are available. |
| Administration | Role-gated sign-in, profile and password reset, member and transaction views, and test pay-ins to verified demo accounts. |
| Providers | Hosted email, KYC, virtual account provisioning, deposits, transfers and alerts require end-to-end validation with the configured sandbox accounts. Nigeria is the configured jurisdiction. Additional markets require their own identity workflow and payment rails. |
| Submission | The cover and landing page follow the supplied desktop Figma designs. The phone layouts adapt those frames. Other Figma screens, a live URL, and the 3–5 minute demo video are pending. |

The assessment materials are available in the [project scope](https://docs.google.com/document/u/5/d/1q6TDxvXVgaL7TXoS0pa1--2LTcRIdUVRk9yKwuHOMUs/copy), [product requirements](https://docs.google.com/document/d/1UsvaidInrOr8-MqEGXFQdBpvZoyL9EnBXORd4yPBlQM/copy), and [Figma design](https://www.figma.com/design/lvhOGOmnrBQYJDRNdbIP9D/PaySplit?node-id=1-8&t=cN3gkEO1ZQnKDdL3-1).
