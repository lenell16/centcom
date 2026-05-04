# centcom-ts

A personal command center — a centralized home for AI agent skills, developer utility scripts, and workflow tooling.

This repo started as a TypeScript MCP server and was refactored into a skill-based structure. Rather than exposing tools over a protocol, it serves as a living library of reusable skills for AI coding agents (Cursor, Claude, etc.) and standalone scripts for day-to-day dev work.

## Structure

```
centcom-ts/
├── skills/          # Agent skills (SKILL.md files read by AI agents)
└── scripts/         # Standalone utility scripts
```

### `skills/`

Markdown-driven skills that AI agents can read and follow to perform specific tasks. Each skill lives in its own directory with a `SKILL.md` file.

| Skill | Description |
|---|---|
| `migrate-to-viteplus` | End-to-end migration from Turborepo + TanStack Start to the Vite+ toolchain (Oxlint, Oxfmt, `vp` CLI, TypeScript 6, pnpm 10) |

### `scripts/`

Standalone utility scripts for local development.

| Script | Description |
|---|---|
| `pg-tunnel.sh` | SSH tunnel manager for PostgreSQL. Supports multiple named environments via a config file, with connection health checks and auto-reconnect. |
| `pg-tunnel.conf.example` | Example config for `pg-tunnel.sh` — copy to `pg-tunnel.conf` and fill in your environment details. |
| `tribble-db-migrations.py` | Migrates PostgreSQL schemas from a remote test database to a local dev database. Handles intelligent parallelization, resume-on-failure, and structured logging. |
| `tribble-db-migrations.md` | Reference docs for `tribble-db-migrations.py`. |

## Adding a Skill

1. Create a directory under `skills/` named after the skill.
2. Add a `SKILL.md` with a YAML front matter block (`name`, `description`) and the full instructions the agent should follow.
3. Reference it from `AGENTS.md` or your IDE's agent config so it's discoverable.

## Adding a Script

Drop it in `scripts/`. If it needs companion config, include a `.example` file and add the real config path to `.gitignore`.
