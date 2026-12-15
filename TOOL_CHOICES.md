# PaySplit Tool-Choice Writeup

This document is the required writeup of the tools, sandboxes, platforms, languages, and frameworks used to build PaySplit. It explains what each choice does, why it was selected, and the trade-offs involved.

PaySplit was built as a working end-to-end product under a one-week timebox. The main selection criteria were therefore:

- Deliver a correct, usable product rather than a large but incomplete stack.
- Use real provider sandboxes, not mocked payment, KYC, or email flows.
- Keep the number of moving parts and deployment requirements low.
- Preserve money correctness through transactions, idempotency, and an auditable ledger.
- Keep provider-specific code isolated so a sandbox can be replaced without rewriting the product.
- Prefer free or test-mode services, as required by the assessment.

## At a glance

| Layer | Selection | What it does in PaySplit |
| --- | --- | --- |
| Language | Python  | Runs the HTTP API, business logic, provider integrations, scheduled work, tests, and administrator CLI. |
| Backend framework | None; Python standard library | Provides the HTTP server, routing layer, JSON handling, outbound HTTP, cryptography, CSV generation, and background worker. |
| Frontend language | HTML, CSS, JavaScript  | Implements the landing page, authentication screens, dashboard, split-rule builder, KYC flow, history, settings, and administrator workspace. |
| Frontend framework | None | Uses browser-native JavaScript modules and shared CSS rather than React, Vue, or a bundler. |
| Database | SQLite  | Stores users, sessions, Wallets, Beneficiaries, rules, salary accounts, transactions, ledger postings, notifications, audit records, and KYC state. |
| Authentication | Local PaySplit Auth by default; optional Supabase Auth | Handles registration, confirmation, sign-in, sessions, account closure, and administrator access. |
| KYC sandbox | Didit Test Mode | Provides hosted Nigerian BVN/NIN identity lookup and active camera liveness. |
| Payments sandbox | HePaid Test Mode | Provides hosted checkout, virtual salary accounts, salary-deposit reconciliation, bank resolution, and beneficiary payouts. |
| Payment fallback | Paystack Test Mode | Retained for the legacy demo, dedicated-account fallback, and payout reconciliation. |
| Email provider | ZeptoMail over HTTPS and SMTP | Sends account-confirmation links, password-reset messages, split receipts, and other notifications. |
| Email fallback | Resend | Optional fallback when ZeptoMail or SMTP is not configured. |
| KYC fallback | Dojah adapter | Retained as an alternative KYC webhook integration. |
| Hosting platform | Render | Runs the Python server and serves both the static frontend and API over HTTPS. |
| Testing tools | Python `unittest`, `unittest.mock`, temporary SQLite databases | Exercise authentication, provider failures, salary splits, payouts, ledger integrity, KYC, email, and authorization. |
| Source control | Git and GitHub | Version control, reviewable patches, and deployment integration with Render. |
| UI icons | Inline SVG | Keeps the interface pure code with no image or icon-asset pipeline. |
| Statements and receipts | Python CSV module and a small built-in PDF writer | Produces downloadable CSV and PDF records without adding a third-party dependency. |

## Language and runtime

### Python 

Python was selected because it is well suited to the parts of PaySplit that matter most: transactional SQL, provider HTTP calls, validation, scheduled work, and automated business-rule tests. It also allows the backend, integrations, command-line administrator tool, and tests to share one language and one set of models.

The implementation deliberately uses only the Python standard library. Important modules include:

- `http.server.ThreadingHTTPServer` for the HTTP server.
- `sqlite3` for storage and transactions.
- `urllib.request` for provider API calls.
- `hashlib`, `hmac`, and `secrets` for password hashing, token hashing, signatures, and random identifiers.
- `threading` for the in-process background worker and request limiting.
- `csv`, `json`, and `pathlib` for exports, serialization, and file handling.

The main advantage is portability: a fresh checkout can run without `pip install`, a virtual environment, a package lockfile, or a dependency supply chain. That reduced deployment risk during the assessment and made the test suite easy to run.

The trade-off is that the standard-library HTTP server is not a high-scale application server. It is appropriate for this single-service assessment deployment, but a production version with multiple instances, heavy traffic, or independent workers should move to an ASGI framework such as FastAPI or Django and a managed database.

## Frontend

### HTML, CSS, and browser-native JavaScript

The frontend is built with plain HTML, shared CSS, and ES-module JavaScript. There is no React, Vue, Svelte, npm, bundler, or frontend build step. This was chosen because:

- The Figma experience could be reproduced directly with semantic HTML, CSS grid/flexbox, responsive media queries, and inline SVG icons.
- Static pages can be served by the same Python process as the API, reducing deployment to one service.
- There is no generated build output to deploy or keep in sync.
- The code remains inspectable to an assessor without needing a framework toolchain.
- Browser-native APIs cover the required behavior: `fetch`, ES modules, `localStorage` for theme and session state, dialogs, and accessible form controls.

