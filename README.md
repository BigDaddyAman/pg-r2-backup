![License](https://img.shields.io/badge/license-MIT-blue.svg)
![Python](https://img.shields.io/badge/python-3.14-blue)
![Storage](https://img.shields.io/badge/storage-S3--compatible-orange)
![Database](https://img.shields.io/badge/database-PostgreSQL-336791)
![Deploy](https://img.shields.io/badge/deploy-Railway-purple)
![Docker](https://img.shields.io/badge/docker-supported-blue)

# Postgres-to-R2 Backup (S3-Compatible)

A lightweight PostgreSQL backup automation tool that creates scheduled backups and securely uploads them to **S3-compatible object storage**
such as **Cloudflare R2, AWS S3, Wasabi, Backblaze B2, or MinIO**.

It is designed to run reliably on **PaaS platforms**, with first-class support for Docker and cron scheduling, while remaining fully portable via a CLI or container.

---

## ✨ Features

- 📦 **Automated Backups** — scheduled daily or hourly PostgreSQL backups  
- 🔐 **Optional Encryption** — gzip compression or 7z encryption with password  
- ☁️ **Cloudflare R2 Integration** — seamless S3-compatible storage support
- 🧹 **Retention Policy** — automatically delete old backups  
- 🔗 **Flexible Database URLs** — supports private and public PostgreSQL connection URLs
- ⚡ **Optimized Performance** — parallel pg_dump and multipart S3 uploads
- 🐳 **Docker Ready** — portable, lightweight container  
- 🚀 **Deployment Templates** — no fork required for normal usage
- 🪣 **S3-Compatible Storage** — works with R2, AWS S3, Wasabi, B2, MinIO
- 💾 **Optional Local Retention** — keep backups locally for CLI, VPS, or NAS usage

---

## 🚀 Deployment on Railway 

1. Click the **Deploy on Railway** button below  
2. Railway will create a new project using the latest version of this repository  
3. Add the required environment variables in the Railway dashboard  
4. (Optional) Configure a cron job for your desired backup schedule

> Railway uses ephemeral storage. Local backup files are deleted by default after upload.

[![Deploy on Railway](https://railway.com/button.svg)](https://railway.com/deploy/postgres-to-r2-backup?referralCode=nIQTyp&utm_medium=integration&utm_source=template&utm_campaign=generic)

---

## 🔧 Environment Variables (S3-Compatible)

```env
# Database
DATABASE_URL=           # Private PostgreSQL URL
DATABASE_PUBLIC_URL=    # Public PostgreSQL URL (optional)
USE_PUBLIC_URL=false    # true = public, false = private

# Backup
RUN_MODE=railway        # railway | cli | daemon
DUMP_FORMAT=dump        # sql | plain | dump | custom | tar
VALIDATE_LOCAL_BACKUP=true
FILENAME_PREFIX=backup
BACKUP_PREFIX=postgres-backups/
MAX_BACKUPS=7
MAX_FAILED_BACKUPS=3
PG_DUMP_TIMEOUT_SECONDS=3600
KEEP_LOCAL_BACKUP=false

# S3-compatible storage
R2_ENDPOINT=
R2_BUCKET_NAME=
R2_ACCESS_KEY=
R2_SECRET_KEY=
S3_REGION=us-east-1

# Compression
BACKUP_PASSWORD=        # Optional: enables encrypted 7z

# Daemon scheduling (RUN_MODE=daemon only)
# BACKUP_TIME uses 24-hour HH:MM format (default: 00:00)
BACKUP_TIME=00:00

TIMEZONE=Asia/Kuala_Lumpur
# Optional timezone (default: UTC)
# Uses valid IANA timezone names supported by pytz
# Examples: Asia/Kuala_Lumpur, Europe/London, America/New_York
```
`BACKUP_PREFIX` isolates backups in a folder within your bucket. `FILENAME_PREFIX` controls the generated backup filename.

Set `PG_DUMP_TIMEOUT_SECONDS` in Railway Variables or your local `.env` to limit how long `pg_dump` can run, including connection time. Use whole seconds above your longest normal dump time. The example allows one hour. Setting it to `0` or leaving it unset disables the limit.

On timeout, the job stops `pg_dump`, removes the partial dump, and skips upload and retention. Railway and CLI runs exit with code 1. Daemon mode waits for the next scheduled run. The limit excludes compression and upload time.

### Local backup validation

By default, the bot rejects empty dumps and runs `pg_restore --list` on custom and tar dumps. This reads the archive catalog locally without connecting to a database or executing SQL. Plain SQL gets only a nonempty file check before compression.

Before uploading, the bot reads the gzip stream or tests the encrypted 7z archive with the configured password and checks the uncompressed size against the dump. If validation fails, the bot removes the local output for that attempt and skips upload and retention. These checks cannot guarantee that a restore will succeed.

The Docker image includes `pg_restore`. For local installs, use the same PostgreSQL client version as `pg_dump`. Validation adds CPU time and disk reads. Set `VALIDATE_LOCAL_BACKUP=false` to skip these extra checks.

Variable names use `R2_*` for historical reasons, but any S3-compatible provider can be used by changing the endpoint and credentials.

For AWS S3 users, ensure `S3_REGION` matches your bucket's region.

---

## ☁️ Supported S3-Compatible Providers

This project uses the **standard AWS S3 API via boto3**, and works with:

- Cloudflare R2 (recommended)
- AWS S3
- Wasabi
- Backblaze B2 (S3 API)
- MinIO (self-hosted)

### Example Endpoints

| Provider | Endpoint Example |
|--------|------------------|
| Cloudflare R2 | `https://<accountid>.r2.cloudflarestorage.com` |
| AWS S3 | `https://s3.amazonaws.com` |
| Wasabi | `https://s3.wasabisys.com` |
| Backblaze B2 | `https://s3.us-west-004.backblazeb2.com` |
| MinIO | `http://localhost:9000` |

---

## ⏰ Railway Cron Jobs

You can configure the backup schedule using **Railway Cron Jobs**:

1. Open your Railway project  
2. Go to **Deployments → Cron**  
3. Add a cron job targeting this service  

### Common Cron Expressions

| Schedule | Cron Expression | Description |
|--------|----------------|------------|
| Hourly | `0 * * * *` | Every hour |
| Daily | `0 0 * * *` | Once per day (UTC midnight) |
| Twice Daily | `0 */12 * * *` | Every 12 hours |
| Weekly | `0 0 * * 0` | Every Sunday |
| Monthly | `0 0 1 * *` | First day of the month |

**Tips**
- All cron times are **UTC**
- Use https://crontab.guru to validate expressions
- Adjust `MAX_BACKUPS` to match your schedule

> If you use Railway Cron Jobs, the service will start once per execution.
> In this setup, the service is expected to run a single backup and exit. Any internal scheduler should not be relied on.
> Ensure the backup process exits cleanly after completion; otherwise, Railway will skip subsequent cron executions.

---

### Railway Cron Mode
For Railway Cron Jobs, configure:

```
RUN_MODE=railway
```
Railway controls when the service starts.

Each execution:

- Runs one backup.
- Uploads the backup to S3-compatible storage.
- Applies the retention policy.
- Exits after completion.
Do not use `RUN_MODE=daemon` with Railway Cron. Daemon mode is intended for a continuously running service.

---

## 🖥️ Running Locally or on Other Platforms

It can run on **any platform** that supports:
- Python 3.11+
- PostgreSQL client tools (`pg_dump` and `pg_restore`)
- Environment variables
- Long-running background processes or cron

> Docker images use **Python 3.14** by default.
> Local execution supports **Python 3.11+**.

### Supported Environments

- Local machine (Linux / macOS / Windows*)
- VPS (Netcup, Hetzner, DigitalOcean, etc.)
- Docker containers
- Other PaaS providers (Heroku, Fly.io, Render, etc.)

> *On Windows, add the PostgreSQL client tools to PATH.*

### Supported Run Modes
pg-r2-backup supports three operating modes:

| Mode | Description |
|------|-------------|
| `railway` | Runs one backup and exits. Designed for Railway Cron. |
| `cli` | Runs one backup and exits. Designed for manual execution. |
| `daemon` | Runs daily according to `BACKUP_TIME` (UTC). |

#### Railway Mode

```
RUN_MODE=railway
```
Use Railway Cron to trigger backups.

#### CLI Mode

```
RUN_MODE=cli
```
Run one backup manually:

```
python main.py
```

#### Daemon Mode

Daemon mode runs continuously and performs backups daily at the configured time.

```env
RUN_MODE=daemon
BACKUP_TIME=00:00
```

By default, scheduling uses **UTC**.

To schedule backups in your local timezone, set the optional `TIMEZONE` environment variable:

```env
RUN_MODE=daemon
BACKUP_TIME=00:00
TIMEZONE=Asia/Kuala_Lumpur
```

This example runs backups daily at **12:00 AM Malaysia time (UTC+8)**.

You can use any valid IANA timezone supported by `pytz`, including:

- `UTC`
- `Asia/Kuala_Lumpur`
- `Asia/Singapore`
- `Asia/Tokyo`
- `Europe/London`
- `America/New_York`
- `Australia/Sydney`

If `TIMEZONE` is omitted, the application automatically uses `UTC`.

**Note:** The timezone setting only affects internal daemon scheduling. External schedulers such as Railway Cron, Linux cron, and Windows Task Scheduler use their own timezone settings.

Backup filenames continue to use UTC timestamps for consistency.

### Local Requirements

- Python 3.11+
- `pg_dump` for backups and `pg_restore` for custom and tar validation
- pip

### Run Manually (Local)

```bash
pip install -r requirements.txt
python main.py
```

### Run with Docker (Optional)

Build and run the image locally:

```bash
docker build -t postgres-to-r2-backup .
docker run --env-file .env postgres-to-r2-backup
```

The image runs as UID and GID `10001`. The default working directory `/app` is writable by that user. If you mount a volume or override the working directory, check that the user can create and delete the lock file and backup files there. Mounting over `/app` hides the application files. The local Python CLI uses your current OS account.

> Ensure the container is allowed to run continuously when not using an external cron scheduler.

> **Scheduling:** Daemon mode uses **UTC by default**, but supports custom timezones through the optional `TIMEZONE` environment variable. For example, set `TIMEZONE=Asia/Kuala_Lumpur` and `BACKUP_TIME=00:00` to schedule daily backups at midnight Malaysia time (UTC+8). External schedulers, such as Railway Cron, use their own timezone settings.

## 🧰 Using the CLI (Global Installation)

This project can also be used as a standalone CLI tool, installable via pip, in addition to running as a Railway or Docker service.

### Install via pip

```bash
pip install pg-r2-backup
```

### Requirements

- Python 3.11+
- `pg_dump` in PATH, plus `pg_restore` for custom and tar validation.

### Quick Start (CLI)

```bash
mkdir backups
cd backups

pg-r2-backup init
```

Edit the new `.env` and fill in the database and storage settings. `init` uses a local `.env.example` if present, otherwise it uses the bundled template. It never overwrites an existing `.env`.

```bash
pg-r2-backup doctor
pg-r2-backup run
```

`doctor` checks local configuration, dependencies and the selected database URL without connecting to PostgreSQL or storage.

**Test recovery periodically.** Download a recent backup, decompress or decrypt it, then restore it to a separate test database. Use `pg_restore` for custom or tar archives and `psql` for plain SQL. Check that the expected tables and recent records are present.

### CLI Commands

```bash
pg-r2-backup run            # Run backup immediately
pg-r2-backup doctor         # Check environment & dependencies
pg-r2-backup config show    # Show current configuration
pg-r2-backup init           # Create .env from a template
pg-r2-backup schedule       # Show scheduling examples
pg-r2-backup --version
```

### Environment variable precedence
Railway, Docker and shell variables take priority, including empty values. The nearest `.env` in the working directory or a parent directory fills in missing variables only.

**Upgrading:** Earlier versions let `.env` override exported variables. If you switch databases by changing folders, unset conflicting shell variables first. Confirm the intended database and bucket before running a backup.

### Local Backup Behavior (CLI)

The bot creates `backups/` in the working directory for temporary dumps, retained archives, and failed uploads. In Docker, mount persistent storage at `/app/backups` with write access for UID 10001. The `backup/` directory contains Python code. Remote object names stay the same.

Existing files in the working directory remain untouched. Update any scripts that collect local archives to look in `backups/`. By default, pg-r2-backup deletes the local backup file after a successful upload.

With `KEEP_LOCAL_BACKUP=false`, failed uploads leave up to `MAX_FAILED_BACKUPS` complete local archives per filename prefix (default 3). Each gets a `.failed` suffix. Remove that suffix before extracting the archive. Cleanup runs on the next failed upload and only removes older matching `.failed` files. Existing unmarked files and remote backups are unaffected. Set `MAX_FAILED_BACKUPS=0` to keep all failed uploads under their original names. Incomplete archives are discarded.

To keep all completed archives locally, including failed uploads, without automatic local pruning:

    KEEP_LOCAL_BACKUP=true

> Not recommended on PaaS platforms (Railway, Fly.io, Render, Heroku, etc.)
> due to ephemeral filesystems.

### Scheduling Backups (CLI)

The CLI does not run a background scheduler. Use your operating system or platform scheduler instead.

**Linux / macOS (cron)**

```bash
0 0 * * * pg-r2-backup run
```

**Windows (Task Scheduler)**

- Program: `pg-r2-backup`
- Arguments: `run`
- Start in: folder containing `.env` (working directory)

**Railway / Docker**

Use the platform's built-in scheduler (recommended).

💡 **Tip**  
Run `pg-r2-backup schedule` at any time to see scheduling examples.

---

## 🛠 Development & Contributions

Fork this repository **only if you plan to**:

- Modify the backup logic
- Add features or integrations
- Submit pull requests
- Run locally for development

---

## For security best practices and deployment recommendations, see [SECURITY.md](SECURITY.md).

## ❓ FAQ

**Why only DATABASE_URL?**  
This matches how most modern platforms expose PostgreSQL credentials.  
Support for separate DB variables may be added if there is demand.

## 📜 License

This project is open source under the **MIT License**.

You are free to use, modify, and distribute it with attribution.
