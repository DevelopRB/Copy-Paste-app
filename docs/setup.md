# Setup

Use Windows with Python 3.12 and Node.js 20 or newer.

## 1. Python environment

From the repository root:

```bat
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt -r agent\requirements.txt -r desktop\requirements.txt
```

## 2. Backend

```bat
scripts\start_backend.bat
```

The API listens on `http://127.0.0.1:8000`. SQLite is created at `backend\data\tracking.db`.

Set environment variables before startup when you move beyond a single machine:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | SQLAlchemy URL. Default is SQLite. Use a PostgreSQL URL later without changing the event model. |
| `JWT_SECRET` | Long random string for dashboard tokens. |
| `ENROLLMENT_KEY` | If set, an agent must send it in `X-Enrollment-Key` to register. |
| `CORS_ORIGINS` | Comma-separated dashboard origins. |
| `FILETRACK_ENROLLMENT_KEY` | Same key, read by the agent. |

## 3. Dashboard

```bat
scripts\start_frontend.bat
```

Open `http://127.0.0.1:5173` and sign in. Change the seeded passwords under Settings.

## 4. Agent on a printer computer

```bat
.venv\Scripts\python.exe agent\main.py --server http://SERVER:8000 --add-folder "C:\Users\Rahul\Desktop\Printer 1" --printer "Printer 1"
```

Add `--headless` to skip the tray icon. Add `--startup on` to register the agent for the current Windows user at logon.

The tray icon shows connection, last sync, queue depth, and folder count. Settings can add folders with a folder browser and a printer name.

Agent state is stored in `%APPDATA%\FileTrackingAgent`:

- `config.json` for the server URL, token, and folders
- `agent.db` for the event queue and the last confirmed file snapshot
- `agent.log`

Copy a PDF into a monitored folder. The dashboard File Activity page should show it after the file size has stayed still for about two seconds and the agent has reached the server. Search the filename or the ISBN inside it, then open File History.

## Tests

```bat
scripts\run_tests.bat
```
