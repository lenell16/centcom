# /// script
# dependencies = [
#   "typer[all]>=0.9.0",
# ]
# ///
"""
Tribble Database Migration Script

This script automates the process of migrating schemas from a test database to a local development database.
It handles:
1. Creating required extensions in local database
2. Creating necessary database roles
3. Backing up schemas from test database
4. Restoring schemas to local database

Prerequisites:
- PostgreSQL client tools (pg_dump, psql)
- Access to Azure KeyVault for test database credentials
- Local PostgreSQL instance running

Usage with uv:
uv run tribble_db_migration.py [OPTIONS]
"""

import os
import subprocess
import time
import json
import re
import multiprocessing
from datetime import datetime
from contextlib import contextmanager
from typing import List, Optional, Dict, Any
from concurrent.futures import ThreadPoolExecutor, as_completed
import typer

# Create Typer app
app = typer.Typer()

# Configuration
AZURE_KEYVAULT_NAME = "KV-tribble-test"
PODMAN_CONTAINER = "ds9-postgres"
LOCAL_DB_HOST = "localhost"
LOCAL_DB_PORT = 5432
LOCAL_DB_NAME = "postgres"
LOCAL_DB_USER = "tribbledev"
BACKUP_DIR = os.path.expanduser("~/tribble_db_backups")

# Parallelization configuration
PARALLEL_BACKUP_THRESHOLD_MB = 200  # Schemas < 200MB can be backed up in parallel
PARALLEL_RESTORE_THRESHOLD_MB = (
    100  # Schemas < 100MB can be restored in parallel (more conservative)
)
MAX_PARALLEL_WORKERS = 4  # Max concurrent schema operations
LARGE_SCHEMA_THRESHOLD_MB = 1000  # Very large schemas get special handling


def sanitize_connection_string(conn_string: str) -> str:
    """Remove passwords and sensitive tokens from connection strings"""
    if not conn_string:
        return ""
    # Pattern for postgres://user:password@host... or postgresql://...
    pattern = r'(postgres(?:ql)?://[^:]+:)[^@]+(@.*)'
    sanitized = re.sub(pattern, r'\1***\2', conn_string)
    return sanitized