JavaScript is split by responsibility, including `api.js`, `auth.js`, `dashboard.js`, `split-rules.js`, `wallets.js`, `beneficiaries.js`, `kyc.js`, `transactions.js`, and `admin.js`. Shared UI and theme behavior live in `ui.js` and `theme.js`.

The trade-off is that component reuse and client-side state are managed manually. A larger product with many teams and complex client state would benefit from a typed component framework. For this timebox, the smaller stack made the visual and behavioral work faster and the deployment simpler.

## Backend architecture and framework

### No separate web framework

PaySplit has a small explicit router in `backend/app/routes.py` and `backend/app/main.py`. Each route receives a request object containing validated input, the database connection, the authenticated user, and settings. Provider code is isolated under `backend/app/integrations/`, while business rules live under `backend/app/services/`.

This structure was chosen to keep the request path visible and predictable, especially for authorization and money handling. Every protected route is checked server-side; hiding a button in the browser is never treated as authorization.

The trade-off is that routing, validation helpers, and response handling are maintained by the project rather than supplied by a framework. A framework would provide more built-in conventions and middleware, but would also add dependencies and setup time not required for the current API size.

## Database and money records

### SQLite

SQLite was chosen because PaySplit needs reliable local transactions more than it needs a distributed database. It provides:

- ACID transactions for salary splits, payouts, Wallet movements, and refunds.
- Foreign keys and unique constraints for duplicate-email prevention and idempotency.
- `BEGIN IMMEDIATE` write transactions to reduce concurrent double-processing.
- Ordered SQL migrations applied during startup.
- A single file that is easy to back up, inspect, and place on a persistent disk.
- Fast, isolated temporary databases for automated tests.

Money is stored as integer kobo rather than floating-point naira. Ledger postings and transaction records make balances reconstructable and auditable instead of relying on a mutable display value.

The trade-off is persistence and scaling. SQLite is a single-service database, and it is only durable if the file is stored on persistent storage. A free Render instance has an ephemeral filesystem, so it is suitable only for demos and data may reset. A paid Render disk, Railway volume, or VM with durable storage is required for stable data. A horizontally scaled production deployment should migrate to PostgreSQL or another managed relational database.

### Direct SQL instead of an ORM

Direct SQL was selected to make ledger queries, constraints, locking, and migration order explicit. This is useful for a financial workflow where it must be obvious which rows are written in one transaction and which uniqueness rule prevents duplicate processing.

The trade-off is more handwritten query code and less automatic model generation. For a larger team, an ORM or query builder with careful transaction boundaries would be worth considering.

## Authentication and security

### Local PaySplit Auth by default

Local authentication is the default because PaySplit must control confirmation links, resend behavior, session lifetime, administrator rules, and account closure. Passwords are derived with `hashlib.scrypt`; session tokens are random, stored only as SHA-256 hashes, expire after seven days, and can be revoked. Authorization is enforced on the server for both member and administrator routes.

This choice reduced the number of external services involved in the most important account flow and made email-confirmation troubleshooting controllable inside the app.

The trade-off is that PaySplit owns password and session security. A production system must add operational controls such as breached-password checks, stronger rate limiting, security monitoring, and a formal incident-response process.

### Optional Supabase Auth

Supabase Auth is supported as an alternative because it is a real hosted authentication provider and the assessment permits provider-backed authentication. It is opt-in through `AUTH_PROVIDER=supabase`; merely adding a Supabase URL and key does not switch the app away from local auth.

The trade-off is that Supabase then owns confirmation delivery and its own email quotas and template settings. Local auth remains the recommended default for this repository because it keeps confirmation behavior under PaySplit's SMTP configuration.

## KYC and liveness sandbox

### Didit Test Mode

Didit was selected for KYC because its hosted workflow covers both required parts of the assessment in one provider:

- Nigerian BVN/NIN identity lookup through an ID verification workflow.
- Active camera liveness.

PaySplit creates a provider session, sends the member to Didit's hosted HTTPS flow, then verifies the decision for the same user, workflow, session, issuing state, identity result, and liveness result before unlocking financial actions. Keeping this logic server-side prevents a client from marking itself verified.

The trade-off is dependency on Didit availability, camera permission, and sandbox configuration. The deployed app must use HTTPS and a published workflow containing the correct identity and liveness steps. Only fictional test identity data should be used in the sandbox.

### Dojah adapter

A Dojah webhook adapter remains available as an alternative KYC integration. It was not the primary choice because Didit provided the combined hosted identity and active-liveness experience needed for the assessment with less custom browser verification work.

## Payments and payout sandbox

### HePaid Test Mode

