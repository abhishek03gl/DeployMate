# Stage 14 production cutover

Use this runbook only after approval to change production. A draft PR is a
review artifact. The checked-in Vercel configuration disables automatic Git
deployments and proxies API requests only for the canonical production hostname.
Keep that hold in place for this cutover.

## Hosting prerequisites

The account review found that `deploymate-api` is a Render Free web service
tracking `main` with auto-deploy on commit. `deploymate-db` is Render Free
PostgreSQL 18. The Vercel project is on Hobby and the deployment hold uses
repository Git and routing controls. Free Render web services have no shell,
one-off jobs, or pre-deploy
commands. Free PostgreSQL has no managed backup or point-in-time recovery. Its
current expiry is January 24, 2027 at 09:52 UTC. Recheck availability and retention
before scheduling the release. Use the authorized workstation procedure below
for migration, backup, and owner enrollment. An unavailable database, an
unverified backup, or a workstation without approved database access blocks
cutover. [Render Free limitations](https://render.com/docs/free), [Render backups](https://render.com/docs/postgresql-backups)

## 1. Hold deployments and prepare credentials

1. In the approved release window and **before merging**, turn Render Auto-Deploy
   off for `deploymate-api`. Check its Events tab for any queued deployment.
   Confirm that the Vercel project has no external deployment workflow or queued
   production build. Keep the repository's Git deployment hold enabled. Avoid
   using a merge to start either rollout. [Render deploy controls](https://render.com/docs/deploys), [Vercel Git deployment controls](https://vercel.com/docs/project-configuration/git-configuration)
2. Use the Render database's Network settings to restrict external access to the
   approved operator workstation's public IP during the window. The review found
   an unrestricted external rule. Retain only approved access after cutover.
   Do not proceed if workstation TLS and network access cannot be verified.
3. Generate an independent random `AUTH_RATE_LIMIT_KEY` in a password manager
   using at least 32 random bytes. Generate a separate random 43–64 character
   URL-safe invitation code when you are ready to enroll the owner. Generate and
   enter these in private. Do not put them in shell arguments, commit messages,
   recordings, or deployment logs.
4. For the Render service, retain the intended `DATABASE_URL` and optional
   `GITHUB_TOKEN`. Set `AUTH_APP_ORIGIN` to the canonical Vercel HTTPS origin,
   `AUTH_COOKIE_SECURE` to true, and set `AUTH_RATE_LIMIT_KEY` and
   `MONITOR_ALLOWED_HOSTS`. Choose the save-only option so settings do not start a
   deploy. Review each legacy monitor and configure comma-separated exact public
   DNS hostnames with no schemes, paths, ports, or wildcards. Unapproved monitor
   records and history stay intact. The application uses relative `/api` paths
   and needs no Vercel authentication secret or production `VITE_API_URL`.

## 2. Back up and test the migration

1. Use PostgreSQL 18 client tools on the approved workstation. Prepare private
   libpq service entries named `deploymate-production` and
   `deploymate-restore`, with credentials in a protected password file. The
   production service must use the authorized Render external endpoint and
   certificate verification. The restore service must point to a separate,
   empty PostgreSQL 18 database. Inspect both targets before running commands.
   Set `DEPLOYMATE_BACKUP_FILE` to a file in restricted, encrypted storage.
2. Pause writes through the public app and any API writers before taking the
   release backup. Run the following. Retain the backup and record the restore
   result. Any failed command stops the release.

   ```bash
   pg_dump --dbname="service=deploymate-production" --format=custom --no-owner --no-privileges --file="$DEPLOYMATE_BACKUP_FILE"
   pg_restore --list "$DEPLOYMATE_BACKUP_FILE"
   pg_restore --dbname="service=deploymate-restore" --no-owner --no-privileges --exit-on-error "$DEPLOYMATE_BACKUP_FILE"
   ```

3. In a private shell on the workstation, use the approved release checkout and
   install `backend/requirements.txt`. Point `DATABASE_URL` at the **restored
   copy** and run:

   ```bash
   cd backend
   python -m alembic upgrade head
   python -m alembic current
   ```

4. Confirm `0002_auth (head)`. Compare counts and relationships for deployments,
   deployment analyses, monitors and history, logs, alerts, and GitHub workflow
   records between the backup and the migrated copy. Leave the production
   database untouched until the rehearsal passes. Legacy schema drift is a
   stop condition. Do not use `alembic stamp` to clear it.

## 3. Migrate production

1. Switch the private workstation process to the approved production database.
   Use the external endpoint with the `postgresql+pg8000` driver and set
   `DATABASE_SSL_VERIFY=true` in that process. Use a trusted CA chain and omit
   libpq-only query options from the SQLAlchemy URL. Keep the connection value
   out of command history and output. Verify the production target privately.
2. From the approved release's `backend/` directory, run:

   ```bash
   python -m alembic upgrade head
   python -m alembic current
   ```

   Confirm `0002_auth (head)` and that the legacy record counts still agree with
   the backup. The service checks the migration at startup and refuses an
   unmigrated or incomplete schema.
## 4. Deploy and verify

1. Once separately approved to merge, keep both deployment holds active while
   merging the reviewed PR. Wait for CI on the resulting commit. In Render,
   manually deploy that **specific commit** and wait for it to become live.
2. Verify Render's public `GET /api/health` and confirm that anonymous requests
   to the direct Render dashboard, deployments, monitors, logs, alerts, and
   GitHub workflow feeds return `401`. Confirm that the schema and API docs are
   unavailable. If a private data request unexpectedly succeeds, stop cutover.
3. Deploy the same commit to Vercel manually using the existing linked
   `deploymate` project and its configured root under `frontend/`. For the CLI
   workflow, verify the selected existing project and scope, then run
   `vercel deploy --prod` after the Render checks pass. The intended result is
   the canonical production alias on that commit. Do not link or create a new
   project as part of the release.
4. After both deployments are ready, run `python -m auth_admin issue-invitation`
   interactively from the same approved workstation and release directory.
   Enter the approved owner's email and paste the code into the hidden prompt.
   Transfer it privately to the owner for redemption within 30 minutes. Confirm
   that an invalid invitation is rejected and a second owner cannot register.
5. Test sign-in on the canonical alias. Confirm that
   the cookie is host-only, Secure, HttpOnly, and scoped to the production alias.
   Reload and confirm session restoration and private data visibility. From a
   clean anonymous browser, repeat the same private reads and confirm `401`
   and `Cache-Control: no-store`. Check that an alternate deployment hostname
   has no Render rewrite and cannot serve private data.
6. Verify an approved monitor and confirm an unapproved legacy monitor is
   blocked without altering its history. Check polling and connection recovery,
   then test sign-out and verify the old session is rejected. Do not induce a
   production outage to test recovery. Resume approved writes after validation.
   Keep automatic deployment holds until separately approved.

## 5. Rollback and owner recovery

- Stop the rollout on an unexpected authorization, proxy caching, or migration
  result. Keep the private API closed or use an already verified
  authentication-capable release. **Never send traffic to the legacy
  unauthenticated backend.** Keep the additive tables in place and do not use
  destructive downgrade commands.
- If the frontend fails while the backend is protected, leave the protected
  backend in place and point the frontend to a verified auth-capable build or a
  maintenance state. Do not restore an authenticated snapshot to a live,
  publicly reachable service.
- For suspected session compromise, use `python -m auth_admin revoke-owner-sessions`.
  If the owner loses access, use `python -m auth_admin reset-owner-password` in
  a private terminal. Both actions revoke every owner session.
- If database recovery is required, restore the verified backup into a separate
  isolated database and reconcile any writes made after the backup. Verify the
  protected application against it before any separately approved traffic switch.
