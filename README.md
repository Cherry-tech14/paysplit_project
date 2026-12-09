# PaySplit

PaySplit is a salary allocation MVP with a Python backend and a plain HTML, CSS, and JavaScript frontend. It includes account registration, split rules, simulated pay-ins, demo identity-verification gating, and a transaction ledger.

## Run locally

Requires Python 3.10 or newer. The backend uses only the Python standard library.

```sh
python3 server.py
```

Open `http://localhost:3000`, create an account with a password of at least 10 characters, and add rules. Use **Simulate pay-in** to fund the collection balance, complete demo verification in Settings, then run a split with a pay-cycle reference. Data is stored in `data/paysplit.sqlite3`. Set `PORT` or `PAYSplit_DB` to change the port or database path.

## Architecture

- `server.py` serves the static frontend and JSON API using Python's standard-library HTTP server and SQLite.
- Passwords are hashed with `scrypt`; bearer tokens are stored as SHA-256 hashes. User-specific foreign keys and scoped queries isolate accounts.
- Pay-in references and split cycles have database uniqueness constraints. Split creation and allocation entries are committed in one SQLite transaction. Currency is rounded to two decimal places.
- `public/` contains the browser-native HTML, CSS, and JavaScript interface.

## Integration and deployment status

The app is in **demo mode**. Simulated pay-ins and demo KYC help exercise the workflow; no real sandbox integrations are configured. Completing the assessment still requires provider-backed authentication, KYC with liveness, virtual collection accounts, outbound test transfers, email notifications, deployment, and a demo video. Those need sandbox accounts and secrets, which are not available in this workspace. Do not use this demo to handle real funds or identity data.

Before public deployment, use a production WSGI/ASGI server, HTTPS, secure cookie-based sessions with CSRF protection, managed database and secret storage, payment provider webhooks, durable split jobs, and a real KYC/email provider. Never commit provider credentials.

## Tool choices

Python was chosen for the backend and SQLite for local transactional persistence, with plain HTML/CSS/JavaScript for the frontend. This keeps the project runnable without paid services or third-party packages while preserving a straightforward path to provider integrations.