HePaid was selected because it was the payment provider supplied with the assessment materials and its test API covers the product model PaySplit needs:

- Hosted checkout creation and verification.
- Virtual salary/collection accounts.
- Salary transaction reconciliation.
- Bank and Beneficiary resolution.
- External beneficiary transfers and payout status checks.
- Idempotency keys and optional signed webhooks.

Provider calls are isolated in `backend/app/integrations/hepaid.py`. Server-side verification checks the amount, currency, customer, reference, and status before a payment or salary deposit is accepted. Payouts use stable references and idempotency so a retry cannot intentionally pay the same Beneficiary twice.

The trade-off is that HePaid is a test sandbox with access restrictions and test-only funds. A production deployment would need approved production credentials, production webhooks, operating-model approval, reconciliation monitoring, and provider-settlement review. The current integration also supports manual salary reconciliation because webhook console access may not be available for every test account.

### Paystack Test Mode as a fallback

Paystack is retained as an optional fallback for the legacy demo, dedicated-account provisioning, and payout reconciliation. It provides a familiar Nigerian payment sandbox and a second implementation path if the HePaid test environment cannot provision a particular resource.

The trade-off is additional provider-specific code and configuration. It is not required when HePaid is healthy and configured as the primary provider.

## Email delivery

### ZeptoMail with SMTP and HTTPS transports

ZeptoMail was selected because the assessment supplied a verified sender domain and send-mail credentials. It handles account-confirmation links, password resets, split receipts, and notification email.

PaySplit supports both SMTP and ZeptoMail's HTTPS API. On Render, `EMAIL_TRANSPORT=auto` prefers HTTPS because some cloud platforms block outbound SMTP ports or connections time out. Other environments can use SMTP directly. A 5-second SMTP timeout prevents a blocked port from hanging a registration request indefinitely.

The trade-off is that email is an external deliverability problem. The sender domain must be verified and configured correctly, secrets must be present in the host environment, users can have aggressive spam filtering, and providers impose quotas. Resend remains available as an optional fallback.

## Hosting and deployment

### Render

Render was selected as the reference host because it can run a long-lived Python process, serve the static frontend and API from one origin, inject secrets through environment variables, provide HTTPS, and connect directly to a GitHub branch for deployment. The start command is simply `python3 backend/app/main.py`, and the health endpoint is `/api/health`.

For durable data, the service needs a persistent disk, for example `/var/data`, with `PAYSplit_DB=/var/data/paysplit.sqlite3`. The free plan cannot attach a disk, so it is demo-only and data may reset after a restart, redeploy, or idle spin-down. Railway with a volume or a small VM with durable block storage are suitable alternatives.

Vercel was not selected because this application depends on a long-running background worker and a local SQLite file. Serverless request execution does not provide the durable local filesystem or persistent worker model that this architecture needs.

The trade-off is that Render's free tier is not a durable production host for this design. A stable submission should use a paid disk or another persistent host, and a production service should add database backups, monitoring, and a migration plan.

## Testing and development tools

### Python `unittest` and mocks

The backend suite uses `unittest`, `unittest.mock`, and temporary SQLite databases. This tests real routing, SQL, migrations, authorization, and business logic while controlling provider responses for repeatable runs. Coverage includes registration and duplicate emails, confirmation links, sessions, email failures, KYC decisions, salary reconciliation, split rounding, concurrent runs, payouts, refunds, ledger balance, notifications, exports, and administrator authorization.

The trade-off is that mocked provider tests prove integration behavior, not that every live sandbox account is correctly provisioned. The README therefore includes manual smoke tests for health, registration, KYC, salary, payouts, exports, and admin access.

### Git, GitHub, and environment variables

Git and GitHub provide version control and the Render deployment source. Secrets are supplied through environment variables rather than committed source files. `backend/.env` is ignored by Git for local development, and deployment secrets are entered in the hosting dashboard.

The trade-off is that environment configuration must be kept in sync between local, Render, and any other host. The README documents the required variables and the health endpoint reports whether key providers are configured without exposing secret values.

## Production evolution

The current choices are intentionally appropriate for a correct sandbox assessment and a single-service demo deployment. Before handling real users or money, the main changes would be:

1. Move SQLite to PostgreSQL or another managed relational database with backups and point-in-time recovery.
2. Run the API and scheduled worker as separate supervised processes, with a durable job queue for retries and reconciliation.
3. Use provider production credentials, signed webhooks, replay protection, and monitored reconciliation for every payment and payout.
4. Add structured logging, metrics, alerting, error tracking, backup restoration drills, and an audit-retention policy.
5. Harden authentication with security monitoring, stronger abuse protection, and an independent security review.
6. Complete production KYC approval and data-protection review for the selected provider and operating region.

The core design keeps those migrations practical because provider calls, business services, persistence, and the frontend are separated rather than tightly coupled.
