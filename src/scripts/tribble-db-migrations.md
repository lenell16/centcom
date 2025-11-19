# Tribble Database Migration Tool

A comprehensive, production-ready tool for migrating PostgreSQL schemas from a test database to a local development database. Features intelligent parallelization, resume capability, comprehensive logging, and robust error handling.

## Table of Contents

- [Overview](#overview)
- [Features](#features)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Architecture](#architecture)
- [How It Works](#how-it-works)
- [Usage](#usage)
- [CLI Options](#cli-options)
- [File Structure](#file-structure)
- [Logging and Monitoring](#logging-and-monitoring)
- [Resume Capability](#resume-capability)
- [Troubleshooting](#troubleshooting)
- [Best Practices](#best-practices)

## Overview

The Tribble Database Migration Tool automates the complex process of synchronizing your local development database with schemas from a remote test database. It handles:

- **Schema Discovery**: Automatically discovers client schemas (`c*`), `tribble`, and `evals` schemas
- **Parallel Processing**: Intelligently parallelizes backups and restores based on schema size
- **Resume Support**: Can resume interrupted migrations from checkpoints
- **Comprehensive Logging**: JSON-structured logs with human-readable summaries
- **Safety Features**: Backs up local database before migration, validates connections

## Features

### 🚀 Performance Optimizations

- **Intelligent Parallelization**: Small schemas (< 200MB) are backed up in parallel (up to 4 concurrent operations)
- **Format Selection**: Automatically chooses between custom format (small schemas) and directory format (large schemas) for optimal performance
- **Parallel Restores**: Small schemas (< 100MB) can be restored concurrently (conservative: max 2 at a time)
- **Sequential Large Schemas**: Very large schemas (> 1GB) are processed sequentially to avoid resource exhaustion

### 🔄 Reliability Features

- **Resume Capability**: Interrupted migrations can be resumed from the last checkpoint
- **Progress Tracking**: Real-time progress snapshots written to JSON files
- **Operation Logging**: Every operation is logged with timestamps, durations, and status
- **Error Recovery**: Detailed error messages with suggestions for recovery

### 📊 Monitoring and Reporting

- **Human-Readable Summaries**: Markdown reports with migration statistics
- **Progress Snapshots**: JSON files tracking current migration state
- **Operation Logs**: Structured JSON logs for programmatic analysis
- **Inspect Mode**: Preview schema sizes and table counts before migration

### 🛡️ Safety Features

- **Local Backup**: Creates a full backup of your local database before migration
- **Connection Validation**: Tests both local and remote database connections before proceeding
- **Dry Run Mode**: Preview what would happen without making changes
- **Schema Filtering**: Migrate specific schemas or use pattern matching

## Prerequisites

### Required Software

1. **PostgreSQL Client Tools** (pg_dump, psql, pg_restore)
   ```bash
   brew install postgresql@14
   # Or ensure PostgreSQL tools are in your PATH
   ```

2. **Python 3.10+** with `uv` package manager
   ```bash
   # Install uv if not already installed
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

3. **Azure CLI** (for accessing KeyVault)
   ```bash
   brew install azure-cli
   az login
   ```

4. **Local PostgreSQL Instance**
   - Running on `localhost:5432` (default)
   - User `tribbledev` with appropriate permissions
   - Database `postgres` (or as specified)

### Required Access

- **Azure KeyVault Access**: Read access to `KV-tribble-test` (or specified KeyVault)
- **Test Database Access**: Network access to the remote PostgreSQL database
- **Local Database Access**: Ability to create schemas, extensions, and roles

## Installation

The script uses PEP 723 inline script dependencies. No separate installation needed—just run with `uv`:

```bash
# From the scripts directory
uv run tribble-db-migration-parallel.py --help
```

The script will automatically install `typer[all]>=0.9.0` on first run.

## Architecture

### High-Level Flow

```
┌─────────────────────────────────────────────────────────────┐
│                    Migration Workflow                       │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
         ┌────────────────────────────────────┐
         │  1. Prerequisites Check            │
         │     - PostgreSQL tools installed   │
         │     - Podman container (optional)  │
         │     - Database connections          │
         └────────────────────────────────────┘
                              │
                              ▼
         ┌────────────────────────────────────┐
         │  2. Local Database Backup           │
         │     (unless --skip-local-backup)   │
         └────────────────────────────────────┘
                              │
                              ▼
         ┌────────────────────────────────────┐
         │  3. Database Setup                 │
         │     - Create extensions            │
         │     - Create roles                │
         └────────────────────────────────────┘
                              │
                              ▼
         ┌────────────────────────────────────┐
         │  4. Public Schema Migration        │
         │     (schema-only, no data)         │
         └────────────────────────────────────┘
                              │
                              ▼
         ┌────────────────────────────────────┐
         │  5. Schema Analysis                 │
         │     - Categorize by size           │
         │     - Determine optimal format     │
         └────────────────────────────────────┘
                              │
                              ▼
         ┌────────────────────────────────────┐
         │  6. Backup Phase                   │
         │     - Small: Parallel (4 workers)  │
         │     - Medium: Parallel (2 workers)  │
         │     - Large: Sequential            │
         └────────────────────────────────────┘
                              │
                              ▼
         ┌────────────────────────────────────┐
         │  7. Restore Phase                  │
         │     - Small: Parallel (2 workers)  │
         │     - Others: Sequential           │
         └────────────────────────────────────┘
                              │
                              ▼
         ┌────────────────────────────────────┐
         │  8. Generate Reports               │
         │     - Progress snapshot             │
         │     - Human-readable summary       │
         └────────────────────────────────────┘
```

### Schema Categorization

The tool analyzes each schema and categorizes it:

- **Small Schemas** (< 200MB): Processed in parallel with up to 4 concurrent workers
- **Medium Schemas** (200MB - 1GB): Processed in parallel with fewer workers (2) or sequentially
- **Large Schemas** (> 1GB): Processed sequentially to avoid resource exhaustion

### Backup Format Selection

- **Custom Format** (`-Fc`): Used for small schemas (< 100MB)
  - Single compressed file
  - Faster for small schemas
  - Simpler to manage

- **Directory Format** (`-Fd`): Used for larger schemas (≥ 100MB)
  - Multiple files in a directory
  - Enables parallel restore with `pg_restore -j`
  - Better for large schemas with many tables

## How It Works

### 1. Prerequisites Check

The script verifies:
- PostgreSQL client tools are installed (`psql`, `pg_dump`, `pg_restore`)
- Azure CLI is available (if using KeyVault)
- Podman container is running (if `--check-podman` is set)
- Database connections are accessible

### 2. Schema Discovery

Queries the remote database for schemas matching:
- Client schemas: `c*` (e.g., `c0001`, `c0002`)
- System schemas: `tribble`, `evals`
- Excludes: `public`, `pg_catalog`, `information_schema`, `cron`, `*_integration`

### 3. Schema Analysis

For each schema, the tool:
1. Queries table counts and sizes
2. Calculates total schema size
3. Categorizes as small/medium/large
4. Determines optimal backup format

### 4. Backup Phase

**Small Schemas** (parallel):
```python
ThreadPoolExecutor(max_workers=4)
  → backup_schema_wrapper() for each schema
    → Uses custom or directory format based on size
```

**Medium Schemas** (limited parallel):
```python
ThreadPoolExecutor(max_workers=2)
  → Similar to small schemas but fewer workers
```

**Large Schemas** (sequential):
```python
for schema in large_schemas:
  → backup_schema_wrapper()  # One at a time
```

### 5. Restore Phase

**Small Schemas** (< 100MB, parallel):
```python
ThreadPoolExecutor(max_workers=2)  # Conservative
  → restore_schema_wrapper() for each schema
```

**All Other Schemas** (sequential):
```python
for schema in remaining_schemas:
  → restore_schema_wrapper()
    → Uses pg_restore with appropriate options
```

### 6. Logging and Progress Tracking

Throughout the process:
- **JSON Logs**: Every operation logged to `migration.log`
- **Progress Snapshots**: Current state written to `progress.json`
- **Human Summary**: Markdown report in `migration_summary.md`

## Usage

### Basic Usage

Migrate all client schemas:
```bash
uv run tribble-db-migration-parallel.py
```

### Common Use Cases

**Test connections only:**
```bash
uv run tribble-db-migration-parallel.py --test-connections
```

**Preview what would happen (dry run):**
```bash
uv run tribble-db-migration-parallel.py --dry-run
```

**Inspect schema sizes before migrating:**
```bash
uv run tribble-db-migration-parallel.py --inspect
```

**Migrate specific schemas:**
```bash
uv run tribble-db-migration-parallel.py --schema c0001 --schema c0002
```

**Migrate schemas matching a pattern:**
```bash
# Glob pattern
uv run tribble-db-migration-parallel.py --schema-pattern "c000[1-5]"

# Regex pattern
uv run tribble-db-migration-parallel.py --schema-pattern "^c000.*"
```

**Resume interrupted migration:**
```bash
# Resume from last run
uv run tribble-db-migration-parallel.py --resume

# Resume from specific run
uv run tribble-db-migration-parallel.py --resume-from run_20240101_120000
```

**Skip local backup (faster, less safe):**
```bash
uv run tribble-db-migration-parallel.py --skip-local-backup
```

**Custom database configuration:**
```bash
uv run tribble-db-migration-parallel.py \
  --host localhost \
  --port 5432 \
  --dbname mydb \
  --user myuser \
  --keyvault my-keyvault
```

## CLI Options

### Connection Options

| Option | Default | Description |
|--------|---------|-------------|
| `--keyvault`, `-k` | `KV-tribble-test` | Azure KeyVault name containing database credentials |
| `--host` | `localhost` | Local PostgreSQL host |
| `--port`, `-p` | `5432` | Local PostgreSQL port |
| `--dbname`, `-d` | `postgres` | Local PostgreSQL database name |
| `--user`, `-u` | `tribbledev` | Local PostgreSQL username |
| `--container`, `-c` | `ds9-postgres` | Podman container name (if using Podman) |

### Schema Selection

| Option | Description |
|--------|-------------|
| `--schema`, `-s` | Migrate specific schema(s) (can be used multiple times) |
| `--schema-pattern` | Pattern to match schemas (glob or regex, e.g., `c000[1-5]` or `^c000.*`) |

### Behavior Options

| Option | Description |
|--------|-------------|
| `--backup-dir`, `-b` | Directory to store backups (default: `~/tribble_db_backups`) |
| `--skip-local-backup` | Skip backing up local database before migration |
| `--dry-run` | Show what would happen without making changes |
| `--test-connections` | Only test database connections and exit |
| `--inspect` | Show detailed information about schemas (table counts, sizes) |
| `--resume` | Resume from the last incomplete migration run |
| `--resume-from` | Resume from a specific run directory (`run_YYYYMMDD_HHMMSS`) |
| `--check-podman` | Check if Podman container is running (default: assume normal PostgreSQL) |

### Examples

```bash
# Full migration with all defaults
uv run tribble-db-migration-parallel.py

# Migrate only specific schemas
uv run tribble-db-migration-parallel.py -s c0001 -s c0002

# Dry run to see what would happen
uv run tribble-db-migration-parallel.py --dry-run --inspect

# Resume interrupted migration
uv run tribble-db-migration-parallel.py --resume

# Custom backup location
uv run tribble-db-migration-parallel.py --backup-dir ~/my_backups
```

## File Structure

Each migration run creates a timestamped directory:

```
~/tribble_db_backups/
└── run_20240101_120000/
    ├── migration.log              # JSON log of all operations
    ├── progress.json              # Current migration state snapshot
    ├── migration_summary.md        # Human-readable markdown summary
    ├── migration_summary.txt       # Legacy text summary
    ├── local/
    │   └── postgres_backup.dump   # Local database backup
    └── remote/
        ├── public_schema.sql       # Public schema (schema-only)
        ├── c0001_backup.dump      # Custom format backup (small schemas)
        ├── c0002_dir/              # Directory format backup (large schemas)
        │   ├── toc.dat
        │   ├── 0001_schema.dat
        │   └── ...
        └── ...
```

### Log File Format

`migration.log` is a JSON file with this structure:

```json
{
  "run_id": "run_20240101_120000",
  "started_at": "2024-01-01T12:00:00",
  "run_dir": "/path/to/run_20240101_120000",
  "run_metadata": {
    "config": { ... },
    "prereqs": { ... },
    "cli_options": { ... }
  },
  "entries": [
    {
      "timestamp": "2024-01-01T12:00:05",
      "operation": "backup_schema",
      "step": "backup_remote",
      "status": "completed",
      "schema": "c0001",
      "file_path": "remote/c0001_backup.dump",
      "file_size_bytes": 1048576,
      "duration_seconds": 12.5,
      "metadata": {
        "format": "custom",
        "duration_seconds": 12.5
      }
    },
    ...
  ]
}
```

### Progress Snapshot Format

`progress.json` contains current migration state:

```json
{
  "run": {
    "run_id": "run_20240101_120000",
    "started_at": "2024-01-01T12:00:00",
    "last_updated": "2024-01-01T12:30:00"
  },
  "config": { ... },
  "schemas": {
    "c0001": {
      "structure": {
        "backup": { "status": "completed" },
        "restore": { "status": "completed" }
      },
      "tables": {
        "users": {
          "backup": { "status": "completed" },
          "restore": { "status": "completed" }
        }
      },
      "counts": {
        "tables_total": 10,
        "backup_completed": 10,
        "restore_completed": 10,
        "failures": 0
      }
    }
  },
  "totals": {
    "schemas": 5,
    "tables": 50,
    "backup_completed": 50,
    "restore_completed": 45,
    "failures": 0
  }
}
```

## Logging and Monitoring

### Real-Time Monitoring

The script provides real-time output:
- ✓ Green checkmarks for successful operations
- ✗ Red X marks for failures
- ⚠ Yellow warnings for non-critical issues
- Progress updates as schemas are processed

### Log Files

**migration.log** (JSON):
- Machine-readable log of all operations
- Includes timestamps, durations, file paths, errors
- Suitable for programmatic analysis

**migration_summary.md** (Markdown):
- Human-readable summary report
- Includes configuration, prerequisites, per-schema breakdown
- Updated throughout migration

**progress.json** (JSON):
- Current migration state snapshot
- Useful for checking progress without reading full log
- Updated periodically during migration

### Reading Logs

```bash
# View human-readable summary
cat ~/tribble_db_backups/run_20240101_120000/migration_summary.md

# Parse JSON log with jq
cat ~/tribble_db_backups/run_20240101_120000/migration.log | jq '.entries[] | select(.status=="failed")'

# Check progress snapshot
cat ~/tribble_db_backups/run_20240101_120000/progress.json | jq '.totals'
```

## Resume Capability

### How Resume Works

The tool tracks completed operations in the log file. When resuming:

1. **Reads existing log**: Parses `migration.log` to find completed operations
2. **Reconstructs state**: Builds a map of what's already done
3. **Skips completed**: Automatically skips schemas that were already backed up/restored
4. **Continues from checkpoint**: Resumes from where it left off

### When to Use Resume

- Migration was interrupted (Ctrl+C, network failure, etc.)
- Partial migration completed but some schemas failed
- Want to retry failed schemas without starting over

### Resume Examples

```bash
# Resume from last run
uv run tribble-db-migration-parallel.py --resume

# Resume from specific run (if you have multiple runs)
uv run tribble-db-migration-parallel.py --resume-from run_20240101_120000

# Resume with schema filtering (only migrate remaining schemas)
uv run tribble-db-migration-parallel.py --resume --schema-pattern "c000[1-3]"
```

### Resume Limitations

- **Backup phase**: Can resume backup phase if interrupted
- **Restore phase**: Can resume restore phase if interrupted
- **Cannot resume**: Individual table operations (if using table-level granularity in future)
- **Public schema**: Must be completed before resuming client schemas

## Troubleshooting

### Common Issues

#### Connection Errors

**Problem**: Cannot connect to local database
```
✗ Cannot connect to local database
```

**Solutions**:
1. Verify PostgreSQL is running: `psql -h localhost -p 5432 -U tribbledev -d postgres`
2. Check Podman container: `podman ps` (if using Podman)
3. Verify user exists: `psql -U postgres -c "\du"`
4. Check firewall/network settings

**Problem**: Cannot connect to remote database
```
✗ Cannot connect to remote database
```

**Solutions**:
1. Verify Azure login: `az account show`
2. Check KeyVault access: `az keyvault secret show --name DATABASEURL --vault-name KV-tribble-test`
3. Verify network connectivity (IP whitelisting)
4. Test connection manually: `psql "<connection_string>"`

#### Missing Tools

**Problem**: PostgreSQL tools not found
```
⚠️  Missing PostgreSQL tools: pg_dump, psql
```

**Solutions**:
```bash
# macOS
brew install postgresql@14

# Add to PATH (if needed)
export PATH="/opt/homebrew/opt/postgresql@14/bin:$PATH"
```

#### Schema Already Exists

**Problem**: Schema restore fails because schema already exists
```
Error: schema "c0001" already exists
```

**Solutions**:
1. Use `--resume` to skip already-restored schemas
2. Drop schema manually: `psql -c 'DROP SCHEMA c0001 CASCADE;'`
3. Clear all schemas: Run migration without `--resume` (will prompt to drop)

#### Large Schema Timeouts

**Problem**: Very large schemas timeout during restore

**Solutions**:
- The script sets `statement_timeout=3600000` (1 hour) automatically
- If still timing out, restore manually with increased timeout:
  ```bash
  PGOPTIONS="-c statement_timeout=7200000" pg_restore ...
  ```

#### Insufficient Disk Space

**Problem**: Backup fails due to disk space

**Solutions**:
1. Check available space: `df -h ~/tribble_db_backups`
2. Clean old runs: `rm -rf ~/tribble_db_backups/run_*`
3. Use different backup directory: `--backup-dir /path/to/larger/disk`

### Debug Mode

For more verbose output, check the log files:

```bash
# View all operations
cat migration.log | jq '.entries[]'

# View only failures
cat migration.log | jq '.entries[] | select(.status=="failed")'

# View operation durations
cat migration.log | jq '.entries[] | select(.duration_seconds) | {operation, schema, duration_seconds}'
```

## Best Practices

### Before Migration

1. **Check disk space**: Ensure you have at least 2x the database size available
   ```bash
   # Estimate needed space
   uv run tribble-db-migration-parallel.py --inspect
   ```

2. **Test connections**: Verify both databases are accessible
   ```bash
   uv run tribble-db-migration-parallel.py --test-connections
   ```

3. **Dry run first**: Preview what will happen
   ```bash
   uv run tribble-db-migration-parallel.py --dry-run --inspect
   ```

4. **Backup local database**: Don't use `--skip-local-backup` unless you're sure

### During Migration

1. **Monitor progress**: Keep an eye on the output
2. **Don't interrupt**: Let the migration complete (can take hours for large databases)
3. **Use `--resume` if interrupted**: Don't restart from scratch

### After Migration

1. **Verify schemas**: Check that all schemas were migrated
   ```bash
   psql -c "\dn"  # List all schemas
   ```

2. **Check summary**: Review `migration_summary.md` for any issues
3. **Keep backups**: Don't delete backup files until you've verified the migration
4. **Test application**: Verify your application works with migrated data

### Performance Tips

1. **Parallelization**: The tool automatically parallelizes based on schema size—no tuning needed
2. **Large migrations**: For very large databases (> 100GB), consider migrating in batches:
   ```bash
   # Migrate small schemas first
   uv run tribble-db-migration-parallel.py --schema-pattern "c000[1-5]"
   
   # Then migrate larger ones
   uv run tribble-db-migration-parallel.py --schema-pattern "c000[6-9]"
   ```

3. **Network optimization**: Ensure good network connection to remote database
4. **Resource allocation**: Large migrations benefit from more CPU/RAM

### Security Considerations

1. **KeyVault access**: Ensure minimal required permissions
2. **Connection strings**: Never commit connection strings to version control
3. **Local backups**: Backup files contain sensitive data—protect them accordingly
4. **Database users**: Use least-privilege database users

### Maintenance

1. **Clean old backups**: Periodically remove old run directories
   ```bash
   # Keep only last 5 runs
   ls -t ~/tribble_db_backups/run_* | tail -n +6 | xargs rm -rf
   ```

2. **Monitor disk usage**: Backup directory can grow large
3. **Update tool**: Keep PostgreSQL client tools updated

## Advanced Usage

### Custom Configuration

You can modify the script's default configuration:

```python
# Edit these constants in the script:
PARALLEL_BACKUP_THRESHOLD_MB = 200  # Adjust parallelization threshold
PARALLEL_RESTORE_THRESHOLD_MB = 100
MAX_PARALLEL_WORKERS = 4
LARGE_SCHEMA_THRESHOLD_MB = 1000
```

### Integration with CI/CD

The tool can be integrated into CI/CD pipelines:

```bash
#!/bin/bash
set -e

# Run migration
uv run tribble-db-migration-parallel.py \
  --skip-local-backup \
  --schema c0001

# Check for failures
if jq -e '.entries[] | select(.status=="failed")' migration.log > /dev/null; then
  echo "Migration failed!"
  exit 1
fi
```

### Automation Scripts

Example wrapper script:

```bash
#!/bin/bash
# migrate-dev-db.sh

BACKUP_DIR="$HOME/tribble_db_backups"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
LOG_FILE="$BACKUP_DIR/migrate_${TIMESTAMP}.log"

exec > >(tee "$LOG_FILE") 2>&1

echo "Starting migration at $(date)"
uv run tribble-db-migration-parallel.py \
  --backup-dir "$BACKUP_DIR" \
  --schema-pattern "c000[1-5]"

if [ $? -eq 0 ]; then
  echo "Migration completed successfully at $(date)"
else
  echo "Migration failed at $(date)"
  echo "Resume with: --resume-from run_${TIMESTAMP}"
  exit 1
fi
```

## Contributing

When modifying the script:

1. **Update logging**: Ensure all operations are logged
2. **Maintain resume capability**: Test that resume works after changes
3. **Update documentation**: Keep this README in sync with code changes
4. **Test thoroughly**: Test with small and large schemas

## License

Part of the Tribble DS9 codebase. See repository LICENSE file.

## Support

For issues or questions:
1. Check this documentation
2. Review `migration.log` for detailed error messages
3. Check `migration_summary.md` for operation summaries
4. Consult the team for complex issues