def get_tool_version(tool: str) -> Optional[str]:
    """Get version string for a tool"""
    try:
        if tool == "psql" or tool == "pg_dump" or tool == "pg_restore":
            result = subprocess.run(
                [tool, "--version"],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            version_line = result.stdout.strip().split("\n")[0]
            # Extract version number (e.g., "psql (PostgreSQL) 14.9" -> "14.9")
            match = re.search(r'(\d+\.\d+)', version_line)
            if match:
                return match.group(1)
            return version_line
        elif tool == "az":
            result = subprocess.run(
                ["az", "--version"],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            # Azure CLI returns first line like "azure-cli 2.x.x"
            version_line = result.stdout.strip().split("\n")[0]
            match = re.search(r'(\d+\.\d+\.\d+)', version_line)
            if match:
                return match.group(1)
            return version_line
        elif tool == "podman":
            result = subprocess.run(
                ["podman", "--version"],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            version_line = result.stdout.strip()
            match = re.search(r'(\d+\.\d+\.\d+)', version_line)
            if match:
                return match.group(1)
            return version_line
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    return None


class MigrationLogger:
    """Handles structured JSON logging and summary generation for migrations"""

    def __init__(self, log_file_path: str, run_id: str, run_dir: str):
        self.log_file_path = log_file_path
        self.run_id = run_id
        self.run_dir = run_dir
        self.start_time = datetime.now()
        self.entries: List[Dict[str, Any]] = []
        self.completed_operations: Dict[str, Dict[str, Any]] = {}
        self.run_metadata: Optional[Dict[str, Any]] = None
        
        # Initialize log file with run metadata
        self._init_log_file()

    def _init_log_file(self):
        """Initialize log file with run metadata header"""
        os.makedirs(os.path.dirname(self.log_file_path), exist_ok=True)
        # If a log already exists, do NOT overwrite it (resume-safe)
        try:
            if os.path.exists(self.log_file_path):
                with open(self.log_file_path, "r") as f:
                    existing = json.load(f)
                # Preserve existing run metadata when present
                self.run_id = existing.get("run_id", self.run_id)
                started_at = existing.get("started_at")
                if started_at:
                    try:
                        self.start_time = datetime.fromisoformat(started_at)
                    except Exception:
                        pass
                return
        except (json.JSONDecodeError, FileNotFoundError):
            # Fall through to create a fresh log file if unreadable
            pass

        header = {
            "run_id": self.run_id,
            "started_at": self.start_time.isoformat(),
            "run_dir": self.run_dir,
            "entries": []
        }
        with open(self.log_file_path, "w") as f:
            json.dump(header, f, indent=2)

    def log_operation(
        self,
        operation: str,
        step: str,
        status: str = "in_progress",
        schema: Optional[str] = None,
        table: Optional[str] = None,
        file_path: Optional[str] = None,
        file_size_bytes: Optional[int] = None,
        error: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Log an operation and return the log entry"""
        entry = {
            "timestamp": datetime.now().isoformat(),
            "operation": operation,
            "step": step,
            "status": status,
        }
        
        if schema:
            entry["schema"] = schema
        if table:
            entry["table"] = table
        if file_path:
            entry["file_path"] = file_path
        if file_size_bytes is not None:
            entry["file_size_bytes"] = file_size_bytes
        if error:
            entry["error"] = error
        if metadata:
            entry["metadata"] = metadata
        
        # Calculate duration if this is completion of an operation
        if status == "completed" and operation in self.completed_operations:
            start_entry = self.completed_operations[operation]
            start_time = datetime.fromisoformat(start_entry["timestamp"])
            duration = (datetime.now() - start_time).total_seconds()
            entry["duration_seconds"] = duration
        
        # Append to entries list
        self.entries.append(entry)
        
        # Track in-progress operations for duration calculation
        if status == "in_progress":
            self.completed_operations[operation] = entry
        elif status in ("completed", "failed"):
            self.completed_operations.pop(operation, None)
        
        # Write to file immediately (append mode)
        self._append_to_log(entry)
        
        return entry

    def _append_to_log(self, entry: Dict[str, Any]):
        """Append entry to JSON log file"""
        # Read existing log
        try:
            with open(self.log_file_path, "r") as f:
                log_data = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            log_data = {
                "run_id": self.run_id,
                "started_at": self.start_time.isoformat(),
                "run_dir": self.run_dir,
                "entries": []
            }
        
        # Append new entry
        log_data["entries"].append(entry)
        
        # Write back
        with open(self.log_file_path, "w") as f:
            json.dump(log_data, f, indent=2)

    @contextmanager
    def operation_context(
        self,
        operation: str,
        step: str,
        schema: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ):
        """Context manager for automatically logging operation start/end"""
        self.log_operation(
            operation=operation,
            step=step,
            status="in_progress",
            schema=schema,
            metadata=metadata,
        )
        start_time = time.time()
        
        try:
            yield
            duration = time.time() - start_time
            self.log_operation(
                operation=operation,
                step=step,
                status="completed",
                schema=schema,
                metadata={**(metadata or {}), "duration_seconds": duration},
            )
        except Exception as e:
            duration = time.time() - start_time
            self.log_operation(
                operation=operation,
                step=step,
                status="failed",
                schema=schema,
                error=str(e),
                metadata={**(metadata or {}), "duration_seconds": duration},
            )
            raise

    def get_completed_operations(self) -> Dict[str, Dict[str, Any]]:
        """Get all completed operations from log"""
        try:
            with open(self.log_file_path, "r") as f:
                log_data = json.load(f)
            
            completed = {}
            for entry in log_data.get("entries", []):
                if entry.get("status") == "completed":
                    op_key = f"{entry.get('operation')}:{entry.get('step')}"
                    if entry.get("schema"):
                        op_key += f":{entry.get('schema')}"
                    if entry.get("table"):
                        op_key += f":{entry.get('table')}"
                    completed[op_key] = entry
            
            return completed
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def get_run_status(self) -> Dict[str, Any]:
        """Get overall run status from log"""
        try:
            with open(self.log_file_path, "r") as f:
                log_data = json.load(f)
            
            entries = log_data.get("entries", [])
            completed = [e for e in entries if e.get("status") == "completed"]
            failed = [e for e in entries if e.get("status") == "failed"]
            in_progress = [e for e in entries if e.get("status") == "in_progress"]
            
            return {
                "run_id": log_data.get("run_id"),
                "started_at": log_data.get("started_at"),
                "total_operations": len(entries),
                "completed": len(completed),
                "failed": len(failed),
                "in_progress": len(in_progress),
                "is_complete": len(in_progress) == 0 and len(failed) == 0,
            }
        except (FileNotFoundError, json.JSONDecodeError):
            return {
                "run_id": None,
                "started_at": None,
                "total_operations": 0,
                "completed": 0,
                "failed": 0,
                "in_progress": 0,
                "is_complete": False,
            }

    def generate_summary(self) -> str:
        """Generate human-readable summary report"""
        try:
            with open(self.log_file_path, "r") as f:
                log_data = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return "Error: Could not read log file"
        
        entries = log_data.get("entries", [])
        if not entries:
            return "No operations logged"
        
        start_time = datetime.fromisoformat(log_data.get("started_at", self.start_time.isoformat()))
        end_time = datetime.now()
        duration = end_time - start_time
        
        # Format duration
        hours, remainder = divmod(int(duration.total_seconds()), 3600)
        minutes, seconds = divmod(remainder, 60)
        duration_str = f"{hours}h {minutes}m {seconds}s" if hours > 0 else f"{minutes}m {seconds}s"
        
        lines = [
            "=== Migration Summary ===",
            f"Run ID: {self.run_id}",
            f"Started: {start_time.strftime('%Y-%m-%d %H:%M:%S')}",
            f"Completed: {end_time.strftime('%Y-%m-%d %H:%M:%S')}",
            f"Total Duration: {duration_str}",
            "",
        ]
        
        # Group operations by type
        operation_groups: Dict[str, List[Dict[str, Any]]] = {}
        for entry in entries:
            op_type = entry.get("operation", "unknown")
            if op_type not in operation_groups:
                operation_groups[op_type] = []
            operation_groups[op_type].append(entry)
        
        # Summarize key operations
        if "backup_local_db" in operation_groups:
            ops = operation_groups["backup_local_db"]
            completed = [o for o in ops if o.get("status") == "completed"]
            if completed:
                op = completed[0]
                size = format_bytes(op.get("file_size_bytes", 0))
                lines.append(f"Local Backup: ✓ Completed ({size})")
            else:
                lines.append("Local Backup: ✗ Not completed")
        
        if "create_extensions" in operation_groups:
            ops = operation_groups["create_extensions"]
            completed = [o for o in ops if o.get("status") == "completed"]
            lines.append(f"Extensions: {'✓ Completed' if completed else '✗ Failed'}")
        
        if "create_roles" in operation_groups:
            ops = operation_groups["create_roles"]
            completed = [o for o in ops if o.get("status") == "completed"]
            lines.append(f"Roles: {'✓ Completed' if completed else '✗ Failed'}")
        
        # Schema migrations (old format - backup_schema)
        schema_ops = [
            e for e in entries
            if e.get("operation") == "backup_schema" and e.get("schema")
        ]
        if schema_ops:
            completed_schemas = [
                e for e in schema_ops
                if e.get("status") == "completed"
            ]
            failed_schemas = [
                e for e in schema_ops
                if e.get("status") == "failed"
            ]
            
            lines.append("")
            lines.append(f"Schemas Migrated (old format): {len(completed_schemas)}/{len(schema_ops)}")
            
            for entry in completed_schemas[:10]:  # Show first 10
                schema = entry.get("schema", "unknown")
                size = format_bytes(entry.get("file_size_bytes", 0))
                duration = entry.get("duration_seconds", 0)
                duration_str = f"{int(duration // 60)}m {int(duration % 60)}s"
                lines.append(f"  ✓ {schema} ({size}, {duration_str})")
            
            if len(completed_schemas) > 10:
                lines.append(f"  ... and {len(completed_schemas) - 10} more schemas")
            
            for entry in failed_schemas:
                schema = entry.get("schema", "unknown")
                error = entry.get("error", "Unknown error")
                lines.append(f"  ✗ {schema} (Failed: {error})")
        
        # Table-level migrations (new format)
        table_backup_ops = [
            e for e in entries
            if e.get("operation") == "backup_table" and e.get("schema") and e.get("table")
        ]
        table_restore_ops = [
            e for e in entries
            if e.get("operation") == "restore_table" and e.get("schema") and e.get("table")
        ]
        
        if table_backup_ops or table_restore_ops:
            # Group by schema
            schema_table_stats: Dict[str, Dict[str, int]] = {}
            
            for entry in table_backup_ops:
                schema = entry.get("schema", "unknown")
                if schema not in schema_table_stats:
                    schema_table_stats[schema] = {"backup_completed": 0, "backup_failed": 0, "restore_completed": 0, "restore_failed": 0}
                if entry.get("status") == "completed":
                    schema_table_stats[schema]["backup_completed"] += 1
                elif entry.get("status") == "failed":
                    schema_table_stats[schema]["backup_failed"] += 1
            
            for entry in table_restore_ops:
                schema = entry.get("schema", "unknown")
                if schema not in schema_table_stats:
                    schema_table_stats[schema] = {"backup_completed": 0, "backup_failed": 0, "restore_completed": 0, "restore_failed": 0}
                if entry.get("status") == "completed":
                    schema_table_stats[schema]["restore_completed"] += 1
                elif entry.get("status") == "failed":
                    schema_table_stats[schema]["restore_failed"] += 1
            
            if schema_table_stats:
                lines.append("")
                lines.append("Table-Level Migrations:")
                total_backup_completed = sum(s["backup_completed"] for s in schema_table_stats.values())
                total_backup_failed = sum(s["backup_failed"] for s in schema_table_stats.values())
                total_restore_completed = sum(s["restore_completed"] for s in schema_table_stats.values())
                total_restore_failed = sum(s["restore_failed"] for s in schema_table_stats.values())
                
                lines.append(f"  Tables Backed Up: {total_backup_completed} completed, {total_backup_failed} failed")
                lines.append(f"  Tables Restored: {total_restore_completed} completed, {total_restore_failed} failed")
                
                # Show per-schema breakdown for first 5 schemas
                for i, (schema, stats) in enumerate(list(schema_table_stats.items())[:5]):
                    total_tables = stats["backup_completed"] + stats["backup_failed"]
                    if total_tables > 0:
                        lines.append(f"    {schema}: {stats['backup_completed']}/{total_tables} tables backed up, {stats['restore_completed']}/{total_tables} restored")
                
                if len(schema_table_stats) > 5:
                    lines.append(f"    ... and {len(schema_table_stats) - 5} more schemas")
        
        return "\n".join(lines)

    def set_run_metadata(self, metadata: Dict[str, Any]):
        """Set run metadata (CLI options, tool versions, etc.)"""
        self.run_metadata = metadata
        # Update log file header with metadata
        try:
            with open(self.log_file_path, "r") as f:
                log_data = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            log_data = {
                "run_id": self.run_id,
                "started_at": self.start_time.isoformat(),
                "run_dir": self.run_dir,
                "entries": []
            }
        
        log_data["run_metadata"] = metadata
        log_data["started_at"] = self.start_time.isoformat()
        log_data["run_id"] = self.run_id
        log_data["run_dir"] = self.run_dir
        
        with open(self.log_file_path, "w") as f:
            json.dump(log_data, f, indent=2)

    def write_progress_snapshot(self, schema_list: List[str], test_db_conn_string: str):
        """Write progress.json snapshot with current run state"""
        progress_file = os.path.join(self.run_dir, "progress.json")
        
        try:
            # Read existing log to build progress
            with open(self.log_file_path, "r") as f:
                log_data = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            log_data = {"entries": []}
        
        entries = log_data.get("entries", [])
        run_metadata = log_data.get("run_metadata", {})
        
        # Build progress structure
        progress: Dict[str, Any] = {
            "run": {
                "run_id": self.run_id,
                "started_at": self.start_time.isoformat(),
                "run_dir": self.run_dir,
                "last_updated": datetime.now().isoformat(),
            },
            "config": run_metadata.get("config", {}),
            "prereqs": run_metadata.get("prereqs", {}),
            "schemas": {},
            "totals": {
                "schemas": len(schema_list),
                "tables": 0,
                "backup_completed": 0,
                "restore_completed": 0,
                "failures": 0,
            },
            "errors": [],
        }
        
        # Process local backup
        local_backup_ops = [e for e in entries if e.get("operation") == "backup_local_db"]
        if local_backup_ops:
            latest = local_backup_ops[-1]
            progress["local_backup"] = {
                "status": latest.get("status", "unknown"),
                "path": latest.get("file_path"),
                "size_bytes": latest.get("file_size_bytes"),
                "duration_seconds": latest.get("duration_seconds"),
            }
        
        # Process extensions
        ext_ops = [e for e in entries if e.get("operation") == "create_extensions"]
        if ext_ops:
            latest = ext_ops[-1]
            progress["extensions"] = {
                "status": latest.get("status", "unknown"),
            }
        
        # Process roles
        role_ops = [e for e in entries if e.get("operation") == "create_roles"]
        if role_ops:
            latest = role_ops[-1]
            roles_list = latest.get("metadata", {}).get("roles", [])
            progress["roles"] = {
                "status": latest.get("status", "unknown"),
                "roles": roles_list,
            }
        
        # Process public schema
        public_backup = [e for e in entries if e.get("operation") == "backup_schema" and e.get("schema") == "public"]
        public_restore = [e for e in entries if e.get("operation") == "restore_schema" and e.get("schema") == "public"]
        if public_backup or public_restore:
            progress["public_schema"] = {
                "backup": public_backup[-1].get("status") if public_backup else "pending",
                "restore": public_restore[-1].get("status") if public_restore else "pending",
            }
        
        # Process each schema
        for schema in schema_list:
            schema_progress: Dict[str, Any] = {
                "structure": {"backup": {"status": "pending"}, "restore": {"status": "pending"}},
                "tables": {},
                "counts": {"tables_total": 0, "backup_completed": 0, "restore_completed": 0, "failures": 0},
            }
            
            # Structure backup/restore
            struct_backup = [e for e in entries if e.get("operation") == "backup_schema_structure" and e.get("schema") == schema]
            struct_restore = [e for e in entries if e.get("operation") == "restore_schema_structure" and e.get("schema") == schema]
            
            if struct_backup:
                latest = struct_backup[-1]
                schema_progress["structure"]["backup"] = {
                    "status": latest.get("status", "unknown"),
                    "path": latest.get("file_path"),
                    "size_bytes": latest.get("file_size_bytes"),
                }
            
            if struct_restore:
                latest = struct_restore[-1]
                schema_progress["structure"]["restore"] = {
                    "status": latest.get("status", "unknown"),
                }
            
            # Table operations
            table_backups = [e for e in entries if e.get("operation") == "backup_table" and e.get("schema") == schema]
            table_restores = [e for e in entries if e.get("operation") == "restore_table" and e.get("schema") == schema]
            
            tables_seen = set()
            for entry in table_backups + table_restores:
                table = entry.get("table")
                if table:
                    tables_seen.add(table)
            
            schema_progress["counts"]["tables_total"] = len(tables_seen)
            
            for table in tables_seen:
                table_progress: Dict[str, Any] = {}
                
                backup_entry = next((e for e in table_backups if e.get("table") == table), None)
                if backup_entry:
                    table_progress["backup"] = {
                        "status": backup_entry.get("status", "unknown"),
                        "path": backup_entry.get("file_path"),
                        "size_bytes": backup_entry.get("file_size_bytes"),
                    }
                    if backup_entry.get("status") == "completed":
                        schema_progress["counts"]["backup_completed"] += 1
                    elif backup_entry.get("status") == "failed":
                        schema_progress["counts"]["failures"] += 1
                        progress["errors"].append({
                            "schema": schema,
                            "table": table,
                            "operation": "backup",
                            "message": backup_entry.get("error", "Unknown error"),
                        })
                
                restore_entry = next((e for e in table_restores if e.get("table") == table), None)
                if restore_entry:
                    table_progress["restore"] = {
                        "status": restore_entry.get("status", "unknown"),
                        "duration_seconds": restore_entry.get("duration_seconds"),
                    }
                    if restore_entry.get("status") == "completed":
                        schema_progress["counts"]["restore_completed"] += 1
                    elif restore_entry.get("status") == "failed":
                        schema_progress["counts"]["failures"] += 1
                        progress["errors"].append({
                            "schema": schema,
                            "table": table,
                            "operation": "restore",
                            "message": restore_entry.get("error", "Unknown error"),
                        })
                
                if table_progress:
                    schema_progress["tables"][table] = table_progress
            
            progress["schemas"][schema] = schema_progress
            
            # Update totals
            progress["totals"]["tables"] += schema_progress["counts"]["tables_total"]
            progress["totals"]["backup_completed"] += schema_progress["counts"]["backup_completed"]
            progress["totals"]["restore_completed"] += schema_progress["counts"]["restore_completed"]
            progress["totals"]["failures"] += schema_progress["counts"]["failures"]
        
        # Write progress.json
        with open(progress_file, "w") as f:
            json.dump(progress, f, indent=2)

    def write_human_summary(self, schema_list: List[str], test_db_conn_string: str):
        """Write human-readable migration_summary.md"""
        summary_file = os.path.join(self.run_dir, "migration_summary.md")
        
        try:
            with open(self.log_file_path, "r") as f:
                log_data = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            log_data = {"entries": [], "run_metadata": {}}
        
        entries = log_data.get("entries", [])
        run_metadata = log_data.get("run_metadata", {})
        
        lines = [
            "# Migration Summary",
            "",
            f"**Run ID:** `{self.run_id}`",
            f"**Started:** {self.start_time.strftime('%Y-%m-%d %H:%M:%S')}",
            f"**Run Directory:** `{self.run_dir}`",
            "",
            "## Configuration",
            "",
        ]
        
        # Add config info
        config = run_metadata.get("config", {})
        if config.get("local"):
            local = config["local"]
            lines.append(f"- **Local DB:** {local.get('user', 'N/A')}@{local.get('dbname', 'N/A')} ({local.get('host', 'N/A')}:{local.get('port', 'N/A')})")
        if config.get("keyvault"):
            lines.append(f"- **KeyVault:** {config['keyvault']}")
        
        lines.extend(["", "## Prerequisites", ""])
        
        prereqs = run_metadata.get("prereqs", {})
        if prereqs.get("podman"):
            lines.append(f"- ✓ Podman: {prereqs.get('podman_version', 'N/A')}")
            lines.append(f"  - Container: {prereqs.get('container', 'N/A')}")
        
        tools = prereqs.get("tools", {})
        for tool, version in tools.items():
            if version:
                lines.append(f"- ✓ {tool}: {version}")
        
        lines.extend(["", "## Run Status", ""])
        
        # Local backup
        local_backup_ops = [e for e in entries if e.get("operation") == "backup_local_db"]
        if local_backup_ops:
            latest = local_backup_ops[-1]
            status_icon = "✓" if latest.get("status") == "completed" else "✗"
            size = format_bytes(latest.get("file_size_bytes", 0))
            lines.append(f"- {status_icon} **Local Backup:** {latest.get('status', 'unknown')} ({size})")
            if latest.get("file_path"):
                lines.append(f"  - Path: `{latest.get('file_path')}`")
        
        # Extensions
        ext_ops = [e for e in entries if e.get("operation") == "create_extensions"]
        if ext_ops:
            latest = ext_ops[-1]
            status_icon = "✓" if latest.get("status") == "completed" else "✗"
            lines.append(f"- {status_icon} **Extensions:** {latest.get('status', 'unknown')}")
        
        # Roles
        role_ops = [e for e in entries if e.get("operation") == "create_roles"]
        if role_ops:
            latest = role_ops[-1]
            status_icon = "✓" if latest.get("status") == "completed" else "✗"
            roles_list = latest.get("metadata", {}).get("roles", [])
            lines.append(f"- {status_icon} **Roles:** {latest.get('status', 'unknown')}")
            if roles_list:
                lines.append(f"  - Roles created: {', '.join(roles_list)}")
        
        # Public schema
        public_backup = [e for e in entries if e.get("operation") == "backup_schema" and e.get("schema") == "public"]
        public_restore = [e for e in entries if e.get("operation") == "restore_schema" and e.get("schema") == "public"]
        if public_backup or public_restore:
            backup_status = public_backup[-1].get("status") if public_backup else "pending"
            restore_status = public_restore[-1].get("status") if public_restore else "pending"
            lines.append(f"- **Public Schema:** backup={backup_status}, restore={restore_status}")
        
        lines.extend(["", "## Schema Migrations", ""])
        
        # Per-schema breakdown
        for schema in schema_list:
            lines.append(f"### Schema: `{schema}`")
            lines.append("")
            
            # Structure
            struct_backup = [e for e in entries if e.get("operation") == "backup_schema_structure" and e.get("schema") == schema]
            struct_restore = [e for e in entries if e.get("operation") == "restore_schema_structure" and e.get("schema") == schema]
            
            if struct_backup:
                latest = struct_backup[-1]
                status_icon = "✓" if latest.get("status") == "completed" else "✗"
                size = format_bytes(latest.get("file_size_bytes", 0))
                lines.append(f"- {status_icon} **Structure Backup:** {latest.get('status', 'unknown')} ({size})")
                if latest.get("file_path"):
                    lines.append(f"  - Path: `{latest.get('file_path')}`")
            
            if struct_restore:
                latest = struct_restore[-1]
                status_icon = "✓" if latest.get("status") == "completed" else "✗"
                lines.append(f"- {status_icon} **Structure Restore:** {latest.get('status', 'unknown')}")
            
            # Tables
            table_backups = [e for e in entries if e.get("operation") == "backup_table" and e.get("schema") == schema]
            table_restores = [e for e in entries if e.get("operation") == "restore_table" and e.get("schema") == schema]
            
            tables_seen = set()
            for entry in table_backups + table_restores:
                table = entry.get("table")
                if table:
                    tables_seen.add(table)
            
            completed_backups = sum(1 for e in table_backups if e.get("status") == "completed")
            completed_restores = sum(1 for e in table_restores if e.get("status") == "completed")
            failed_backups = sum(1 for e in table_backups if e.get("status") == "failed")
            failed_restores = sum(1 for e in table_restores if e.get("status") == "failed")
            
            lines.append(f"- **Tables:** {completed_backups}/{len(tables_seen)} backed up, {completed_restores}/{len(tables_seen)} restored")
            if failed_backups > 0 or failed_restores > 0:
                lines.append(f"  - Failures: {failed_backups} backups, {failed_restores} restores")
            
            # List failed tables
            failed_table_names = set()
            for entry in table_backups + table_restores:
                if entry.get("status") == "failed":
                    failed_table_names.add(entry.get("table"))
            
            if failed_table_names:
                lines.append(f"  - Failed tables: {', '.join(sorted(failed_table_names))}")
            
            lines.append("")
        
        # Totals
        lines.extend(["", "## Totals", ""])
        total_tables = sum(
            len(set(e.get("table") for e in entries if e.get("operation") == "backup_table" and e.get("schema") == s))
            for s in schema_list
        )
        total_backup_completed = sum(1 for e in entries if e.get("operation") == "backup_table" and e.get("status") == "completed")
        total_restore_completed = sum(1 for e in entries if e.get("operation") == "restore_table" and e.get("status") == "completed")
        total_failures = sum(1 for e in entries if e.get("status") == "failed")
        
        lines.append(f"- **Schemas:** {len(schema_list)}")
        lines.append(f"- **Tables:** {total_tables}")
        lines.append(f"- **Backups Completed:** {total_backup_completed}")
        lines.append(f"- **Restores Completed:** {total_restore_completed}")
        lines.append(f"- **Failures:** {total_failures}")
        
        # Errors section
        errors = [e for e in entries if e.get("status") == "failed" and e.get("error")]
        if errors:
            lines.extend(["", "## Errors", ""])
            for error_entry in errors[:20]:  # Limit to first 20 errors
                op = error_entry.get("operation", "unknown")
                schema = error_entry.get("schema", "")
                table = error_entry.get("table", "")
                error_msg = error_entry.get("error", "Unknown error")
                
                identifier = f"{schema}.{table}" if table else schema if schema else op
                lines.append(f"- **{identifier}** ({op}):")
                lines.append(f"  ```")
                lines.append(f"  {error_msg[:200]}")
                lines.append(f"  ```")
            
            if len(errors) > 20:
                lines.append(f"\n... and {len(errors) - 20} more errors")
        
        lines.append("")
        lines.append(f"*Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*")
        
        # Write summary file
        with open(summary_file, "w") as f:
            f.write("\n".join(lines))


def run_command(command, shell=False, env=None):
    """Run a command and return output"""
    typer.echo(f"Running: {command if isinstance(command, str) else ' '.join(command)}")
    try:
        result = subprocess.run(
            command,
            shell=shell,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        return result.stdout
    except subprocess.CalledProcessError as e:
        typer.secho(f"Error executing command: {e}", fg=typer.colors.RED)
        typer.secho(f"Error output: {e.stderr}", fg=typer.colors.RED)
        raise typer.Exit(code=1)


def build_local_db_connection_args():
    """Build connection arguments for local database"""
    return [
        "-h", LOCAL_DB_HOST,
        "-p", str(LOCAL_DB_PORT),
        "-U", LOCAL_DB_USER,
        "-d", LOCAL_DB_NAME,
    ]


def check_required_tools(
    logger: Optional[MigrationLogger] = None, check_podman: bool = False
) -> Dict[str, Any]:
    """Check if Podman container is running and PostgreSQL tools are installed locally"""
    typer.echo("Checking for required tools...")
    
    prereqs_result: Dict[str, Any] = {
        "podman": False,
        "podman_version": None,
        "container": PODMAN_CONTAINER,
        "container_running": False,
        "tools": {},
    }

    # Only check Podman if explicitly requested
    if check_podman:
        # Check if podman is installed (needed to verify container is running)
        try:
            subprocess.run(
                ["which", "podman"],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            prereqs_result["podman"] = True
            prereqs_result["podman_version"] = get_tool_version("podman")
            typer.secho(f"  ✓ podman found", fg=typer.colors.GREEN)
            if prereqs_result["podman_version"]:
                typer.secho(
                    f"    Version: {prereqs_result['podman_version']}",
                    fg=typer.colors.BLUE,
                )
        except subprocess.CalledProcessError:
            typer.secho("\n⚠️  Podman is not installed!", fg=typer.colors.RED, bold=True)
            typer.echo("Please install Podman:")
            typer.secho("  brew install podman", fg=typer.colors.YELLOW)
            if logger:
                logger.log_operation(
                    operation="check_prereqs",
                    step="check_podman",
                    status="failed",
                    error="Podman not installed",
                )
            raise typer.Exit(code=1)

        # Check if container is running
        try:
            result = subprocess.run(
                ["podman", "ps", "--format", "{{.Names}}"],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            containers = result.stdout.strip().split("\n")

            if PODMAN_CONTAINER in containers:
                prereqs_result["container_running"] = True
                typer.secho(
                    f"  ✓ Container '{PODMAN_CONTAINER}' is running",
                    fg=typer.colors.GREEN,
                )
                if logger:
                    logger.log_operation(
                        operation="check_prereqs",
                        step="check_container",
                        status="completed",
                        metadata={"container": PODMAN_CONTAINER, "running": True},
                    )
            else:
                typer.secho(
                    f"\n⚠️  Container '{PODMAN_CONTAINER}' is not running!",
                    fg=typer.colors.RED,
                    bold=True,
                )
                typer.echo("Available containers:")
                for container in containers:
                    if container:
                        typer.echo(f"  - {container}")
                typer.echo(
                    "\nPlease start your PostgreSQL container or update PODMAN_CONTAINER variable."
                )
                if logger:
                    logger.log_operation(
                        operation="check_prereqs",
                        step="check_container",
                        status="failed",
                        error=f"Container {PODMAN_CONTAINER} not running",
                        metadata={"available_containers": [c for c in containers if c]},
                    )
                raise typer.Exit(code=1)
        except subprocess.CalledProcessError as e:
            typer.secho(f"Error checking Podman: {e}", fg=typer.colors.RED)
            if logger:
                logger.log_operation(
                    operation="check_prereqs",
                    step="check_container",
                    status="failed",
                    error=str(e),
                )
            raise typer.Exit(code=1)
    else:
        # Podman check skipped by default (normal local DB setup)
        prereqs_result["podman"] = None
        prereqs_result["container_running"] = None
        if logger:
            logger.log_operation(
                operation="check_prereqs",
                step="check_podman",
                status="skipped",
                metadata={
                    "reason": "check_podman flag not set (default: normal local DB)"
                },
            )

    # Check if PostgreSQL client tools are installed locally
    pg_tools = ["psql", "pg_dump", "pg_restore"]
    missing_tools = []
    
    for tool in pg_tools:
        try:
            subprocess.run(
                ["which", tool],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            version = get_tool_version(tool)
            prereqs_result["tools"][tool] = version
            typer.secho(f"  ✓ {tool} found", fg=typer.colors.GREEN)
            if version:
                typer.secho(f"    Version: {version}", fg=typer.colors.BLUE)
            if logger:
                logger.log_operation(
                    operation="check_prereqs",
                    step="check_tool",
                    status="completed",
                    metadata={"tool": tool, "version": version},
                )
        except subprocess.CalledProcessError:
            missing_tools.append(tool)
            prereqs_result["tools"][tool] = None
            typer.secho(f"  ✗ {tool} not found", fg=typer.colors.RED)
            if logger:
                logger.log_operation(
                    operation="check_prereqs",
                    step="check_tool",
                    status="failed",
                    error=f"{tool} not found",
                    metadata={"tool": tool},
                )
    
    # Check Azure CLI if available
    try:
        az_version = get_tool_version("az")
        if az_version:
            prereqs_result["tools"]["az"] = az_version
            typer.secho(f"  ✓ az found (Version: {az_version})", fg=typer.colors.GREEN)
            if logger:
                logger.log_operation(
                    operation="check_prereqs",
                    step="check_tool",
                    status="completed",
                    metadata={"tool": "az", "version": az_version},
                )
    except Exception:
        pass
    
    if missing_tools:
        typer.secho(
            f"\n⚠️  Missing PostgreSQL tools: {', '.join(missing_tools)}",
            fg=typer.colors.RED,
            bold=True,
        )
        typer.echo("Please install PostgreSQL client tools:")
        typer.secho("  brew install postgresql@14", fg=typer.colors.YELLOW)
        typer.echo("Or add PostgreSQL tools to your PATH")
        raise typer.Exit(code=1)

    typer.secho("✓ All required tools are available\n", fg=typer.colors.GREEN)
    
    if logger:
        logger.log_operation(
            operation="check_prereqs",
            step="complete",
            status="completed",
            metadata=prereqs_result,
        )
    
    return prereqs_result


def get_test_db_connection_string():
    """Get the test database connection string from Azure KeyVault"""
    typer.echo("Retrieving test database connection string from Azure KeyVault...")

    # Check if Azure CLI is installed
    try:
        run_command(["az", "--version"])
    except:
        typer.secho(
            "Azure CLI not installed. Please install it first.", fg=typer.colors.RED
        )
        raise typer.Exit(code=1)

    # Check if user is logged in to Azure
    try:
        run_command(["az", "account", "show"])
    except:
        typer.secho(
            "Not logged in to Azure. Please log in first.", fg=typer.colors.YELLOW
        )
        run_command(["az", "login"], shell=False)

    # Get the database URL from KeyVault
    try:
        result = run_command(
            [
                "az",
                "keyvault",
                "secret",
                "show",
                "--name",
                "DATABASEURL",
                "--vault-name",
                AZURE_KEYVAULT_NAME,
                "--query",
                "value",
                "--output",
                "tsv",
            ]
        )
        return result.strip()
    except:
        typer.secho(
            f"Failed to retrieve DATABASEURL from KeyVault {AZURE_KEYVAULT_NAME}",
            fg=typer.colors.RED,
        )
        conn_string = typer.prompt(
            "Please enter the test DB connection string manually"
        )
        return conn_string


def create_local_db_extensions(logger: Optional[MigrationLogger] = None):
    """Create required extensions in local database"""
    typer.echo("Creating required extensions in local database...")

    extensions_sql = """
    CREATE EXTENSION IF NOT EXISTS vector;
    CREATE EXTENSION IF NOT EXISTS pg_trgm;
    """

    try:
        start_time = time.time()
        cmd = ["psql"] + build_local_db_connection_args() + ["-c", extensions_sql]
        run_command(cmd)
        duration = time.time() - start_time
        
        if logger:
            logger.log_operation(
                operation="create_extensions",
                step="create_postgres_extensions",
                status="completed",
                metadata={"duration_seconds": duration, "extensions": ["vector", "pg_trgm"]},
            )
        
        typer.secho("Extensions created successfully.", fg=typer.colors.GREEN)
    except Exception as e:
        duration = time.time() - start_time if 'start_time' in locals() else 0
        
        if logger:
            logger.log_operation(
                operation="create_extensions",
                step="create_postgres_extensions",
                status="failed",
                error=str(e),
                metadata={"duration_seconds": duration},
            )
        
        typer.secho(f"Error creating extensions: {e}", fg=typer.colors.RED)
        raise typer.Exit(code=1)


def create_local_db_roles(logger: Optional[MigrationLogger] = None):
    """Create necessary database roles in local database"""
    typer.echo("Creating required roles in local database...")

    roles_sql = """
    -- Role: tribbledev (skip if it's the current user to avoid errors)
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'tribbledev') THEN
            CREATE ROLE tribbledev WITH
                LOGIN
                SUPERUSER
                INHERIT
                CREATEDB
                CREATEROLE
                NOREPLICATION;
        ELSE
            -- Update existing role to ensure it has correct permissions
            ALTER ROLE tribbledev WITH
                LOGIN
                SUPERUSER
                INHERIT
                CREATEDB
                CREATEROLE
                NOREPLICATION;
        END IF;
    END
    $$;
    GRANT pg_read_all_settings, pg_read_all_stats, pg_stat_scan_tables TO tribbledev;
    
    -- Role: azuresu
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'azuresu') THEN
            CREATE ROLE azuresu WITH
                LOGIN
                SUPERUSER
                INHERIT
                CREATEDB
                CREATEROLE
                REPLICATION;
        END IF;
    END
    $$;
    ALTER ROLE azuresu SET search_path TO pg_catalog;
    
    -- Role: azure_pg_admin
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'azure_pg_admin') THEN
            CREATE ROLE azure_pg_admin WITH
                NOLOGIN
                NOSUPERUSER
                INHERIT
                NOCREATEDB
                NOCREATEROLE
                NOREPLICATION;
        END IF;
    END
    $$;
    GRANT pg_monitor TO azure_pg_admin;
    
    -- Role: tribble_ro_role
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'tribble_ro_role') THEN
            CREATE ROLE tribble_ro_role WITH
                NOLOGIN
                NOSUPERUSER
                INHERIT
                NOCREATEDB
                NOCREATEROLE
                NOREPLICATION
                NOBYPASSRLS;
        END IF;
    END
    $$;
    
    -- Role: tribble_ro
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'tribble_ro') THEN
            CREATE ROLE tribble_ro WITH
                LOGIN
                NOSUPERUSER
                INHERIT
                NOCREATEDB
                NOCREATEROLE
                NOREPLICATION
                NOBYPASSRLS;
        END IF;
    END
    $$;
    GRANT tribble_ro_role TO tribble_ro;
    """

    try:
        start_time = time.time()
        cmd = ["psql"] + build_local_db_connection_args() + ["-c", roles_sql]
        run_command(cmd)
        duration = time.time() - start_time
        
        if logger:
            roles_list = ["tribbledev", "azuresu", "azure_pg_admin", "tribble_ro_role", "tribble_ro"]
            logger.log_operation(
                operation="create_roles",
                step="create_database_roles",
                status="completed",
                metadata={"duration_seconds": duration, "roles": roles_list},
            )
        
        typer.secho("Database roles created successfully.", fg=typer.colors.GREEN)
    except Exception as e:
        duration = time.time() - start_time if 'start_time' in locals() else 0
        
        if logger:
            logger.log_operation(
                operation="create_roles",
                step="create_database_roles",
                status="failed",
                error=str(e),
                metadata={"duration_seconds": duration},
            )
        
        typer.secho(f"Error creating roles: {e}", fg=typer.colors.RED)
        raise typer.Exit(code=1)


def get_test_db_schemas(conn_string: str, logger: Optional[MigrationLogger] = None) -> List[str]:
    """Get list of schemas from test database (client schemas, tribble, and evals)"""
    typer.echo("Getting list of schemas from test database...")

    # Query to get schemas: client schemas (c*), tribble, and evals
    query = """
    SELECT schema_name 
    FROM information_schema.schemata 
    WHERE (schema_name LIKE 'c%' OR schema_name = 'tribble' OR schema_name = 'evals')
    AND schema_name NOT LIKE '%_integration'
    AND schema_name NOT IN ('public', 'pg_catalog', 'information_schema');
    """

    try:
        cmd = ["psql", conn_string, "-t", "-c", query]
        result = run_command(cmd)

        schemas = [
            schema.strip() for schema in result.split("\n") if schema.strip()
        ]
        # Filter out 'cron' schema
        schemas = [schema for schema in schemas if schema != "cron"]
        
        if logger:
            logger.log_operation(
                operation="discover_schemas",
                step="get_test_db_schemas",
                status="completed",
                metadata={"schema_count": len(schemas), "schemas": schemas},
            )
        
        return schemas
    except Exception as e:
        if logger:
            logger.log_operation(
                operation="discover_schemas",
                step="get_test_db_schemas",
                status="failed",
                error=str(e),
            )
        typer.secho(f"Error getting schemas: {e}", fg=typer.colors.RED)
        raise typer.Exit(code=1)


def filter_schemas_by_pattern(schemas: List[str], pattern: str) -> List[str]:
    """Filter schemas using glob-style or regex patterns"""
    import re
    import fnmatch

    # Try fnmatch first (simpler wildcards: *, ?, [])
    matched = [s for s in schemas if fnmatch.fnmatch(s, pattern)]

    # If no matches, try regex
    if not matched:
        try:
            regex = re.compile(pattern)
            matched = [s for s in schemas if regex.match(s)]
        except re.error:
            pass

    return matched


def backup_schema(
    conn_string: str,
    schema: str,
    backup_dir: str,
    schema_only: bool = False,
    logger: Optional[MigrationLogger] = None,
) -> str:
    """Backup a specific schema from a database using local pg_dump."""
    typer.echo(f"Backing up schema '{schema}' from remote database...")

    # Use remote subdirectory for all remote backups
    remote_dir = os.path.join(backup_dir, "remote")
    os.makedirs(remote_dir, exist_ok=True)

    # Determine backup format and file extension
    if schema_only:
        backup_format = "-Fp"  # Plain SQL for schema-only
        backup_suffix = "_schema.sql"
        no_owner_acl = []
    else:
        backup_format = "-Fc"  # Custom format for full backup
        backup_suffix = "_backup.dump"
        no_owner_acl = ["--no-owner", "--no-acl"]

    backup_file = os.path.join(remote_dir, f"{schema}{backup_suffix}")

    try:
        # Build pg_dump command
        pg_dump_cmd = [
            "pg_dump",
            backup_format,
            "-n",
            schema,
        ]
        pg_dump_cmd.extend(no_owner_acl)
        if schema_only:
            pg_dump_cmd.append("--schema-only")
        
        # Add connection string
        pg_dump_cmd.append(conn_string)

        # Run pg_dump with output redirection
        cmd_str = " ".join([f"'{arg}'" if " " in arg else arg for arg in pg_dump_cmd])
        full_cmd = f"{cmd_str} > '{backup_file}'"

        typer.echo(f"Running: {cmd_str} > {backup_file}")
        
        start_time = time.time()
        subprocess.run(
            full_cmd,
            shell=True,
            check=True,
            stderr=subprocess.PIPE,
            text=True,
        )
        
        # Get file size and log
        file_size = os.path.getsize(backup_file) if os.path.exists(backup_file) else 0
        duration = time.time() - start_time
        
        # Log operation
        if logger:
            logger.log_operation(
                operation="backup_schema",
                step="backup_remote",
                status="completed",
                schema=schema,
                file_path=f"remote/{os.path.basename(backup_file)}",
                file_size_bytes=file_size,
                metadata={"duration_seconds": duration, "format": "custom"},
            )
        
        typer.secho(
            f"Schema '{schema}' backed up successfully to {backup_file} ({format_bytes(file_size)}, {duration:.1f}s)",
            fg=typer.colors.GREEN,
        )
        return backup_file
    except subprocess.CalledProcessError as e:
        duration = time.time() - start_time if 'start_time' in locals() else 0
        error_msg = str(e)
        if e.stderr:
            error_msg = f"{error_msg}: {e.stderr}"
        
        # Log failure
        if logger:
            logger.log_operation(
                operation="backup_schema",
                step="backup_remote",
                status="failed",
                schema=schema,
                error=error_msg,
                metadata={"duration_seconds": duration, "format": "custom"},
            )
        
        typer.secho(f"Error backing up schema '{schema}': {e}", fg=typer.colors.RED)
        if e.stderr:
            typer.secho(f"Error output: {e.stderr}", fg=typer.colors.RED)
        raise typer.Exit(code=1)


def restore_schema(
    backup_file: str,
    schema_only: bool = False,
    logger: Optional[MigrationLogger] = None,
):
    """Restore schema to local database using local psql or pg_restore."""
    
    schema_name = (
        os.path.basename(backup_file).replace("_schema.sql", "")
        if schema_only
        else os.path.basename(backup_file).replace("_backup.dump", "")
    )
    
    typer.echo(f"Restoring schema '{schema_name}' to local database...")
    
    try:
        start_time = time.time()
        if schema_only:
            # Use psql with -f flag for SQL files
            cmd = ["psql"] + build_local_db_connection_args() + ["-f", backup_file]
            run_command(cmd)
        else:
            # Use pg_restore with file as argument for dump files
            # --clean drops objects before recreating; --if-exists avoids errors if they don't exist
            cmd = ["pg_restore"] + build_local_db_connection_args() + ["--clean", "--if-exists", "-v", backup_file]
            run_command(cmd)
        
        duration = time.time() - start_time
        
        # Log operation
        if logger:
            logger.log_operation(
                operation="restore_schema",
                step="restore_local",
                status="completed",
                schema=schema_name,
                metadata={"duration_seconds": duration, "format": "custom"},
            )
        
        typer.secho(
            f"Schema '{schema_name}' restored successfully ({duration:.1f}s).",
            fg=typer.colors.GREEN,
        )
    except Exception as e:
        duration = time.time() - start_time if 'start_time' in locals() else 0
        
        # Log failure
        if logger:
            logger.log_operation(
                operation="restore_schema",
                step="restore_local",
                status="failed",
                schema=schema_name,
                error=str(e),
                metadata={"duration_seconds": duration, "format": "custom"},
            )
        
        typer.secho(f"Error restoring schema '{schema_name}'", fg=typer.colors.RED)
        typer.secho(f"Error: {e}", fg=typer.colors.YELLOW)
        
        # Don't exit if restoring public schema fails with warnings,
        # as some objects might already exist or have minor issues.
        if schema_name == "public":
            typer.secho(
                "Potential issues restoring public schema, continuing...",
                fg=typer.colors.YELLOW,
            )
        else:
            raise typer.Exit(code=1)


def clear_local_db_schema(schema: str):
    """Drop a specific schema from local database if it exists"""
    typer.echo(f"Dropping schema {schema} from local database...")

    drop_sql = f'DROP SCHEMA IF EXISTS "{schema}" CASCADE;'

    try:
        cmd = ["psql"] + build_local_db_connection_args() + ["-c", drop_sql]
        run_command(cmd)
        typer.secho(f"Schema {schema} dropped successfully.", fg=typer.colors.GREEN)
    except Exception as e:
        typer.secho(f"Error dropping schema {schema}: {e}", fg=typer.colors.RED)
        raise typer.Exit(code=1)


def clear_all_client_schemas(logger: Optional[MigrationLogger] = None):
    """Drop all client schemas from local database (c*, tribble, evals)"""
    typer.echo("Clearing all client schemas from local database...")

    # Get list of schemas to drop: client schemas (c*), tribble, and evals
    list_schemas_sql = """
    SELECT schema_name 
    FROM information_schema.schemata 
    WHERE (schema_name LIKE 'c%' OR schema_name = 'tribble' OR schema_name = 'evals')
    AND schema_name NOT IN ('public', 'pg_catalog', 'information_schema');
    """

    try:
        start_time = time.time()
        cmd = ["psql"] + build_local_db_connection_args() + ["-t", "-c", list_schemas_sql]
        result = run_command(cmd)

        schemas = [schema.strip() for schema in result.split("\n") if schema.strip()]

        # If no schemas found, we're done
        if not schemas:
            typer.secho("No client schemas found to clear.", fg=typer.colors.GREEN)
            if logger:
                logger.log_operation(
                    operation="clear_schemas",
                    step="clear_all_client_schemas",
                    status="completed",
                    metadata={"schemas_dropped": [], "count": 0},
                )
            return

        typer.secho(
            f"Found schemas to drop: {', '.join(schemas)}", fg=typer.colors.YELLOW
        )

        # Confirm before proceeding with drop
        if not typer.confirm(
            "Are you sure you want to drop all these schemas?", default=False
        ):
            typer.echo("Schema clearing aborted.")
            if logger:
                logger.log_operation(
                    operation="clear_schemas",
                    step="clear_all_client_schemas",
                    status="cancelled",
                    metadata={"schemas_found": schemas},
                )
            raise typer.Exit()

        # Drop schemas one at a time to avoid max_locks_per_transaction issues
        typer.echo("Dropping schemas...")
        failed_schemas = []
        dropped_schemas = []
        
        for schema in schemas:
            try:
                drop_sql = f'DROP SCHEMA IF EXISTS "{schema}" CASCADE;'
                cmd = ["psql"] + build_local_db_connection_args() + ["-c", drop_sql]
                run_command(cmd)
                dropped_schemas.append(schema)
                typer.echo(f"  ✓ Dropped {schema}")
            except Exception as e:
                failed_schemas.append(schema)
                typer.secho(f"  ✗ Failed to drop {schema}: {e}", fg=typer.colors.YELLOW)
        
        duration = time.time() - start_time
        
        if failed_schemas:
            typer.secho(
                f"\n✗ Failed to drop {len(failed_schemas)} schemas: {', '.join(failed_schemas)}",
                fg=typer.colors.RED,
                bold=True
            )
            typer.secho(
                "Migration aborted. Please investigate the failed schemas before retrying.",
                fg=typer.colors.RED
            )
            if logger:
                logger.log_operation(
                    operation="clear_schemas",
                    step="clear_all_client_schemas",
                    status="failed",
                    error=f"Failed to drop {len(failed_schemas)} schemas",
                    metadata={
                        "schemas_dropped": dropped_schemas,
                        "schemas_failed": failed_schemas,
                        "duration_seconds": duration,
                    },
            )
            raise typer.Exit(code=1)
        
        typer.secho(
            f"✓ Successfully dropped all {len(schemas)} schemas.",
            fg=typer.colors.GREEN
        )
        
        if logger:
            logger.log_operation(
                operation="clear_schemas",
                step="clear_all_client_schemas",
                status="completed",
                metadata={
                    "schemas_dropped": dropped_schemas,
                    "count": len(dropped_schemas),
                    "duration_seconds": duration,
                },
        )

    except Exception as e:
        duration = time.time() - start_time if 'start_time' in locals() else 0
        typer.secho(f"Error clearing schemas: {e}", fg=typer.colors.RED)
        if logger:
            logger.log_operation(
                operation="clear_schemas",
                step="clear_all_client_schemas",
                status="failed",
                error=str(e),
                metadata={"duration_seconds": duration},
            )
        raise typer.Exit(code=1)


def inspect_schema(conn_string: str, schema: str, is_local: bool = False) -> dict:
    """Get detailed information about a schema (table counts, sizes)"""
    
    # Query to get table information
    query = f"""
    SELECT 
        schemaname,
        tablename,
        pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) AS size,
        pg_total_relation_size(schemaname||'.'||tablename) AS size_bytes
    FROM pg_tables
    WHERE schemaname = '{schema}'
    ORDER BY pg_total_relation_size(schemaname||'.'||tablename) DESC;
    """
    
    # Query to get row counts (approximation from pg_class)
    row_count_query = f"""
    SELECT 
        schemaname,
        relname as tablename,
        n_live_tup as row_count
    FROM pg_stat_user_tables
    WHERE schemaname = '{schema}'
    ORDER BY n_live_tup DESC;
    """
    
    try:
        # Get table sizes
        if is_local:
            cmd = ["psql"] + build_local_db_connection_args() + ["-t", "-c", query]
            result = run_command(cmd)
        else:
            cmd = ["psql", conn_string, "-t", "-c", query]
            result = run_command(cmd)
        
        tables = []
        total_size = 0
        for line in result.strip().split("\n"):
            if line.strip():
                parts = [p.strip() for p in line.split("|")]
                if len(parts) >= 4:
                    tables.append({
                        "name": parts[1],
                        "size": parts[2],
                        "size_bytes": int(parts[3]) if parts[3].isdigit() else 0,
                    })
                    total_size += int(parts[3]) if parts[3].isdigit() else 0
        
        # Get row counts
        if is_local:
            cmd = ["psql"] + build_local_db_connection_args() + ["-t", "-c", row_count_query]
            row_result = run_command(cmd)
        else:
            cmd = ["psql", conn_string, "-t", "-c", row_count_query]
            row_result = run_command(cmd)
        
        row_counts = {}
        for line in row_result.strip().split("\n"):
            if line.strip():
                parts = [p.strip() for p in line.split("|")]
                if len(parts) >= 3:
                    row_counts[parts[1]] = int(parts[2]) if parts[2].isdigit() else 0
        
        # Merge row counts into tables
        for table in tables:
            table["rows"] = row_counts.get(table["name"], 0)
        
        return {
            "schema": schema,
            "table_count": len(tables),
            "total_size": total_size,
            "total_size_pretty": format_bytes(total_size),
            "tables": tables,
        }
    except Exception as e:
        typer.secho(f"Warning: Could not inspect schema '{schema}': {e}", fg=typer.colors.YELLOW)
        return {
            "schema": schema,
            "table_count": 0,
            "total_size": 0,
            "total_size_pretty": "Unknown",
            "tables": [],
        }


def format_bytes(bytes_size: int) -> str:
    """Format bytes into human-readable size"""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if bytes_size < 1024.0:
            return f"{bytes_size:.1f} {unit}"
        bytes_size /= 1024.0
    return f"{bytes_size:.1f} PB"


def analyze_schema_for_format(
    conn_string: str,
    schema: str,
    logger: Optional[MigrationLogger] = None,
) -> tuple[str, dict]:
    """
    Determine optimal format based on schema characteristics.
    Returns: ("custom"|"directory", stats_dict)
    """
    info = inspect_schema(conn_string, schema, is_local=False)
    size_mb = info["total_size"] / (1024 * 1024)
    table_count = info["table_count"]
    
    # Use custom format for small schemas (simpler, same speed)
    if size_mb < 100:
        return "custom", {
            "format": "custom",
            "size_mb": size_mb,
            "table_count": table_count,
            "reason": "small_schema"
        }
    
    # Use directory format for larger schemas (parallel benefit)
    return "directory", {
        "format": "directory", 
        "size_mb": size_mb,
        "table_count": table_count,
        "reason": "parallel_benefit"
    }


def calculate_optimal_jobs(size_mb: float, table_count: int) -> int:
    """Calculate optimal parallel jobs based on schema characteristics"""
    cpu_cores = multiprocessing.cpu_count()

    # Adjust based on schema size and table count
    if size_mb < 50:
        return min(2, cpu_cores)
    elif size_mb < 200:
        return min(4, cpu_cores)
    elif size_mb < 1000:
        return min(8, cpu_cores)
    else:
        # For very large schemas, use more parallelism but cap it
        return min(16, cpu_cores)


def categorize_schemas(
    schema_list: List[str],
    test_db_conn_string: str,
    logger: Optional[MigrationLogger] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Analyze all schemas and categorize them by size for parallelization strategy.
    Returns: {
        'small': [{'schema': 'c0001', 'size_mb': 50, 'table_count': 10, ...}, ...],
        'medium': [...],
        'large': [...]
    }
    """
    typer.echo("Analyzing all schemas to determine parallelization strategy...")

    categorized = {
        "small": [],  # Can process in parallel
        "medium": [],  # Can process in parallel (but fewer workers)
        "large": [],  # Process sequentially
    }

    for schema in schema_list:
        info = inspect_schema(test_db_conn_string, schema, is_local=False)
        size_mb = info["total_size"] / (1024 * 1024)

        schema_info = {
            "schema": schema,
            "size_mb": size_mb,
            "table_count": info["table_count"],
            "total_size": info["total_size"],
            "total_size_pretty": info["total_size_pretty"],
            "tables": info["tables"],
        }

        if size_mb < PARALLEL_BACKUP_THRESHOLD_MB:
            categorized["small"].append(schema_info)
        elif size_mb < LARGE_SCHEMA_THRESHOLD_MB:
            categorized["medium"].append(schema_info)
        else:
            categorized["large"].append(schema_info)

    typer.secho(
        f"Schema analysis complete: {len(categorized['small'])} small, "
        f"{len(categorized['medium'])} medium, {len(categorized['large'])} large",
        fg=typer.colors.GREEN,
    )

    return categorized


