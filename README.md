# PaySplit

PaySplit divides a salary between beneficiaries and savings using fixed amounts and percentages. Each pay cycle produces a receipt showing where the money was allocated and how much remains in the collection wallet.

This repository contains the web app, API, and provider adapters for the Talent Nation Full Stack Engineer assessment. The local walkthrough uses simulated funds. Real-sandbox validation and submission deliverables are listed below.

## Run the app

From the repository root, start the server with Python 3.10 or newer. The local app uses the standard library and needs no package installation.

```sh
python3 backend/app/main.py
```

Open [PaySplit on localhost](http://localhost:3000). Create an account, then open **Verification** to complete the local demo check. The app stores data in `backend/paysplit.sqlite3` and applies migrations on startup. Set `PORT` or `PAYSplit_DB` to change the defaults.

## Try the assessment example

On a new account, record a **₦600,000** demo pay-in on the dashboard. Add beneficiaries under **Beneficiaries**, then create these four rules under **Split rules**.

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

## How money moves

- **Wallet balance.** A pay-in credits the collection wallet. A split records one debit and one allocation per destination. Only the parent debit reduces the collection balance, so savings and beneficiary allocations are counted once.
- **Rounding and retries.** The engine calculates in integer kobo and rounds each percentage allocation half up. Verification, funds checks, and ledger writes share one SQLite transaction. Database constraints enforce one pay-in per user and reference, and one split per user and cycle.
- **Access and storage.** API requests resolve a bearer token to its owner. Local passwords use scrypt, stored sessions use token hashes, and beneficiary records retain only the last four account digits. Numbered migrations preserve existing records. New savings allocations retain their type after a rule is removed.

## Tool choices

The Python standard library serves the pages and API in one process. SQLite provides write transactions and unique indexes for balances and pay cycles. Native HTML, CSS, and JavaScript keep the browser app runnable without a build step. The API handlers share one route table and one validation module. [Frontend](frontend/) · [Backend](backend/app/)

Supabase handles password authentication and email confirmation. Dojah offers a hosted Nigerian identity flow with configurable liveness checks. Paystack provides NGN test checkout with server-side verification. Resend supports idempotency keys for emailed receipts. The current SQLite design requires durable storage on the eventual free host.

## Configure a provider sandbox

The server reads its process environment. To use a local settings file, copy the example to `backend/.env`, fill in the relevant values, then export them in your shell before starting the server. [Environment example](backend/.env.example)

```sh
set -a
. backend/.env
set +a
python3 backend/app/main.py
```

| Adapter | What is wired |
| --- | --- |
| Supabase Auth | Registration, email confirmation when enabled, and password sign-in. |
| Dojah | Hosted identity widget and signed completion events at `/api/kyc/webhook`. The Nigerian flow requires a widget configured for NIN or BVN and liveness. |
| Paystack | Test checkout and server-side confirmation of the reference, customer, currency, and amount before crediting the wallet. |
| Resend | On-demand email delivery of a selected split receipt to the account holder. |

## Assessment status

| Area | Status |
| --- | --- |
| Local product | Sign-up, beneficiaries, rules, collection and savings balances, manual splits, transaction detail, receipts, and printable statements are runnable. |
| Provider evidence | End-to-end validation against real sandbox accounts is pending for authentication, KYC with liveness, payments, and email. |
| Salary automation | The scheduler command is implemented. Dedicated virtual accounts, pay-in-triggered execution, and an upcoming-splits view are outstanding. |
| Disbursement and alerts | Beneficiary allocations are recorded locally. Provider payouts, transfer reconciliation and retries, and automatic success or failure notifications are outstanding. |
| Submission | Figma parity review, a live URL on a free host, and the 3–5 minute demo video are pending. |

The assessment materials are available in the [project scope](https://docs.google.com/document/u/5/d/1q6TDxvXVgaL7TXoS0pa1--2LTcRIdUVRk9yKwuHOMUs/copy), [product requirements](https://docs.google.com/document/d/1UsvaidInrOr8-MqEGXFQdBpvZoyL9EnBXORd4yPBlQM/copy), and [Figma design](https://www.figma.com/design/lvhOGOmnrBQYJDRNdbIP9D/PaySplit?node-id=1-8&t=cN3gkEO1ZQnKDdL3-1).
