# Security policy

## Report a vulnerability

Open the [repository's Security page](https://github.com/BigDaddyAman/pg-r2-backup/security) and select **Report a vulnerability**. If the button is missing, open a public issue asking for a private contact address. Keep vulnerability details private.

Include the affected version or commit, how you run the backup, the impact, and steps to reproduce with sample data. Remove database URLs, keys, passwords, and signed download links from logs and screenshots. Keep database dumps and `.env` files out of reports.

## If a credential leaks

Revoke exposed storage keys or change the database password immediately. Update the affected deployments, review recent access and deletion logs where available, and confirm that a new backup succeeds.

If `BACKUP_PASSWORD` leaks, set a new password for future backups. Existing archives still use the old password. Restrict access to those archives and keep the old password in a secure password manager until the last archive that needs it expires.

## Connect to PostgreSQL

Use a dedicated database role with enough access to read every table and sequence you intend to back up. Keep PostgreSQL and its client tools up to date.

- On **Railway**, use the private `DATABASE_URL` with `USE_PUBLIC_URL=false` when the worker can reach the database over the private network.
- For **self-hosted PostgreSQL**, keep port `5432` behind a firewall. For remote access, use a VPN, an SSH tunnel, or Cloudflare Tunnel with Access.
- For **public endpoints**, restrict incoming connections to trusted addresses where possible. Set `sslmode=verify-full` in the connection URL and configure the trusted root certificate as your provider directs. This verifies the server certificate and hostname. PostgreSQL's default `prefer` mode can fall back to an unencrypted connection. See [PostgreSQL TLS verification](https://www.postgresql.org/docs/18/libpq-ssl.html).

`USE_PUBLIC_URL=true` selects `DATABASE_PUBLIC_URL`. The URL and PostgreSQL client settings determine how the connection uses TLS.

## Protect storage and credentials

Store secrets in your deployment's environment variables. For local use, restrict access to `.env` and keep it out of Git. Exported variables take precedence over `.env`, including empty values. Check for conflicting settings when switching between production and testing.

Use an HTTPS `R2_ENDPOINT` and a private bucket. For Cloudflare R2, scope an **Object Read & Write** token to the backup bucket. The worker needs to list and inspect objects, upload backups, and delete older managed backups. See [R2 token permissions](https://developers.cloudflare.com/r2/api/tokens/).

**Use a separate bucket and credentials for testing.** A test run that shares the production bucket and matching prefixes can delete production backups during retention. A separate Git branch alone provides no storage isolation.

## Protect local files and archives

Set a strong, unique `BACKUP_PASSWORD` to encrypt the archive with 7z before upload. Store the password separately from your backups. With an empty or unset password, the worker creates a gzip file that anyone with access can decompress.

The worker writes an **unencrypted dump** to `backups/` under its working directory, even when you set `BACKUP_PASSWORD`. Restrict access to this directory and check it for leftover dumps after an interrupted run. If you upgraded from an earlier version, also check the working directory for old dumps and archives. The worker leaves those files in place.

In Docker, mount persistent storage at `/app/backups` if you want to keep local archives across deployments. Grant the container user (UID and GID `10001`) permission to read, create, rename and delete files there.

| Setting | What stays on disk |
| --- | --- |
| `KEEP_LOCAL_BACKUP=false` (default) | The worker removes the local archive after a verified upload. If an upload fails, it adds `.failed` to the archive name and keeps the latest `MAX_FAILED_BACKUPS` archives per filename prefix (default 3). |
| `MAX_FAILED_BACKUPS=0` | The worker keeps all failed uploads under their original names. |
| `KEEP_LOCAL_BACKUP=true` | The worker keeps every completed archive and skips local pruning. |

## Test recovery

With `VALIDATE_LOCAL_BACKUP=true` (the default), the worker rejects empty dumps and checks gzip or encrypted 7z integrity before upload. For custom and tar dumps, `pg_restore --list` reads the archive catalog without connecting to a database. For plain SQL, the worker checks only that the dump contains data. These checks cannot confirm that every record will restore.

The worker checks the uploaded size and compares the SHA-256 value in object metadata with the local checksum. To check the stored file independently, calculate the SHA-256 of the downloaded archive before extracting it and compare it with the original backup log.

Periodically download a recent backup, decrypt or decompress it, and restore it into an isolated test database. Use `pg_restore` for custom and tar archives or `psql` for plain SQL. Check that expected tables and recent records are present.

## Keep automated tests isolated

The [PostgreSQL integration workflow](.github/workflows/postgres-integration.yml) uses a temporary PostgreSQL service on a GitHub-hosted runner. It restores synthetic records into fresh databases and compares the results. The job has read-only access to repository contents, uses dummy credentials and uploads no database artifacts.

Keep production credentials, customer data and real database dumps out of automated tests, logs and artifacts. The integration workflow needs no Railway or R2 secrets.