def backup_schema_wrapper(
    schema_info: Dict[str, Any],
    test_db_conn_string: str,
    run_dir: str,
    logger: Optional[MigrationLogger] = None,
    completed_operations: Optional[Dict] = None,
) -> tuple[str, str, str]:
    """
    Wrapper to backup a single schema. Returns (schema_name, backup_path, format_type).
    Thread-safe wrapper for backup operations.
    """
    schema = schema_info["schema"]
    size_mb = schema_info["size_mb"]

    # Check if already completed
    schema_backup_key = f"backup_schema:backup_remote:{schema}"
    if completed_operations and schema_backup_key in completed_operations:
        typer.secho(
            f"  ✓ Schema '{schema}' already backed up, skipping...",
            fg=typer.colors.YELLOW,
        )
        # Find existing backup path
        entry = completed_operations[schema_backup_key]
        backup_path = entry.get("file_path", "")
        if backup_path.startswith("remote/"):
            backup_path = os.path.join(run_dir, backup_path)
        else:
            # Try to find the actual backup file
            remote_dir = os.path.join(run_dir, "remote")
            custom_backup = os.path.join(remote_dir, f"{schema}_backup.dump")
            dir_backup = os.path.join(remote_dir, f"{schema}_dir")
            if os.path.exists(dir_backup):
                backup_path = dir_backup
            elif os.path.exists(custom_backup):
                backup_path = custom_backup
            else:
                backup_path = custom_backup  # Default assumption
        return schema, backup_path, "custom"

    # Determine format and backup
    format_type, stats = analyze_schema_for_format(test_db_conn_string, schema, logger)

    try:
        if format_type == "directory":
            backup_path = backup_schema_directory(
                conn_string=test_db_conn_string,
                schema=schema,
                backup_dir=run_dir,
                jobs=calculate_optimal_jobs(size_mb, schema_info["table_count"]),
                logger=logger,
            )
        else:
            backup_path = backup_schema(
                conn_string=test_db_conn_string,
                schema=schema,
                backup_dir=run_dir,
                schema_only=False,
                logger=logger,
            )

        return schema, backup_path, format_type
    except Exception as e:
        typer.secho(f"  ✗ Backup failed for '{schema}': {e}", fg=typer.colors.RED)
        raise


