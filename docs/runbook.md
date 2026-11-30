# Reaper's Journal - Operations Runbook

## 1. Deployment & Updates (Portainer / Docker Compose)
- **Stack**: Docker Compose (Postgres 16, FastAPI backend, Vite React frontend served by Nginx, Python Worker).
- **Environment**: Ensure `.env` (or Portainer stack env) sets `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `JWT_SECRET`, `TWELVEDATA_API_KEY`, `PRICE_REFRESH_SECS`, `PUBLIC_PORT`, and `TZ=Asia/Kolkata`.
- **Startup**: The backend automatically runs `app.migrate.run_migrations()` on boot. Never edit already-applied `.sql` files; add a new numbered migration instead.
- **Nginx Build**: `nginx/Dockerfile` builds the frontend with `npm ci && npm run build`. Always commit an up-to-date `frontend/package-lock.json` after dependency changes.

## 2. Admin & Account Management
- **First User**: The first account registered automatically receives the `admin` role.
- **System Config UI**: Admins can toggle `maintenance_mode` and `allow_registration` dynamically via **Settings > System** (changes take effect immediately).
- **User Deletion**: Admin deletion permanently wipes the user's trades, strategies, and physical image files from `/app/uploads` after password confirmation.

## 3. Backup, Restore & Broker Vault
- **Automated**: The worker prunes `app_logs` older than 30 days and writes a daily ZIP backup for the admin account to `/app/backups` (retaining the latest 7).
- **Manual Export**: Users can download full JSON + Attachments backups (including `user_preferences`) or the **Ultimate Analytics & Data Science ZIP** from **Settings > Backup/Export**.
- **Restore Safety**: Uploading a backup ZIP overwrites the user's current journal data after password confirmation, remapping strategy, rule, trade, preference, and attachment IDs safely.
- **Encrypted Broker Passwords**: Per-strategy broker passwords are encrypted at rest with `VAULT_SECRET` (or `JWT_SECRET` by default). Keep a secure copy of your `JWT_SECRET` alongside your backups if migrating servers.

## 4. Price & News Worker
- **Polling**: The worker polls TwelveData every `PRICE_REFRESH_SECS` strictly for symbols with currently open trades, and fetches ForexFactory calendar events daily with a 10s request timeout.
- **Resilience**: Each job runs in isolation; timeouts or 429 rate limits are logged to `app_logs` without crashing the worker loop.

## 5. Testing
- **Isolated Postgres Suite**: Tests run strictly against a disposable `tmpfs` Postgres container (`reapers_test`) and refuse to execute against a live database:
  ```bash
  docker compose --profile test run --rm tests
  docker compose --profile test down
  ```
