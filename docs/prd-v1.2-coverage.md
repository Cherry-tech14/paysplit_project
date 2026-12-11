# PaySplit v1.2 acceptance matrix

The local demo uses simulated identities and funds. The integration tests use controlled provider responses and verify the signed Paystack event path. Production acceptance also depends on the provider, operating model and release decisions in PRD sections 12–15.

| FR | Implementation | Acceptance evidence or dependency |
| --- | --- | --- |
| FR-01 | Registration validates names, email and matching passwords. Confirmation links expire, can be used once, and support resend. | Auth and salary product tests exercise the gate, invalid credentials and token replay. Hosted email delivery needs a provider run. |
| FR-02 | The verified member can sign in and resume profile setup or KYC from the dashboard. | Browser onboarding and backend session checks. |
| FR-03 | Settings saves a supported country and validates its phone format. | Browser onboarding and profile tests. Nigeria is configured by default. |
| FR-04 | Members choose BVN or NIN, or the document method of a configured jurisdiction. The hosted workflow collects the identifier, required challenge and liveness evidence. | Demo sample validation and Didit/Dojah fixtures. Test each approved hosted path with its configured requirements. |
| FR-05 | The verification screen exposes in-progress, review, action, approval, rejection and re-verification states. | Provider fixtures cover combined checks and stale decisions. Raw identity numbers and camera data stay with the provider. |
| FR-06 | Email verification permits configuration. Backend checks protect activation, salary account setup, execution and Wallet returns. | Salary product tests send restricted requests directly and verify that drafts are allowed before KYC. |
| FR-07 | Eligible Nigerian users are queued for salary account provisioning. The account shows bank details, copy/share controls and retry status. | Demo and mocked Paystack DVA provisioning, confirmed pay-ins and webhook replay. Real DVA eligibility and settlement rules need provider confirmation. |
| FR-08 | The expected salary day is editable. The dashboard and Split Rules show estimated salary and split dates, including month-end and awaited states. | Calendar and salary product tests. Execution reads confirmed payments only. |
| FR-09 | Wallets require a name and category and offer an optional target and description. Save or continue to rule creation. | Demo browser flow, Wallet endpoint checks and a database constraint for one rule per Wallet. |
| FR-10 | Wallet details show target progress, current balance, allocated and returned totals, pending amounts when present, linked rule and activity. | Wallet balances and activity are exercised in salary product tests. |
| FR-11 | A review shows source, destination, amount and fee. The ledger posts an idempotent internal Wallet return in demo mode. | Balance, ownership and duplicate-request tests. Provider Wallet returns require an approved operating model and provider rail. |
| FR-12 | Beneficiaries have categories and optional narration. Paystack accounts are looked up, reviewed and revalidated when changed. | Mocked account lookup and masking tests. Confirm bank coverage and account resolution in the Paystack sandbox. |
| FR-13 | Beneficiary details show masked account, account name when available, narration, date added, linked rule and transfer history. | Browser and API checks for current details and retained transfer snapshots. |
| FR-14 | The rule form collects a name, type, destination, method, value and priority, with preselection from destination details. | One-destination validation, ownership and duplicate tests. |
| FR-15 | Fixed and percentage rules execute in priority order. New priorities use 1–10 with creation order as the tie-breaker. | Priority, rounding and original-salary calculation tests. |
| FR-16 | Rules are drafts until a verified eligible member explicitly confirms activation. | Direct API tests for both the KYC gate and the confirmation requirement. |
| FR-17 | The member can filter rule states, inspect activity, edit, pause, resume or delete a rule. | Draft/active/paused state tests and immutable execution references. |
| FR-18 | Background execution and Run Now use the same confirmed payment. Run Now reviews a plan and validates it again when confirmed. | Concurrent automatic/manual, stale-review and duplicate-payment tests. |
| FR-19 | Rules that cannot be funded in full are skipped and later rules are evaluated. The record includes requested and available amounts and the remaining salary. | Priority, insufficient-funds, mixed-outcome and exact-kobo tests. |
| FR-20 | Split history and reports retain allocation values, priority, status and destination at execution. | Tests delete a rule and Beneficiary and verify that the receipt and references still exist. Older entries retain the metadata captured by their original version. |
| FR-21 | Dashboard shows salary account details and balance, received amounts for a selected period, successful allocations, Wallet balances, expected dates and recent activity. | Browser walkthrough and separate reporting for simulated, pending and confirmed activity. |
| FR-22 | Transaction history filters by type, status, destination and date and searches descriptions and references. | API filters and browser history. Mobile layout presents transaction fields as compact rows. |
| FR-23 | Transaction detail shows references, source and destination, reported fees, status and outcome. Statements in CSV and PDF reconcile opening, credit, debit and closing balances. | Ownership, date-range and reconciliation assertions and browser download checks. Provider fee policy still requires approval. |
| FR-24 | Preferences control optional email. Verification and security notices have separate delivery rules. Events cover welcome, salary, disbursement, transfer failure and monthly results. | Notification deduplication and retry tests. Check delivery and approved templates with the configured sender. |
| FR-25 | Settings manages profile, salary details and expected date. Sensitive profile changes and closure require the current password. Closure retains financial records. | Backend reauthentication and closure checks. Provider account closure and legal retention follow the approved operating policy. |
| FR-26 | Backend ownership and admin checks protect resources. Masked details and scoped session tokens protect access. | Account isolation, role checks, masked bank details and session tests. Production security and privacy review are release gates. |
| FR-27 | Integer kobo postings form a double-entry ledger. Statements, Wallets and salary balances derive from those records. | Balanced postings, immutable snapshots, migrations and compensating-refund tests. |
| FR-28 | Stable payment, cycle and payout references prevent duplicates. Verification and retries update audit history. | Replay, concurrency, timeout, delayed provider response and reversal tests. |
| FR-29 | Separate admin sign-in and password reset use server roles, hashed credentials and revocable sessions. | Admin denial and single-use password reset tests. Confirm reset email delivery in the sandbox. |
| FR-30 | Overview shows registered, verified and unverified counts plus confirmed provider and demo totals. Users have pay-in eligibility explanations. | Admin overview, search, detail and rejected ineligible pay-in tests. |
| FR-31 | Admins can filter platform salary history and open a payment, its split, and the member’s destination configuration. | Platform history filters and browser inspection of requested, allocated, pending and skipped outcomes. |
| FR-32 | An admin reviews and confirms a demo pay-in. The demo event enters the same deposit confirmation and split logic. Runs retain the actor, amount, date and reference. | Admin browser walkthrough, replay test and signed Paystack webhook fixtures. Initiating an actual provider sandbox pay-in from the admin console requires a supported provider test rail. |
| FR-33 | Admin settings updates first name, last name and phone after password confirmation. Password reset revokes existing sessions. | Admin profile controls, password reset tests and audit events. |