def restore_schema_wrapper(
    schema_info: Dict[str, Any],
    backup_path: str,
    format_type: str,
    logger: Optional[MigrationLogger] = None,
    completed_operations: Optional[Dict] = None,
) -> bool:
    """
    Wrapper to restore a single schema. Returns True if successful.
    """
    schema = schema_info["schema"]

    # Check if already completed
    schema_restore_key = f"restore_schema:restore_local:{schema}"
    if completed_operations and schema_restore_key in completed_operations:
        typer.secho(
            f"  ✓ Schema '{schema}' already restored, skipping...",
            fg=typer.colors.YELLOW,
        )
        return True

    try:
        if format_type == "directory":
            restore_schema_directory(
                backup_dir=backup_path,
                schema=schema,
                jobs=calculate_optimal_jobs(
                    schema_info["size_mb"], schema_info["table_count"]
                ),
                logger=logger,
            )
        else:
            restore_schema(
                backup_file=backup_path,
                schema_only=False,
                logger=logger,
            )
        return True
    except Exception as e:
        typer.secho(f"  ✗ Restore failed for '{schema}': {e}", fg=typer.colors.RED)
        raise


def backup_schema_directory(
    conn_string: str,
    schema: str,
    backup_dir: str,
    jobs: int = 4,
    logger: Optional[MigrationLogger] = None,
) -> str:
    """Backup schema using directory format with parallel jobs"""
    typer.echo(f"Backing up schema '{schema}' using parallel directory format ({jobs} jobs)...")
    
    remote_dir = os.path.join(backup_dir, "remote")
    schema_backup_dir = os.path.join(remote_dir, f"{schema}_dir")
    os.makedirs(schema_backup_dir, exist_ok=True)
    
    try:
        pg_dump_cmd = [
            "pg_dump",
            "-Fd",  # Directory format
            f"-j{jobs}",  # Parallel jobs
            "-n", schema,
            "--no-owner",
            "--no-acl",
            "-f", schema_backup_dir,
            conn_string
        ]
        
        # Run pg_dump
        cmd_str = " ".join([f"'{arg}'" if " " in arg else arg for arg in pg_dump_cmd])
        typer.echo(f"Running: {cmd_str}")
        
        start_time = time.time()
        subprocess.run(
            pg_dump_cmd,
            check=True,
            stderr=subprocess.PIPE,
            text=True,
        )
        
        # Calculate total size of directory
        total_size = 0
        for dirpath, dirnames, filenames in os.walk(schema_backup_dir):
            for filename in filenames:
                filepath = os.path.join(dirpath, filename)
                total_size += os.path.getsize(filepath)
        
        duration = time.time() - start_time
        
        # Log operation
        if logger:
            logger.log_operation(
                operation="backup_schema",
                step="backup_remote",
                status="completed",
                schema=schema,
                file_path=f"remote/{os.path.basename(schema_backup_dir)}",
                file_size_bytes=total_size,
                metadata={"duration_seconds": duration, "format": "directory", "jobs": jobs},
            )
        
        typer.secho(
            f"Schema '{schema}' backed up successfully ({format_bytes(total_size)}, {duration:.1f}s)",
            fg=typer.colors.GREEN,
        )
        return schema_backup_dir
    except subprocess.CalledProcessError as e:
        duration = time.time() - start_time if 'start_time' in locals() else 0
        error_msg = str(e)
        if e.stderr:
            error_msg = f"{error_msg}: {e.stderr}"
        
        # Log failure
        if logger:
            logger.log_operation(
                operation="backup_schema",
                step="backup_remote",
                status="failed",
                schema=schema,
                error=error_msg,
                metadata={"duration_seconds": duration, "format": "directory", "jobs": jobs},
            )
        
        typer.secho(f"Error backing up schema '{schema}': {e}", fg=typer.colors.RED)
        if e.stderr:
            typer.secho(f"Error output: {e.stderr}", fg=typer.colors.RED)
        raise typer.Exit(code=1)


