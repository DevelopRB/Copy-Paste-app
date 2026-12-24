# File Movement & Audit Tracking

This internal tool records when a PDF arrives in a printer folder, which computer saw it, and what happened to it afterwards.

The arrival time is the monitoring agent's clock at the moment it detects the file. It is not the Windows created or modified timestamp. A second timestamp is stored when the copy has finished and the SHA-256 has been calculated. The server stores a third timestamp, in UTC, when it receives the event.

## What you can prove

For a file such as `9789354401234.pdf` copied into `Printer 1` on `Rahul-PC`, the history shows:

- when the agent first saw the file
- when the copy finished and the hash was taken
- the employee username and computer name
- later modification, replacement, rename, move, and deletion

Deleting or replacing the file adds a new event. Older events stay.

## What you cannot prove

If the computer is off, or the agent is not running, nothing is observed during that gap. On the next start the agent records a monitoring gap and marks files it finds as **reconciled**. A reconciled time means "the file was here when monitoring resumed." It is not the original copy time.

The agent is the witness. A short delay between detection and server receipt supports that the event was uploaded while the network was up. A long delay means the event waited in the local queue.

NAS and network shares are watched by the server, not by the printer-folder agent. The first scan of a share is a baseline. Later scans can show that a file or folder appeared, changed, or disappeared, but that clock is when the server noticed it. It becomes a verified arrival time only when the server received a live filesystem notification. The employee and computer on a NAS row are the monitoring service account. A directory listing does not name the person who copied the file.

PDF contents are not uploaded. Only the name, path, size, and SHA-256 are stored.

## Layout

```text
backend/     FastAPI, SQLAlchemy, exports
agent/       Windows folder monitor, local queue, tray app
frontend/    React dashboard
docs/        Architecture, setup, deployment
scripts/     Start and build helpers
```

## First run

See [docs/setup.md](docs/setup.md). The seeded accounts are:

| Username | Password | Role |
|---|---|---|
| admin | ChangeMeNow!123 | Administrator |
| operator | ChangeMeNow!123 | Operator, read and export only |

Change both passwords after the first login. Operators cannot edit printers, users, or history. There is no API that deletes a file event.

## Default server

Backend: `http://127.0.0.1:8000`  
Dashboard: `http://127.0.0.1:5173`

## Installed app and updates

Users can download `FileTrack-Setup` from the GitHub Releases page and run it. Later versions are published as new releases. The installed app shows an update notice and installs the new release without a fresh manual setup. See [docs/release.md](docs/release.md).
