# PaySplit

PaySplit divides a salary between beneficiaries and savings using fixed amounts and percentages. Each pay cycle produces a receipt showing where the money was allocated and how much remains in the collection wallet.

This repository contains the web app, API, and provider adapters for the Talent Nation Full Stack Engineer assessment. The local walkthrough uses simulated funds. Real-sandbox validation and submission deliverables are listed below.

## Run the app

From the repository root, start the server with Python 3.10 or newer and SQLite 3.35 or newer. The local app uses the standard library and needs no package installation.

```sh
python3 backend/app/main.py
```

Open PaySplit, create an account and choose **Verification**. With local authentication, simulated payments and no KYC settings, this page offers a demo check. When using sandbox providers, load your settings before starting the server as described below. The app stores data in `backend/paysplit.sqlite3` and applies migrations on startup. Set `PORT` or `PAYSplit_DB` to change the defaults. [PaySplit on localhost](http://localhost:3000)

## Try the assessment example

On a new account, open **Savings → Create savings wallet** and record a **₦600,000** demo pay-in on the dashboard. Add beneficiaries under **Beneficiaries**, then create these four rules under **Split rules**. Pick a saved beneficiary for fixed and percentage rules. Leave the rule label blank to use the beneficiary’s name.

| Destination | Rule | Allocation |
| --- | --- | ---: |
| Family support | 10% of salary | ₦60,000 |
| Mother | Fixed amount | ₦100,000 |
| Brother | Fixed amount | ₦50,000 |
| Savings | Savings amount | ₦200,000 |

Complete **Verification**, then run a split for **₦600,000** with any unused pay-cycle reference. The receipt should total **₦410,000**, including **₦200,000** in savings. The collection wallet should retain **₦190,000**. Open **Transactions** to inspect all four allocations and **Notifications** to see the completion alert. Running the same cycle again leaves the balances intact.

## Verify the implementation

```sh
python3 -B -m unittest discover -s backend/tests -v
```

The suite covers the assessment example, KYC and account access, session expiry, odd-kobo rounding, balanced ledger entries, concurrent payment confirmations, safe payout refunds, notification delivery retries, and migration of existing accounts. Tests use temporary databases and controlled provider responses.

A scheduler can invoke the same split engine as the web app. Use the account ID from **Settings**. Omitting `--cycle` uses the current UTC month.

```sh
python3 -m backend.app.tasks.scheduled_splits --user-id USER_ID --amount 600000 --cycle 2026-12
```

In Paystack Test Mode, select **Split this salary automatically** before opening salary checkout. PaySplit verifies the payment when Paystack returns you to the dashboard or sends the signed payment webhook. **Confirm payment** can also check a reference. PaySplit applies the rules once for the UTC month in which checkout opened. The **Upcoming salary split** card shows the next cycle or the reason a confirmed split is queued.

While the app is running, it checks queued splits, payouts, and email alerts every 30 seconds when the relevant providers are configured. Pending jobs persist across restarts. You can also run one pass from the project root with the same sandbox environment.

```sh
python3 -m backend.app.tasks.scheduled_splits --pending
```

## How money moves

- **Wallet balance.** Each movement stores an integer kobo amount with a debit and credit account. `ledger_postings` exposes both sides, and wallet balances come from those entries. Split debits move through a clearing account before allocation to savings or beneficiaries. Payout refunds credit the collection wallet. Movement amounts and accounts are immutable while the account exists.
- **Rounding and retries.** Percentage allocations use the original salary. PaySplit rounds their combined total to the nearest kobo, then gives extra kobo to the largest fractional shares. Rules with smaller priority numbers execute first and break ties, with creation order used for equal priorities. A 50/50 split of ₦100.01 allocates ₦50.01 and ₦50.00. The database enforces one pay-in per reference and one split per pay cycle for each account.
- **Access and storage.** PaySplit checks account ownership on the server, uses scrypt for local passwords, and stores hashes of sessions that expire after seven days. Beneficiary records retain the last four account digits. **Settings → Download account data** exports the account’s activity and audit events. Account deletion purges this data.

## Tool choices

The Python standard library serves the pages and API in one process. SQLite provides write transactions and unique indexes for balances and pay cycles. Native HTML, CSS, and JavaScript keep the browser app runnable without a build step. The API handlers share one route table and one validation module. [Frontend](frontend/) · [Backend](backend/app/) · [OpenAPI contract](openapi.yaml)

Supabase handles password authentication and email confirmation. Didit Test Mode offers Nigerian NIN or BVN lookup and camera liveness in one hosted workflow. PaySplit can retrieve both decisions from its backend, including on localhost. Paystack provides NGN test checkout with server-side verification. Resend supports idempotency keys for receipts and alerts. Choose durable storage for the SQLite database when hosting PaySplit.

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
| Supabase Auth | Registration, confirmation email resends, and password sign-in. |
| Didit Test Mode | Hosted Nigerian ID lookup and camera liveness. The backend retrieves the user's decision from Didit when they refresh or run a split. |
| Dojah (existing integration) | A widget configured for Nigerian government data and liveness can report both results to `/api/kyc/webhook`. This requires `DOJAH_APP_ID`, `DOJAH_PUBLIC_KEY`, `DOJAH_WIDGET_ID` and the subscription's `DOJAH_WEBHOOK_SECRET`. |
| Paystack | Test checkout and server-side confirmation of the reference, customer, currency, and amount before crediting the wallet. |
| Resend | Automatic event alerts and on-demand split receipts to the account holder. |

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
5. Sign in and open **Verification**. Tick consent, click **Start verification**, then **Continue to Didit in a new tab**. Use fictional test details for the Nigerian lookup (the number takes 11 digits), allow camera access and follow the prompts. Return to PaySplit and click **Refresh status**. Both **Nigerian ID** and **Camera liveness** should say **Passed**. Didit runs the camera capture and simulates the verdict in Test Mode. Didit stores submitted media in its sandbox. PaySplit stores the session reference, two check results, status and update time. [PaySplit verification](http://localhost:3000/pages/kyc.html) · [Sandbox test data](https://docs.didit.me/integration/sandbox-testing)
6. To test a failure, set `DIDIT_SANDBOX_SCENARIO=decline_liveness_attack`, reload the environment, restart and use a **second PaySplit test account**. Fund it with test money, add a rule and complete the same verification flow. After refreshing, a split should be blocked and the collection balance should stay the same. Restore `approve` and restart for later tests.

PaySplit accepts an approval only for the signed-in user's session in the configured workflow, with both the Nigerian registry match and liveness approval. A pending review, a failed camera check, or a finished workflow missing a required result leaves splitting locked. Users can still add beneficiaries and rules. Accounts with an older completion-only approval need to complete the new checks.

A Ninja key alone shows **Verification setup needed**. Connecting Ninja as the ID source requires its public sandbox API documentation. The Didit workflow above works independently of Ninja.

### If a Supabase confirmation email is missing

1. Open the PaySplit project in Supabase and search for the exact email address under **Authentication → Users**. Select the user to check the confirmation date. If it already has a date, sign in to PaySplit with that email and password. [Supabase Users](https://supabase.com/dashboard/project/_/auth/users)
2. Check which email sender the project uses. Supabase’s built-in sender delivers only to members of the project’s organization and currently allows two emails per hour for the whole project. For a first test, use an inbox you control that is listed on the team. A PaySplit account originally created in local mode keeps its own wallet and login identity. Choose a separate address for the Supabase test. [Team members](https://supabase.com/dashboard/org/_/team) · [Supabase email limits](https://supabase.com/docs/guides/auth/auth-smtp)
3. For delivery to other inboxes, enable **Custom SMTP** in Supabase. Enter the sender address, host, port, username and password supplied by your email service, then save. PaySplit’s `RESEND_API_KEY` is used for split receipts. [Supabase SMTP settings](https://supabase.com/dashboard/project/_/auth/smtp)
4. For a pending account, sign in to PaySplit and click **Resend confirmation email** once. For a new address, choose **Create an account** once. Check the inbox and spam folder, open the newest confirmation link, then sign in. **Settings → Authentication** should say `supabase`. If delivery fails, open the Auth logs and select the entry at the time of the request. [PaySplit sign-in](http://localhost:3000) · [Supabase Auth logs](https://supabase.com/dashboard/project/_/logs/auth-logs)

### Troubleshoot Paystack test checkout

Reload `backend/.env` in the server terminal using the commands above, then restart PaySplit. Open [the health endpoint](http://localhost:3000/api/health) and look for `"providerMode": "paystack-test"`. This reports the configured mode. To check that Paystack actually accepts the request, sign in, enter `1000` under **Fund your wallet**, and choose **Open test checkout**.

| Message on the dashboard | Next step |
| --- | --- |
| Paystack could not authenticate PaySplit (401) | In the correct Paystack business, select **Test Mode → Settings → API Keys & Webhooks** and copy the current **Test Secret Key** to `PAYSTACK_TEST_SECRET_KEY`. Reload the environment and restart the server. |
| Paystack denied API access (403) | Check the business's test API permissions and any allowed server IPs. If the response persists, give Paystack support the time and HTTP status of the attempt. |
| Currency, amount, email, or callback validation | Follow the field named in the message. The wallet uses NGN, the amount field takes naira, and the payer email comes from **Settings**. For a first test you can leave `PAYSTACK_CALLBACK_URL=` empty. |
| Too many requests (429) | Wait a minute and retry once. |

When the hosted page opens, complete a successful test payment. For automatic confirmation after checkout on localhost, set `PAYSTACK_CALLBACK_URL=http://localhost:3000/pages/dashboard.html` and reload the environment before starting the server. You can also return to PaySplit in the same tab and click **Confirm payment**. The reference should match the entry in **Test Mode → Transactions** in the Paystack business that issued the key. [Paystack test payment details](https://paystack.com/docs/payments/test-payments/)

### Test beneficiary payouts

1. Under **Beneficiaries**, select **Link for Paystack test payouts**, choose the test bank, and save a recipient whose account Paystack can resolve. For an earlier beneficiary, use **Link payout** and re-enter the account number with the saved last four digits.
2. Select that beneficiary in a fixed or percentage rule. After ID verification and liveness pass, fund the collection wallet with a test payment and run a split. Linked beneficiaries go through Paystack Test Mode. **Recorded locally** identifies allocations without a linked payout.
3. Open **Transactions → Refresh payouts** to check pending transfers immediately. The job runner checks the same queue. PaySplit returns funds once for a verified failure or reversal, or when Paystack definitively rejects the recipient on the first attempt. An uncertain attempt keeps its reference and reserved funds while PaySplit checks the provider result.
4. On a hosted instance, set the Paystack Test Mode webhook URL to the app's HTTPS URL followed by `/api/payments/webhook`. Set `PAYSTACK_CALLBACK_URL` to the hosted dashboard URL. The backend verifies the webhook signature and provider details before queueing work or updating the ledger.

### Export receipts and statements

Under **Transactions**, search by reference or description and filter by status. Select any row to view its details. Use **Download statement CSV** for collection wallet entries and **Download receipt CSV** for split allocations. The **Print statement** and **Print receipt** buttons support saving a PDF in the browser's print dialog.

### Check notifications

Open **Notifications** to see split results, transfer delays and refunds, provider verification results, and sign-ins. When `RESEND_API_KEY` and `RESEND_FROM` are set, the job runner emails alerts to the account holder. **Email receipt** remains available on a split receipt.

### Run on a host

Start the app with `python3 backend/app/main.py`, set the host's `PORT`, and set `PAYSplit_DB` to a path on persistent storage. Enter provider credentials as private environment variables on the host. Configure the Paystack test webhook and callback for the host's HTTPS address. The running app processes the queue using its own database.

## Assessment status

| Area | Status |
| --- | --- |
| Local product | Sign-up, savings creation, beneficiaries, rules, wallet balances, manual splits, searchable history, transaction details, notifications, receipts, and statement and account exports are runnable. |
| Provider evidence | End-to-end validation against real sandbox accounts is pending for authentication, KYC with liveness, payments, and email. |
| Salary automation | The app retries queued work while running, and SQLite prevents two splits for the same account and cycle. The hosted Paystack webhook still needs end-to-end validation. |
| Disbursement and alerts | Linked beneficiaries use Paystack test payouts with reference-based retries, ledger refunds, and signed webhook reconciliation. Split and transfer events appear in the app and use Resend for email when configured. |
| Submission | Figma parity review, a live URL on a free host, and the 3–5 minute demo video are pending. |

The assessment materials are available in the [project scope](https://docs.google.com/document/u/5/d/1q6TDxvXVgaL7TXoS0pa1--2LTcRIdUVRk9yKwuHOMUs/copy), [product requirements](https://docs.google.com/document/d/1UsvaidInrOr8-MqEGXFQdBpvZoyL9EnBXORd4yPBlQM/copy), and [Figma design](https://www.figma.com/design/lvhOGOmnrBQYJDRNdbIP9D/PaySplit?node-id=1-8&t=cN3gkEO1ZQnKDdL3-1).
