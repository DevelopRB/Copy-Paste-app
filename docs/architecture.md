# Architecture

This system answers one dispute: when a PDF showed up in a printer folder, which computer saw it, and what happened to it afterwards.

It does **not** treat Windows created/modified timestamps as arrival times. The monitoring agent records the clock time when it first sees the file, then a second clock time when the file size has stayed stable and the file can be read. The server records a third time when the event arrives.

## Components

```text
Employee PC                         Office server
┌─────────────────────┐             ┌──────────────────────┐
│ Monitoring agent    │  HTTPS/HTTP │ FastAPI              │
│  Watchdog + queue   │────────────▶│  SQLite (now)        │
│  Local SQLite queue │             │  PostgreSQL-ready    │
└─────────────────────┘             └──────────┬───────────┘
                                               │
                                    ┌──────────▼───────────┐
                                    │ React dashboard      │
                                    └──────────────────────┘
```

One agent runs on each computer that owns printer folders. Agents push events. The dashboard only reads them, plus administrative changes to printers, folders, and users.

## What is stored

| Table | Role |
|---|---|
| `users` | Dashboard logins. Roles: `admin`, `operator`. |
| `agents` | One row per installed agent. Token is stored only as a SHA-256 hash. |
| `printers` | Logical printer names. |
| `monitored_folders` | Paths assigned to a printer and an agent. |
| `files` | Current occupant of a folder path. Updated in place. |
| `file_events` | Append-only history. Primary key is the agent-generated event id, so retries cannot duplicate a row. |
| `audit_logs` | Administrative changes. File events are never deleted from here either. |

The agent has its own SQLite database (`agent_sync_queue` plus a file snapshot). That queue is the durability boundary when the server is unreachable.

`files` is allowed to change (current hash, current status). `file_events` is not. A replacement adds a new event. The previous hash remains on the previous event.

## Three clocks

| Clock | Meaning |
|---|---|
| `detected_at` | Agent first observed the file entering or changing. |
| `copy_completed_at` | Agent confirmed size stability and could read the file, then hashed it. |
| `server_received_at` | Backend commit time. Independent of the PC clock when the network is up. |

Startup reconciliation uses `timestamp_source = reconciliation` and `monitoring_reliable = false`. Those rows prove only that the file was present when monitoring resumed. They do not prove the original copy moment.

A live event that sits in the local queue and uploads later keeps `timestamp_source = live`. The dashboard shows the upload delay (`server_received_at - detected_at`) so a late sync is not confused with a reconstructed time.

## Trust boundary

The agent is the observer. A powered-off PC or a stopped agent creates a gap, which the agent records as `MONITORING_GAP` on the next start. Server receipt time corroborates live events only when the delay is short.

PDF bytes are not uploaded. The SHA-256 is the content identity.

## Portability

SQLAlchemy models use portable types: string UUIDs, timezone-aware UTC datetimes, and JSON. SQLite is the default URL. Point `DATABASE_URL` at PostgreSQL later without rewriting the event model.

## NAS and network shares

NAS locations are separate from printer folders. An administrator saves the full UNC path, for example `\\FP2026\Data`. A background worker on the server walks that tree recursively. Dashboard requests only read stored rows.

The first completed walk is a baseline. Files already on the share do not become `FILE_ADDED` events. Later walks compare the tree with `nas_nodes`. New, missing, resized, and retimed items become events with `event_source = RECONCILIATION` and `verification_status = reconstructed`. Those timestamps mean “the server noticed this on a scan.” They are not historical arrival times.

Where Windows delivers filesystem notifications, the same worker records `LIVE_MONITOR` and `verification_status = observed`. A scan does not create a second event for a change that was already observed live. If a share cannot be opened, it is marked disconnected, its snapshot is left in place, and other shares keep scanning. After it returns, the next walk reconstructs what changed during the gap.

Hashes are calculated only after a new or changed file keeps the same size for the configured stable interval, or when the size or modified time differs from the snapshot. Unchanged files are not hashed again. A file that is still copying does not stop the scan of other folders.

NAS events live in `nas_events` and are append-only from the normal API. Printer-folder events are unchanged.

## Authentication

- People: username and PBKDF2 password hash, JWT bearer token, role checks on writes.
- Agents: random token issued once at registration, presented in `X-Agent-Token`.
- Operators can read and export. They cannot change printers, folders, users, or history.
- There is no API to delete a file event.