def restore_schema_directory(
    backup_dir: str,
    schema: str,
    jobs: int = 4,
    logger: Optional[MigrationLogger] = None,
):
    """Restore schema from directory format with parallel jobs"""
    typer.echo(f"Restoring schema '{schema}' using parallel directory format ({jobs} jobs)...")
    
    try:
        start_time = time.time()
        
        # Set up environment variables for FK disabling and timeouts
        env = os.environ.copy()
        env["PGOPTIONS"] = (
            "-c session_replication_role=replica "
            "-c statement_timeout=3600000 "
            "-c idle_in_transaction_session_timeout=0 "
            "-c work_mem=262144"
        )
        
        # Restore using pg_restore with parallel jobs
        # Note: pg_restore will create the schema if it doesn't exist (it's in the dump)
        # --clean drops objects before recreating; --if-exists avoids errors if they don't exist
        cmd = [
            "pg_restore"
        ] + build_local_db_connection_args() + [
            f"-j{jobs}",  # Parallel restore
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-acl",
            "--no-tablespaces",
            "-v",
            backup_dir
        ]
        
        # Run pg_restore and check exit code
        # pg_restore may exit with status 1 if schema already exists, but that's okay
        # if the restore otherwise succeeded (tables/data were restored)
        result = subprocess.run(
            cmd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        
        # Check if restore succeeded - schema already existing is acceptable
        stderr_output = result.stderr
        stdout_output = result.stdout
        
        # If exit code is non-zero, check if it's just a schema already exists error
        if result.returncode != 0:
            # Check if the error is just about schema already existing
            schema_exists_error = f'schema "{schema}" already exists' in stderr_output.lower() or \
                                 f'schema {schema} already exists' in stderr_output.lower()
            
            # Check if tables were actually restored (look for successful table processing)
            tables_restored = 'TABLE DATA' in stderr_output or 'finished item' in stderr_output
            
            if schema_exists_error and tables_restored:
                # Schema already exists but restore succeeded - this is okay
                typer.secho(
                    f"  Note: Schema '{schema}' already existed, but restore completed successfully",
                    fg=typer.colors.YELLOW,
                )
            else:
                # Real error occurred
                typer.secho(f"pg_restore error output: {stderr_output}", fg=typer.colors.RED)
                raise subprocess.CalledProcessError(result.returncode, cmd, stdout_output, stderr_output)
        
        duration = time.time() - start_time
        
        # Log operation
        if logger:
            logger.log_operation(
                operation="restore_schema",
                step="restore_local",
                status="completed",
                schema=schema,
                metadata={"duration_seconds": duration, "format": "directory", "jobs": jobs},
            )
        
        typer.secho(
            f"Schema '{schema}' restored successfully ({duration:.1f}s).",
            fg=typer.colors.GREEN,
        )
    except Exception as e:
        duration = time.time() - start_time if 'start_time' in locals() else 0
        
        # Log failure
        if logger:
            logger.log_operation(
                operation="restore_schema",
                step="restore_local",
                status="failed",
                schema=schema,
                error=str(e),
                metadata={"duration_seconds": duration, "format": "directory", "jobs": jobs},
            )
        
        typer.secho(f"Error restoring schema '{schema}'", fg=typer.colors.RED)
        typer.secho(f"Error: {e}", fg=typer.colors.YELLOW)
        raise typer.Exit(code=1)


def find_last_run_dir(backup_dir: str) -> Optional[str]:
    """Find the most recent run directory"""
    if not os.path.exists(backup_dir):
        return None
    
    run_dirs = [
        d for d in os.listdir(backup_dir)
        if os.path.isdir(os.path.join(backup_dir, d)) and d.startswith("run_")
    ]
    
    if not run_dirs:
        return None
    
    # Sort by name (timestamp) descending
    run_dirs.sort(reverse=True)
    return os.path.join(backup_dir, run_dirs[0])


def check_resume_possible(run_dir: str, schema_list: List[str]) -> tuple:
    """Check if resume is possible and return completed operations (schema-level only)"""
    log_file = os.path.join(run_dir, "migration.log")
    
    if not os.path.exists(log_file):
        return False, {}
    
    try:
        logger = MigrationLogger(log_file, "", run_dir)
        completed = logger.get_completed_operations()
        
        # Check if there are any completed schema operations
        has_operations = False
        for key, entry in completed.items():
            operation = entry.get("operation")
            if operation in ("backup_schema", "restore_schema"):
                has_operations = True
                break
        
        # Fallback: reconstruct from files in run_dir if log has been wiped
        if not has_operations:
            remote_dir = os.path.join(run_dir, "remote")
            reconstructed: Dict[str, Dict[str, Any]] = {}
            try:
                if os.path.isdir(remote_dir):
                    for fname in os.listdir(remote_dir):
                        base = fname
                        # Check for custom format backup files
                        if base.endswith("_backup.dump"):
                            schema = base[:-len("_backup.dump")]
                            if not schema_list or schema in schema_list:
                                key = f"backup_schema:backup_remote:{schema}"
                                reconstructed[key] = {
                                    "operation": "backup_schema",
                                    "step": "backup_remote",
                                    "status": "completed",
                                    "schema": schema,
                                    "file_path": f"remote/{base}",
                                }
                        # Check for directory format backups
                        elif base.endswith("_dir") and os.path.isdir(os.path.join(remote_dir, base)):
                            schema = base[:-len("_dir")]
                            if not schema_list or schema in schema_list:
                                key = f"backup_schema:backup_remote:{schema}"
                                reconstructed[key] = {
                                    "operation": "backup_schema",
                                    "step": "backup_remote",
                                    "status": "completed",
                                    "schema": schema,
                                    "file_path": f"remote/{base}",
                                }
                        # Check for schema-only backups (public schema)
                        elif base.endswith("_schema.sql"):
                            schema = base[:-len("_schema.sql")]
                            if not schema_list or schema in schema_list:
                                key = f"backup_schema:backup_remote:{schema}"
                                reconstructed[key] = {
                                    "operation": "backup_schema",
                                    "step": "backup_remote",
                                    "status": "completed",
                                    "schema": schema,
                                    "file_path": f"remote/{base}",
                                }
            except Exception:
                pass

            if reconstructed:
                return True, reconstructed
        
        return has_operations, completed
    except Exception:
        return False, {}


def backup_local_db(run_dir: str, logger: Optional[MigrationLogger] = None) -> Optional[str]:
    """Backup the current state of the local database"""
    typer.echo("Backing up the current state of the local database...")

    # Use local subdirectory within run directory
    local_dir = os.path.join(run_dir, "local")
    os.makedirs(local_dir, exist_ok=True)

    backup_file = os.path.join(local_dir, "postgres_backup.dump")

    try:
        # Use local pg_dump with output redirection
        connection_args = build_local_db_connection_args()
        cmd_parts = ["pg_dump"] + connection_args + ["--format=c"]
        cmd_str = " ".join([f"'{arg}'" if " " in arg else arg for arg in cmd_parts])
        full_cmd = f"{cmd_str} > '{backup_file}'"
        
        start_time = time.time()
        subprocess.run(
            full_cmd,
            shell=True,
            check=True,
            stderr=subprocess.PIPE,
            text=True,
        )
        
        # Get file size and log
        file_size = os.path.getsize(backup_file) if os.path.exists(backup_file) else 0
        duration = time.time() - start_time
        
        # Log operation
        if logger:
            logger.log_operation(
                operation="backup_local_db",
                step="backup_local_database",
                status="completed",
                file_path=f"local/{os.path.basename(backup_file)}",
                file_size_bytes=file_size,
                metadata={"duration_seconds": duration},
            )
        
        typer.secho(
            f"Local database backed up to: {backup_file} ({format_bytes(file_size)}, {duration:.1f}s)",
            fg=typer.colors.GREEN,
        )
        return backup_file
    except subprocess.CalledProcessError as e:
        duration = time.time() - start_time if 'start_time' in locals() else 0
        error_msg = str(e)
        if e.stderr:
            error_msg = f"{error_msg}: {e.stderr}"
        
        # Log failure
        if logger:
            logger.log_operation(
                operation="backup_local_db",
                step="backup_local_database",
                status="failed",
                error=error_msg,
                metadata={"duration_seconds": duration},
            )
        
        typer.secho("Error backing up local database", fg=typer.colors.RED)
        if e.stderr:
            typer.secho(f"Error output: {e.stderr}", fg=typer.colors.YELLOW)
        
        if typer.confirm(
            "Do you want to continue without local backup?", default=False
        ):
            return None
        else:
            raise typer.Exit(code=1)


@app.command()
def main(
    keyvault: str = typer.Option(
        AZURE_KEYVAULT_NAME,
        "--keyvault",
        "-k",
        help="Azure KeyVault name containing database credentials",
    ),
    container: str = typer.Option(
        PODMAN_CONTAINER,
        "--container",
        "-c",
        help="Podman container name running PostgreSQL",
    ),
    host: str = typer.Option(LOCAL_DB_HOST, "--host", help="Local PostgreSQL host"),
    port: int = typer.Option(
        LOCAL_DB_PORT, "--port", "-p", help="Local PostgreSQL port"
    ),
    dbname: str = typer.Option(
        LOCAL_DB_NAME, "--dbname", "-d", help="Local PostgreSQL database name"
    ),
    user: str = typer.Option(
        LOCAL_DB_USER, "--user", "-u", help="Local PostgreSQL username"
    ),
    backup_dir: str = typer.Option(
        BACKUP_DIR, "--backup-dir", "-b", help="Directory to store backups"
    ),
    skip_local_backup: bool = typer.Option(
        False,
        "--skip-local-backup",
        help="Skip backing up local database before migration",
    ),
    schemas: List[str] = typer.Option(
        None,
        "--schema",
        "-s",
        help="Specific schemas to migrate (default: all client schemas)",
    ),
    schema_pattern: Optional[str] = typer.Option(
        None,
        "--schema-pattern",
        help="Pattern to match schemas (e.g., 'c0000[1-5]', 'c0001*', 'c000.*')",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Show what would happen without making any changes",
    ),
    test_connections: bool = typer.Option(
        False,
        "--test-connections",
        help="Only test database connections and exit",
    ),
    inspect: bool = typer.Option(
        False,
        "--inspect",
        help="Show detailed information about schemas (table counts, sizes)",
    ),
    resume: bool = typer.Option(
        False,
        "--resume",
        help="Resume from the last incomplete migration run",
    ),
    resume_from: Optional[str] = typer.Option(
        None,
        "--resume-from",
        help="Resume from a specific run directory (run_YYYYMMDD_HHMMSS)",
    ),
    check_podman: bool = typer.Option(
        False,
        "--check-podman",
        help="Check if Podman container is running (default: assume normal local PostgreSQL)",
    ),
):
    """
    Migrate schemas from a test database to a local development database.

    This script will backup the current state of your local database,
    create required PostgreSQL extensions and roles, then backup and restore
    all client schemas from the test database.
    
    Use --test-connections to verify database access without making changes.
    Use --dry-run to see what would happen without executing the migration.
    Use --inspect to get detailed information about schemas and tables.
    """
    # Update global variables with command line options
    global \
        AZURE_KEYVAULT_NAME, \
        PODMAN_CONTAINER, \
        LOCAL_DB_HOST, \
        LOCAL_DB_PORT, \
        LOCAL_DB_NAME, \
        LOCAL_DB_USER, \
        BACKUP_DIR
    AZURE_KEYVAULT_NAME = keyvault
    PODMAN_CONTAINER = container
    LOCAL_DB_HOST = host
    LOCAL_DB_PORT = port
    LOCAL_DB_NAME = dbname
    LOCAL_DB_USER = user
    BACKUP_DIR = os.path.expanduser(backup_dir)

    # Display header with nice formatting
    typer.secho(
        "\n=== Tribble Database Migration Tool ===", fg=typer.colors.BLUE, bold=True
    )
    if check_podman:
        typer.secho(f"Podman Container: {PODMAN_CONTAINER}", fg=typer.colors.BLUE)
    typer.secho(
        f"Local DB: {LOCAL_DB_USER}@{LOCAL_DB_NAME} ({LOCAL_DB_HOST}:{LOCAL_DB_PORT})",
        fg=typer.colors.BLUE,
    )
    typer.secho(f"KeyVault: {AZURE_KEYVAULT_NAME}", fg=typer.colors.BLUE)
    typer.secho(f"Backup directory: {BACKUP_DIR}", fg=typer.colors.BLUE)
    typer.echo("")

    # Determine run directory early (for new runs) to enable logging
    run_dir = None
    logger = None
    completed_operations = {}
    
    if resume or resume_from:
        # Resume mode: find or use specified run directory
        if resume_from:
            run_dir = os.path.join(BACKUP_DIR, resume_from)
            if not os.path.exists(run_dir):
                typer.secho(f"Error: Run directory not found: {run_dir}", fg=typer.colors.RED)
                raise typer.Exit(code=1)
        else:
            run_dir = find_last_run_dir(BACKUP_DIR)
            if not run_dir:
                typer.secho("No previous run found to resume from.", fg=typer.colors.RED)
                raise typer.Exit(code=1)
        
        # Initialize logger early for resume cases too
        log_file = os.path.join(run_dir, "migration.log")
        run_id = os.path.basename(run_dir)
        logger = MigrationLogger(log_file, run_id, run_dir)
    else:
        # New run: create run directory early
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        run_id = f"run_{timestamp}"
        run_dir = os.path.join(BACKUP_DIR, run_id)
        os.makedirs(run_dir, exist_ok=True)
        os.makedirs(os.path.join(run_dir, "local"), exist_ok=True)
        os.makedirs(os.path.join(run_dir, "remote"), exist_ok=True)
        
        # Initialize logger early for new runs
        log_file = os.path.join(run_dir, "migration.log")
        logger = MigrationLogger(log_file, run_id, run_dir)
        
        typer.secho(f"Created run directory: {run_dir}", fg=typer.colors.GREEN)
        
        # Capture run metadata for new runs
        run_metadata = {
            "config": {
                "local": {
                    "host": LOCAL_DB_HOST,
                    "port": LOCAL_DB_PORT,
                    "user": LOCAL_DB_USER,
                    "dbname": LOCAL_DB_NAME,
                },
                "keyvault": AZURE_KEYVAULT_NAME,
                "container": PODMAN_CONTAINER,
                "backup_dir": BACKUP_DIR,
            },
            "cli_options": {
                "skip_local_backup": skip_local_backup,
                "schemas": schemas,
                "schema_pattern": schema_pattern,
                "dry_run": dry_run,
                "inspect": inspect,
                "resume": resume,
                "resume_from": resume_from,
                "check_podman": check_podman,
            },
        }
        logger.set_run_metadata(run_metadata)

    # Check for required PostgreSQL client tools (now with logger)
    prereqs_result = check_required_tools(logger, check_podman=check_podman)
    
    # Update run metadata with prereqs
    if logger and logger.run_metadata:
        logger.run_metadata["prereqs"] = prereqs_result
        logger.set_run_metadata(logger.run_metadata)

    # Test connection to local database
    typer.echo("Testing connection to local database...")
    try:
        cmd = ["psql"] + build_local_db_connection_args() + ["-c", "SELECT version();"]
        result = run_command(cmd)
        typer.secho("✓ Local database connection successful", fg=typer.colors.GREEN)
        # Display PostgreSQL version
        version_line = [
            line for line in result.split("\n") if "PostgreSQL" in line
        ]
        local_version = None
        if version_line:
            local_version = version_line[0].strip()
            typer.secho(
                f"  Version: {local_version}", fg=typer.colors.BLUE
            )
        if logger:
            logger.log_operation(
                operation="test_connection",
                step="test_local_db",
                status="completed",
                metadata={"version": local_version, "host": LOCAL_DB_HOST, "port": LOCAL_DB_PORT, "dbname": LOCAL_DB_NAME, "user": LOCAL_DB_USER},
            )
    except Exception as e:
        if logger:
            logger.log_operation(
                operation="test_connection",
                step="test_local_db",
                status="failed",
                error=str(e),
                metadata={"host": LOCAL_DB_HOST, "port": LOCAL_DB_PORT, "dbname": LOCAL_DB_NAME, "user": LOCAL_DB_USER},
            )
        typer.secho("✗ Cannot connect to local database", fg=typer.colors.RED)
        typer.secho(
            f"Please verify user {LOCAL_DB_USER} exists and container {PODMAN_CONTAINER} is accessible at {LOCAL_DB_HOST}:{LOCAL_DB_PORT}",
            fg=typer.colors.YELLOW,
        )
        raise typer.Exit(code=1)
    typer.echo("")
    
    # Get test database connection string
    typer.echo("Testing connection to remote database...")
    test_db_conn_string = get_test_db_connection_string()
    
    # Test remote connection
    try:
        cmd = ["psql", test_db_conn_string, "-c", "SELECT version();"]
        remote_result = run_command(cmd)
        typer.secho("✓ Remote database connection successful", fg=typer.colors.GREEN)
        remote_version_line = [
            line for line in remote_result.split("\n") if "PostgreSQL" in line
        ]
        remote_version = None
        if remote_version_line:
            remote_version = remote_version_line[0].strip()
            typer.secho(
                f"  Version: {remote_version}", fg=typer.colors.BLUE
            )
        if logger:
            logger.log_operation(
                operation="test_connection",
                step="test_remote_db",
                status="completed",
                metadata={"version": remote_version, "connection_string": sanitize_connection_string(test_db_conn_string)},
            )
    except Exception as e:
        if logger:
            logger.log_operation(
                operation="test_connection",
                step="test_remote_db",
                status="failed",
                error=str(e),
                metadata={"connection_string": sanitize_connection_string(test_db_conn_string)},
            )
        typer.secho("✗ Cannot connect to remote database", fg=typer.colors.RED)
        typer.secho(
            "Please verify your Azure credentials and network connection",
            fg=typer.colors.YELLOW,
        )
        raise typer.Exit(code=1)
    typer.echo("")
    
    # If test-connections mode, exit here
    if test_connections:
        typer.secho(
            "✅ Connection test complete! Both databases are accessible.",
            fg=typer.colors.GREEN,
            bold=True,
        )
        raise typer.Exit(code=0)

    # Complete logger initialization for resume cases
    if resume or resume_from:
        typer.secho(f"Resuming from: {run_dir}", fg=typer.colors.YELLOW)
        
        # Get list of schemas first for validation
        if schemas:
            schema_list_for_resume = schemas
        else:
            schema_list_for_resume = get_test_db_schemas(test_db_conn_string, logger)
        
        if schema_pattern:
            original_resume_count = len(schema_list_for_resume)
            schema_list_for_resume = filter_schemas_by_pattern(schema_list_for_resume, schema_pattern)
            if logger:
                logger.log_operation(
                    operation="filter_schemas",
                    step="apply_pattern",
                    status="completed",
                    metadata={"pattern": schema_pattern, "original_count": original_resume_count, "filtered_count": len(schema_list_for_resume), "filtered_schemas": schema_list_for_resume},
                )
        
        # Check resume possibility
        can_resume, completed_operations = check_resume_possible(
            run_dir, schema_list_for_resume
        )
        
        if not can_resume:
            typer.secho("Cannot resume: No completed operations found in log.", fg=typer.colors.RED)
            raise typer.Exit(code=1)
        
        # Logger already initialized earlier for resume cases
        
        # Get completed schemas
        completed_schemas = set()
        for key, entry in completed_operations.items():
            if entry.get("operation") == "backup_schema" and entry.get("schema"):
                completed_schemas.add(entry.get("schema"))
        
        typer.secho(
            f"Found {len(completed_schemas)} already completed schemas.",
            fg=typer.colors.BLUE,
        )

    # Get list of schemas to backup from test database
    if schemas:
        schema_list = schemas
        typer.echo(f"Using specified schemas: {', '.join(schema_list)}")
        if logger:
            logger.log_operation(
                operation="discover_schemas",
                step="use_specified_schemas",
                status="completed",
                metadata={"schema_count": len(schema_list), "schemas": schema_list},
            )
    else:
        schema_list = get_test_db_schemas(test_db_conn_string, logger)
        typer.secho(
            f"Found schemas to migrate: {', '.join(schema_list)}", fg=typer.colors.BLUE
        )
    
    # Apply pattern filter if provided
    if schema_pattern:
        original_count = len(schema_list)
        schema_list = filter_schemas_by_pattern(schema_list, schema_pattern)
        typer.secho(
            f"Pattern '{schema_pattern}' matched {len(schema_list)}/{original_count} schemas",
            fg=typer.colors.BLUE
        )
        if not schema_list:
            typer.secho("No schemas matched the pattern!", fg=typer.colors.RED)
            raise typer.Exit(code=1)
        typer.echo(f"Filtered schemas: {', '.join(schema_list)}")
        if logger:
            logger.log_operation(
                operation="filter_schemas",
                step="apply_pattern",
                status="completed",
                metadata={"pattern": schema_pattern, "original_count": original_count, "filtered_count": len(schema_list), "filtered_schemas": schema_list},
            )
    
    # Write initial progress snapshot after schema discovery
    if logger:
        logger.write_progress_snapshot(schema_list, test_db_conn_string)
        logger.write_human_summary(schema_list, test_db_conn_string)
    
    # Inspect mode or dry-run mode
    if inspect or dry_run:
        typer.secho("\n📊 Inspecting Schemas...", fg=typer.colors.BLUE, bold=True)
        typer.echo("This may take a moment...\n")
        
        schema_info = []
        total_size = 0
        total_tables = 0
        
        for schema in schema_list:
            typer.echo(f"Inspecting {schema}...")
            info = inspect_schema(test_db_conn_string, schema, is_local=False)
            schema_info.append(info)
            total_size += info["total_size"]
            total_tables += info["table_count"]
        
        # Display summary
        typer.secho("\n" + "="*80, fg=typer.colors.BLUE)
        typer.secho("📋 MIGRATION PLAN SUMMARY", fg=typer.colors.BLUE, bold=True)
        typer.secho("="*80 + "\n", fg=typer.colors.BLUE)
        
        for info in schema_info:
            typer.secho(f"Schema: {info['schema']}", fg=typer.colors.CYAN, bold=True)
            typer.echo(f"  Tables: {info['table_count']}")
            typer.echo(f"  Total Size: {info['total_size_pretty']}")
            
            if inspect and info['tables']:
                typer.echo("  Top 10 Tables:")
                for i, table in enumerate(info['tables'][:10], 1):
                    row_info = f" (~{table['rows']:,} rows)" if table.get('rows', 0) > 0 else ""
                    typer.echo(f"    {i}. {table['name']}: {table['size']}{row_info}")
                if len(info['tables']) > 10:
                    typer.echo(f"    ... and {len(info['tables']) - 10} more tables")
            typer.echo("")
        
        typer.secho("Summary:", fg=typer.colors.YELLOW, bold=True)
        typer.echo(f"  Total schemas to migrate: {len(schema_list)}")
        typer.echo(f"  Total tables: {total_tables}")
        typer.echo(f"  Total data size: {format_bytes(total_size)}")
        typer.echo(f"  Estimated disk space needed: ~{format_bytes(total_size * 2)} (data + backups)")
        
        # Estimate time
        estimated_minutes = max(5, (total_size / (1024 * 1024 * 100)))  # ~100 MB/min estimate
        typer.echo(f"  Estimated migration time: {int(estimated_minutes)}-{int(estimated_minutes * 1.5)} minutes")
        typer.echo("")
    
    # If dry-run mode, show what would happen and exit
    if dry_run:
        typer.secho("="*80, fg=typer.colors.YELLOW)
        typer.secho("🔍 DRY RUN MODE - No changes will be made", fg=typer.colors.YELLOW, bold=True)
        typer.secho("="*80 + "\n", fg=typer.colors.YELLOW)
        
        typer.secho("The following operations would be performed:\n", fg=typer.colors.CYAN)
        
        step = 1
        if not skip_local_backup:
            typer.echo(f"{step}. Backup local database")
            typer.echo("   → Would save to: ~/tribble_db_backups/local_backup_[timestamp]/")
            step += 1
        
        typer.echo(f"{step}. Create extensions: vector, pg_trgm")
        step += 1
        
        typer.echo(f"{step}. Create/update database roles:")
        typer.echo("   - tribbledev, azuresu, azure_pg_admin, tribble_ro_role, tribble_ro")
        step += 1
        
        typer.echo(f"{step}. Backup public schema from test (schema-only)")
        typer.echo("   → Would save to: ~/tribble_db_backups/migration_[timestamp]/public_schema.sql")
        step += 1
        
        typer.echo(f"{step}. Restore public schema to local database")
        step += 1
        
        # Check which local schemas would be dropped
        try:
            list_schemas_sql = """
            SELECT schema_name 
            FROM information_schema.schemata 
            WHERE (schema_name LIKE 'c%' OR schema_name = 'tribble' OR schema_name = 'evals')
            AND schema_name NOT IN ('public', 'pg_catalog', 'information_schema');
            """
            cmd = ["psql"] + build_local_db_connection_args() + ["-t", "-c", list_schemas_sql]
            local_result = run_command(cmd)
            local_schemas = [s.strip() for s in local_result.split("\n") if s.strip()]
            
            if local_schemas:
                typer.echo(f"{step}. Drop {len(local_schemas)} existing local schemas:")
                for schema in local_schemas:
                    typer.echo(f"   - {schema}")
                step += 1
        except:
            pass
        
        typer.echo(f"{step}. Migrate {len(schema_list)} schemas from test database:")
        for info in schema_info:
            typer.echo(f"   - {info['schema']} ({info['table_count']} tables, {info['total_size_pretty']})")
        
        typer.echo("")
        typer.secho("✅ Dry run complete! No changes were made.", fg=typer.colors.GREEN, bold=True)
        typer.echo("\nTo perform the actual migration, run without --dry-run flag.")
        raise typer.Exit(code=0)
    
    # Process resume logic at schema level
    if resume or resume_from:
        # Track completed schemas
        completed_schemas = set()
        
        for key, entry in completed_operations.items():
            schema = entry.get("schema")
            if entry.get("operation") == "backup_schema" and schema:
                completed_schemas.add(schema)
        
        # Display resume status
        if completed_schemas:
            typer.secho("\n📊 Resume Status:", fg=typer.colors.CYAN, bold=True)
            for schema in schema_list:
                if schema in completed_schemas:
                    typer.echo(f"  {schema}: ✓ Already completed")
            typer.echo("")

    # Backup local database first (unless skipped or resuming)
    local_backup = None
    if not skip_local_backup and not (resume or resume_from):
        typer.secho("\n=== Step 1: Backup Local Database ===", fg=typer.colors.CYAN, bold=True)
        local_backup = backup_local_db(run_dir, logger)
        if local_backup:
            typer.secho(
                f"Local database backed up to: {local_backup}", fg=typer.colors.GREEN
            )
            typer.echo("If the migration fails, you can restore this backup using:")
            restore_cmd = f"pg_restore -h {LOCAL_DB_HOST} -p {LOCAL_DB_PORT} -U {LOCAL_DB_USER} -d {LOCAL_DB_NAME} {local_backup}"
            typer.secho(restore_cmd, fg=typer.colors.YELLOW)
        if logger:
            logger.write_progress_snapshot(schema_list, test_db_conn_string)
            logger.write_human_summary(schema_list, test_db_conn_string)

    # Create local database extensions (skip if already done)
    extensions_key = "create_extensions:create_postgres_extensions"
    if not (resume or resume_from) or extensions_key not in completed_operations:
        typer.secho("\n=== Step 2: Create Extensions ===", fg=typer.colors.CYAN, bold=True)
        create_local_db_extensions(logger)
        if logger:
            logger.write_progress_snapshot(schema_list, test_db_conn_string)
            logger.write_human_summary(schema_list, test_db_conn_string)
    else:
        typer.secho("Extensions already created, skipping...", fg=typer.colors.YELLOW)

    # Create local database roles (skip if already done)
    roles_key = "create_roles:create_database_roles"
    if not (resume or resume_from) or roles_key not in completed_operations:
        typer.secho("\n=== Step 3: Create Database Roles ===", fg=typer.colors.CYAN, bold=True)
        create_local_db_roles(logger)
        if logger:
            logger.write_progress_snapshot(schema_list, test_db_conn_string)
            logger.write_human_summary(schema_list, test_db_conn_string)
    else:
        typer.secho("Roles already created, skipping...", fg=typer.colors.YELLOW)

    # Confirm before proceeding (unless resuming)
    if not (resume or resume_from):
        if not typer.confirm("Ready to proceed with schema migration?", default=True):
            typer.echo("Migration aborted.")
            raise typer.Exit()

    # --- Process public schema ---
    public_backup_key = "backup_schema:backup_remote:public"
    public_restore_key = "restore_schema:restore_local:public"
    
    if not (resume or resume_from) or public_backup_key not in completed_operations:
        typer.secho("\n=== Step 4: Processing Public Schema Objects ===", fg=typer.colors.CYAN, bold=True)
        public_schema_backup_file = backup_schema(
            conn_string=test_db_conn_string,
            schema="public",
            backup_dir=run_dir,
            schema_only=True,
            logger=logger,
        )
    else:
        typer.secho("Public schema backup already completed, skipping...", fg=typer.colors.YELLOW)
        public_schema_backup_file = os.path.join(run_dir, "remote", "public_schema.sql")
    
    if not (resume or resume_from) or public_restore_key not in completed_operations:
        if os.path.exists(public_schema_backup_file):
            restore_schema(backup_file=public_schema_backup_file, schema_only=True, logger=logger)
        else:
            typer.secho("Warning: Public schema backup file not found, skipping restore", fg=typer.colors.YELLOW)
        if logger:
            logger.write_progress_snapshot(schema_list, test_db_conn_string)
            logger.write_human_summary(schema_list, test_db_conn_string)
    else:
        typer.secho("Public schema restore already completed, skipping...", fg=typer.colors.YELLOW)

    # Clear all client schemas at once before importing (only if not resuming)
    if not (resume or resume_from):
        typer.secho("\n=== Step 5: Clearing Existing Client Schemas ===", fg=typer.colors.CYAN, bold=True)
        clear_all_client_schemas(logger)
        if logger:
            logger.write_progress_snapshot(schema_list, test_db_conn_string)
            logger.write_human_summary(schema_list, test_db_conn_string)

    # === PHASE 1: Analyze and categorize schemas ===
    typer.secho("\n=== Step 6a: Analyzing Schemas ===", fg=typer.colors.CYAN, bold=True)
    categorized_schemas = categorize_schemas(schema_list, test_db_conn_string, logger)

    # Display categorization
    typer.echo("\nSchema Categorization:")
    typer.echo(
        f"  Small schemas (< {PARALLEL_BACKUP_THRESHOLD_MB}MB): {len(categorized_schemas['small'])}"
    )
    for s in categorized_schemas["small"]:
        typer.echo(
            f"    - {s['schema']}: {s['total_size_pretty']} ({s['table_count']} tables)"
        )

    typer.echo(
        f"  Medium schemas ({PARALLEL_BACKUP_THRESHOLD_MB}-{LARGE_SCHEMA_THRESHOLD_MB}MB): {len(categorized_schemas['medium'])}"
    )
    for s in categorized_schemas["medium"]:
        typer.echo(
            f"    - {s['schema']}: {s['total_size_pretty']} ({s['table_count']} tables)"
        )

    typer.echo(
        f"  Large schemas (> {LARGE_SCHEMA_THRESHOLD_MB}MB): {len(categorized_schemas['large'])}"
    )
    for s in categorized_schemas["large"]:
        typer.echo(
            f"    - {s['schema']}: {s['total_size_pretty']} ({s['table_count']} tables)"
        )

    # === PHASE 2: Backup all schemas ===
    typer.secho("\n=== Step 6b: Backup Phase ===", fg=typer.colors.CYAN, bold=True)
    typer.echo("Backing up all schemas...\n")

    backup_results = {}  # schema -> (backup_path, format_type)
    total_start_time = time.time()

    # Backup small schemas in parallel
    if categorized_schemas["small"]:
        typer.secho(
            f"Backing up {len(categorized_schemas['small'])} small schemas in parallel...",
            fg=typer.colors.BLUE,
        )

        max_workers = min(MAX_PARALLEL_WORKERS, len(categorized_schemas["small"]))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                executor.submit(
                    backup_schema_wrapper,
                    schema_info,
                    test_db_conn_string,
                    run_dir,
                    logger,
                    completed_operations,
                ): schema_info
                for schema_info in categorized_schemas["small"]
            }

            for future in as_completed(futures):
                schema_info = futures[future]
                try:
                    schema, backup_path, format_type = future.result()
                    backup_results[schema] = (backup_path, format_type)
                    typer.secho(f"  ✓ {schema} backed up", fg=typer.colors.GREEN)
                except Exception as e:
                    typer.secho(
                        f"  ✗ {schema_info['schema']} backup failed: {e}",
                        fg=typer.colors.RED,
                    )
                    typer.secho(
                        f"\nTo resume this migration, run with --resume-from {os.path.basename(run_dir)}",
                        fg=typer.colors.YELLOW,
                    )
                    raise typer.Exit(code=1)

    # Backup medium schemas in parallel (fewer workers)
    if categorized_schemas["medium"]:
        typer.secho(
            f"Backing up {len(categorized_schemas['medium'])} medium schemas...",
            fg=typer.colors.BLUE,
        )
        max_workers = min(MAX_PARALLEL_WORKERS // 2, len(categorized_schemas["medium"]))
        if max_workers > 0:
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = {
                    executor.submit(
                        backup_schema_wrapper,
                        schema_info,
                        test_db_conn_string,
                        run_dir,
                        logger,
                        completed_operations,
                    ): schema_info
                    for schema_info in categorized_schemas["medium"]
                }

                for future in as_completed(futures):
                    schema_info = futures[future]
                    try:
                        schema, backup_path, format_type = future.result()
                        backup_results[schema] = (backup_path, format_type)
                        typer.secho(f"  ✓ {schema} backed up", fg=typer.colors.GREEN)
                    except Exception as e:
                        typer.secho(
                            f"  ✗ {schema_info['schema']} backup failed: {e}",
                            fg=typer.colors.RED,
                        )
                        typer.secho(
                            f"\nTo resume this migration, run with --resume-from {os.path.basename(run_dir)}",
                            fg=typer.colors.YELLOW,
                        )
                        raise typer.Exit(code=1)
        else:
            # Fallback to sequential if no workers available
            for schema_info in categorized_schemas["medium"]:
                schema, backup_path, format_type = backup_schema_wrapper(
                    schema_info,
                    test_db_conn_string,
                    run_dir,
                    logger,
                    completed_operations,
                )
                backup_results[schema] = (backup_path, format_type)

    # Backup large schemas sequentially
    if categorized_schemas["large"]:
        typer.secho(
            f"Backing up {len(categorized_schemas['large'])} large schemas sequentially...",
            fg=typer.colors.BLUE,
        )
        for schema_info in categorized_schemas["large"]:
            schema, backup_path, format_type = backup_schema_wrapper(
                schema_info, test_db_conn_string, run_dir, logger, completed_operations
            )
            backup_results[schema] = (backup_path, format_type)
            typer.secho(f"  ✓ {schema} backed up", fg=typer.colors.GREEN)

    backup_duration = time.time() - total_start_time
    typer.secho(
        f"\n✓ Backup phase complete in {backup_duration / 60:.1f} minutes",
        fg=typer.colors.GREEN,
    )

    # Update progress after backup phase
    if logger:
        logger.write_progress_snapshot(schema_list, test_db_conn_string)
        logger.write_human_summary(schema_list, test_db_conn_string)

    # === PHASE 3: Restore all schemas ===
    typer.secho("\n=== Step 6c: Restore Phase ===", fg=typer.colors.CYAN, bold=True)
    typer.echo("Restoring all schemas...\n")

    restore_start_time = time.time()

    # IMPORTANT: Restore schemas in dependency order:
    # 1. tribble (base schema - no dependencies, everything depends on it)
    # 2. evals (depends on tribble)
    # 3. client schemas c* (depend on tribble)
    BASE_SCHEMA_ORDER = ["tribble", "evals"]  # Order matters!
    BASE_SCHEMAS = set(BASE_SCHEMA_ORDER)
    
    # Separate base schemas from client schemas
    base_schemas_by_name = {}  # schema_name -> (category, schema_info)
    client_schemas_by_category = {"small": [], "medium": [], "large": []}
    
    for cat in ["small", "medium", "large"]:
        for schema_info in categorized_schemas[cat]:
            if schema_info["schema"] in BASE_SCHEMAS:
                base_schemas_by_name[schema_info["schema"]] = (cat, schema_info)
            else:
                client_schemas_by_category[cat].append(schema_info)
    
    # Build ordered list of base schemas to restore (respecting dependency order)
    base_schemas_to_restore = []
    for schema_name in BASE_SCHEMA_ORDER:
        if schema_name in base_schemas_by_name:
            base_schemas_to_restore.append(base_schemas_by_name[schema_name])
    
    # Track which schemas were actually restored
    restored_schemas = set()
    
    # Step 1: Drop base schemas in REVERSE dependency order before restoring
    # This handles the case where evals has FK constraints pointing to tribble
    if base_schemas_to_restore:
        typer.secho(
            "Dropping existing base schemas (in reverse dependency order)...",
            fg=typer.colors.BLUE,
        )
        # Drop in reverse order: evals first (depends on tribble), then tribble
        for schema_name in reversed(BASE_SCHEMA_ORDER):
            if schema_name in base_schemas_by_name:
                typer.echo(f"  Dropping schema '{schema_name}' if exists...")
                drop_sql = f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE;'
                try:
                    cmd = ["psql"] + build_local_db_connection_args() + ["-c", drop_sql]
                    run_command(cmd)
                    typer.secho(f"  ✓ Dropped schema '{schema_name}'", fg=typer.colors.GREEN)
                except Exception as e:
                    typer.secho(f"  ⚠ Could not drop schema '{schema_name}': {e}", fg=typer.colors.YELLOW)
    
    # Step 2: Restore base schemas (sequentially to ensure order)
    if base_schemas_to_restore:
        typer.secho(
            f"Restoring {len(base_schemas_to_restore)} base schemas (tribble, evals)...",
            fg=typer.colors.BLUE,
        )
        for cat, schema_info in base_schemas_to_restore:
            schema = schema_info["schema"]
            if schema not in backup_results:
                typer.secho(
                    f"  ⚠ Skipping {schema} - no backup found", fg=typer.colors.YELLOW
                )
                continue
            
            backup_path, format_type = backup_results[schema]
            typer.secho(f"Restoring base schema {schema}...", fg=typer.colors.BLUE)
            try:
                restore_schema_wrapper(
                    schema_info,
                    backup_path,
                    format_type,
                    logger,
                    completed_operations,
                )
                restored_schemas.add(schema)
                typer.secho(f"  ✓ {schema} restored (base schema)", fg=typer.colors.GREEN)
            except Exception as e:
                typer.secho(f"  ✗ {schema} restore failed: {e}", fg=typer.colors.RED)
                typer.secho(
                    f"\nTo resume this migration, run with --resume-from {os.path.basename(run_dir)}",
                    fg=typer.colors.YELLOW,
                )
                raise typer.Exit(code=1)
    
    # Step 3: Restore small client schemas in parallel (conservative: only 2 at a time)
    small_schemas_to_restore = [
        s
        for s in client_schemas_by_category["small"]
        if s["schema"] in backup_results
        and s["size_mb"] < PARALLEL_RESTORE_THRESHOLD_MB
    ]

    # Track which schemas were actually restored in parallel
    restored_in_parallel = set()

    if small_schemas_to_restore and len(small_schemas_to_restore) > 1:
        typer.secho(
            f"Restoring {len(small_schemas_to_restore)} small schemas in parallel...",
            fg=typer.colors.BLUE,
        )
        max_workers = min(
            2, len(small_schemas_to_restore)
        )  # Conservative: only 2 parallel restores

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                executor.submit(
                    restore_schema_wrapper,
                    schema_info,
                    backup_results[schema_info["schema"]][0],  # backup_path
                    backup_results[schema_info["schema"]][1],  # format_type
                    logger,
                    completed_operations,
                ): schema_info
                for schema_info in small_schemas_to_restore
            }

            for future in as_completed(futures):
                schema_info = futures[future]
                try:
                    future.result()
                    restored_in_parallel.add(schema_info["schema"])
                    typer.secho(
                        f"  ✓ {schema_info['schema']} restored", fg=typer.colors.GREEN
                    )
                except Exception as e:
                    typer.secho(
                        f"  ✗ {schema_info['schema']} restore failed: {e}",
                        fg=typer.colors.RED,
                    )
                    typer.secho(
                        f"\nTo resume this migration, run with --resume-from {os.path.basename(run_dir)}",
                        fg=typer.colors.YELLOW,
                    )
                    raise typer.Exit(code=1)

    # Step 4: Restore remaining client schemas sequentially (medium, large, and small above threshold, plus single small schemas)

    remaining_schemas = []
    for cat in ["small", "medium", "large"]:
        for schema_info in client_schemas_by_category[cat]:
            schema = schema_info["schema"]
            # Skip if already restored in parallel phase or base schema phase
            if schema in backup_results and schema not in restored_in_parallel and schema not in restored_schemas:
                remaining_schemas.append(schema_info)

    if remaining_schemas:
        typer.secho(
            f"Restoring {len(remaining_schemas)} schemas sequentially...",
            fg=typer.colors.BLUE,
        )
        for schema_info in remaining_schemas:
            schema = schema_info["schema"]
            if schema not in backup_results:
                typer.secho(
                    f"  ⚠ Skipping {schema} - no backup found", fg=typer.colors.YELLOW
                )
                continue

            backup_path, format_type = backup_results[schema]

            typer.secho(f"Restoring {schema}...", fg=typer.colors.BLUE)
            try:
                restore_schema_wrapper(
                    schema_info,
                    backup_path,
                    format_type,
                    logger,
                    completed_operations,
                )
                typer.secho(f"  ✓ {schema} restored", fg=typer.colors.GREEN)
            except Exception as e:
                typer.secho(f"  ✗ {schema} restore failed: {e}", fg=typer.colors.RED)
                typer.secho(
                    f"\nTo resume this migration, run with --resume-from {os.path.basename(run_dir)}",
                    fg=typer.colors.YELLOW,
                )
                raise typer.Exit(code=1)

            # Update progress periodically
            if logger and remaining_schemas.index(schema_info) % 5 == 0:
                logger.write_progress_snapshot(schema_list, test_db_conn_string)

    restore_duration = time.time() - restore_start_time
    typer.secho(
        f"\n✓ Restore phase complete in {restore_duration / 60:.1f} minutes",
        fg=typer.colors.GREEN,
    )

    total_duration = time.time() - total_start_time
    typer.echo(f"\nTotal migration time: {total_duration / 60:.1f} minutes")
    typer.echo(f"  Backup: {backup_duration / 60:.1f} minutes")
    typer.echo(f"  Restore: {restore_duration / 60:.1f} minutes")

    # Generate final summary report
    typer.secho("\n=== Generating Summary Report ===", fg=typer.colors.CYAN, bold=True)
    if logger:
        logger.write_progress_snapshot(schema_list, test_db_conn_string)
        logger.write_human_summary(schema_list, test_db_conn_string)
        summary = logger.generate_summary()
    else:
        summary = "Migration completed but no logger available"
    summary_file = os.path.join(run_dir, "migration_summary.txt")
    with open(summary_file, "w") as f:
        f.write(summary)
    
    typer.secho("\n" + "="*80, fg=typer.colors.GREEN)
    typer.secho("==== Migration Complete ====", fg=typer.colors.GREEN, bold=True)
    typer.secho("="*80, fg=typer.colors.GREEN)
    typer.echo(f"\nRun directory: {run_dir}")
    typer.echo(f"Log file: {os.path.join(run_dir, 'migration.log')}")
    typer.echo(f"Progress snapshot: {os.path.join(run_dir, 'progress.json')}")
    typer.echo(f"Human-readable summary: {os.path.join(run_dir, 'migration_summary.md')}")
    typer.echo(f"Legacy summary: {summary_file}\n")
    typer.echo(summary)
    typer.echo("\nYour local database is now set up with the test database schemas.")
    typer.secho(
        "Remember to create a new client in Test exclusively for your local development.",
        fg=typer.colors.YELLOW,
    )


if __name__ == "__main__":
    app()