## Verify locally

Run `python3 -B -m unittest discover -s backend/tests -v`. The cases in [test_salary_product.py](../backend/tests/test_salary_product.py) cover the PRD workflow on a temporary database. The [demo walkthrough](../README.md#try-the-assessment-example) exercises the same member and administrator screens. The [OpenAPI contract](../openapi.yaml) lists the endpoints and their inputs.

## Regional configuration

Set `DIDIT_BVN_WORKFLOW_ID` and `DIDIT_NIN_WORKFLOW_ID` if the approved Nigerian provider uses separate workflows. Use the general workflow setting when both methods are available in one hosted workflow. With a Didit key configured, `PAYSplit_KYC_REGIONS` can map additional approved two-letter country codes to objects containing `name`, `workflow`, `issuingState` and `phonePattern`. Optional keys are `methodLabel` and `livenessRequired`. The hosted workflow determines which documents or challenges to show. Additional financial markets require approved currencies, fee and limit policies and payment rails.

## Launch evidence still required

- Run actual Supabase or Resend email confirmation, Didit verification and liveness, and Paystack dedicated-account provisioning, signed deposit and external payout in approved sandboxes. The last Paystack dedicated-account availability check returned HTTP 403.
- Confirm the provider-supported way for an admin to initiate a test salary and confirm the authorised Wallet-return rail. The local admin and Wallet flows use demo funds.
- Approve the confirmed-funds and salary-identification rules, transaction limits and fees, supported markets, statements, account closure and retention policies. Complete security, accessibility, compliance and operational readiness reviews before production.
- Agree reporting windows, metric owners and launch thresholds. Audit events record registration, email approval, KYC, provisioning, destination creation, rule activation, split and payout outcomes. Proposed weekly onboarding and monthly reliability cohorts need product and engineering sign-off. Signup-start, retention and support-contact reporting require additional event sources. Production thresholds remain unmeasured.
