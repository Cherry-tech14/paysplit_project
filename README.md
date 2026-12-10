# PaySplit

PaySplit divides a salary between beneficiaries and savings using fixed amounts and percentages. Each pay cycle produces a receipt showing where the money was allocated and how much remains in the collection wallet.

This repository contains the web app, API, and provider adapters for the Talent Nation Full Stack Engineer assessment. The local walkthrough uses simulated funds. Real-sandbox validation and submission deliverables are listed below.

## Run the app

From the repository root, start the server with Python 3.10 or newer. The local app uses the standard library and needs no package installation.

```sh
python3 backend/app/main.py
```

Open PaySplit, create an account and choose **Verification**. With local authentication, simulated payments and no KYC settings, this page offers a demo check. When using sandbox providers, load your settings before starting the server as described below. The app stores data in `backend/paysplit.sqlite3` and applies migrations on startup. Set `PORT` or `PAYSplit_DB` to change the defaults. [PaySplit on localhost](http://localhost:3000)

## Try the assessment example

On a new account, record a **₦600,000** demo pay-in on the dashboard. Add beneficiaries under **Beneficiaries**, then create these four rules under **Split rules**. Pick a saved beneficiary for fixed and percentage rules. Leave the rule label blank to use the beneficiary’s name.

| Destination | Rule | Allocation |
| --- | --- | ---: |
| Family support | 10% of salary | ₦60,000 |
| Mother | Fixed amount | ₦100,000 |
| Brother | Fixed amount | ₦50,000 |
| Savings | Savings amount | ₦200,000 |

Run a split for **₦600,000** with any unused pay-cycle reference. The receipt should total **₦410,000**, including **₦200,000** in savings. The collection wallet should retain **₦190,000**. Open **Transactions** and select the split to inspect all four allocations, or use **Print statement**. Running the same cycle again leaves the balances intact.

## Verify the implementation

```sh
python3 -m unittest discover -s backend/tests -v
```

The suite exercises the example above, account isolation, KYC gating, rounding, concurrent payment retries, rollback after a failed allocation, and migration of existing accounts. Tests use temporary databases and controlled provider responses.

A scheduler can invoke the same split engine as the web app. Use the account ID from **Settings**. Omitting `--cycle` uses the current UTC month.

```sh
python3 -m backend.app.tasks.scheduled_splits --user-id USER_ID --amount 600000 --cycle 2026-12
```

In Paystack Test Mode, select **Split this salary automatically** before opening a salary checkout. After **Confirm payment**, PaySplit credits the confirmed payment and applies active rules once for the UTC month in which the checkout was opened. The **Upcoming salary split** card shows the next cycle or explains why a confirmed salary split is queued. Run the pending jobs from the project root after loading the sandbox environment, or configure your host to run the command periodically.

```sh
python3 -m backend.app.tasks.scheduled_splits --pending
```

## How money moves

- **Wallet balance.** A pay-in credits the collection wallet. A split records one debit and one allocation per destination. Only the parent debit reduces the collection balance, so savings and beneficiary allocations are counted once.
- **Rounding and retries.** The engine calculates in integer kobo and rounds each percentage allocation half up. Verification, funds checks, and ledger writes share one SQLite transaction. Database constraints enforce one pay-in per user and reference, and one split per user and cycle.
- **Access and storage.** API requests resolve a bearer token to its owner. Local passwords use scrypt, stored sessions use token hashes, and beneficiary records retain only the last four account digits. Numbered migrations preserve existing records. New savings allocations retain their type after a rule is removed.

## Tool choices

The Python standard library serves the pages and API in one process. SQLite provides write transactions and unique indexes for balances and pay cycles. Native HTML, CSS, and JavaScript keep the browser app runnable without a build step. The API handlers share one route table and one validation module. [Frontend](frontend/) · [Backend](backend/app/)

Supabase handles password authentication and email confirmation. Didit Test Mode offers Nigerian NIN or BVN lookup and camera liveness in one hosted workflow. PaySplit can retrieve both decisions from its backend, including on localhost. Paystack provides NGN test checkout with server-side verification. Resend supports idempotency keys for emailed receipts. The current SQLite design requires durable storage on the eventual free host.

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
| Resend | On-demand email delivery of a selected split receipt to the account holder. |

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

When the hosted page opens, complete a successful test payment. Return to the PaySplit dashboard in the same tab and click **Confirm payment**. The reference should match the entry in **Test Mode → Transactions** in the Paystack business that issued the key. [Paystack test payment details](https://paystack.com/docs/payments/test-payments/)

## Assessment status

| Area | Status |
| --- | --- |
| Local product | Sign-up, beneficiaries, rules, collection and savings balances, manual splits, transaction detail, receipts, and printable statements are runnable. |
| Provider evidence | End-to-end validation against real sandbox accounts is pending for authentication, KYC with liveness, payments, and email. |
| Salary automation | A confirmed salary checkout triggers one split per cycle, with a pending-job runner and an upcoming-splits view. Dedicated virtual accounts and scheduled job hosting are outstanding. |
| Disbursement and alerts | Beneficiary allocations are recorded locally. Provider payouts, transfer reconciliation and retries, and automatic success or failure notifications are outstanding. |
| Submission | Figma parity review, a live URL on a free host, and the 3–5 minute demo video are pending. |

The assessment materials are available in the [project scope](https://docs.google.com/document/u/5/d/1q6TDxvXVgaL7TXoS0pa1--2LTcRIdUVRk9yKwuHOMUs/copy), [product requirements](https://docs.google.com/document/d/1UsvaidInrOr8-MqEGXFQdBpvZoyL9EnBXORd4yPBlQM/copy), and [Figma design](https://www.figma.com/design/lvhOGOmnrBQYJDRNdbIP9D/PaySplit?node-id=1-8&t=cN3gkEO1ZQnKDdL3-1).
