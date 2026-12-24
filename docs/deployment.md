# Deployment

Run the backend and dashboard on one office server. Install the agent on every computer that owns a printer folder.

## Server

1. Install Python 3.12 and Node.js 20.
2. Copy this repository to the server, for example `C:\FileTracking`.
3. Create the virtual environment and install both requirement files, as in [setup.md](setup.md).
4. Choose a long `JWT_SECRET` and an `ENROLLMENT_KEY`.
5. For more than one user at a time, point `DATABASE_URL` at PostgreSQL:

   `postgresql+psycopg://filetrack:password@127.0.0.1:5432/filetrack`

   Install `psycopg[binary]` in that environment. The tables are created on startup. The columns are plain strings, integers, booleans, UTC datetimes, and JSON, so the same models run on SQLite and PostgreSQL.

6. Build the dashboard:

   ```bat
   cd frontend
   npm install
   npm run build
   ```

7. Serve `frontend\dist` from the same host as the API, or keep the Vite preview only for a trial. Put TLS in front of both. Caddy or IIS with a reverse proxy to `127.0.0.1:8000` is enough. Agents must use the `https://` URL in their config once TLS is on.

8. Start the API so it is reachable on the office network:

   ```bat
   set JWT_SECRET=replace-with-a-long-random-string
   set ENROLLMENT_KEY=replace-with-an-enrollment-secret
   set CORS_ORIGINS=https://files.office.local
   .venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```

   Run that command from the `backend` directory, or set the working directory there so `./data/tracking.db` is created in a known place.

Keep a backup of the database. File events are the audit record.

## Agents

Build a single executable on a Windows machine that has the virtual environment:

```bat
scripts\build_agent.bat
```

The executable is `agent\dist\FileTrackingAgent.exe`. Copy it to each printer computer and start it once with the server URL and folder:

```bat
FileTrackingAgent.exe --server https://files.office.local --add-folder "C:\PrinterFolders\Printer 1" --printer "Printer 1" --startup on
```

The token is saved in that user's `%APPDATA%\FileTrackingAgent`. Do not copy `config.json` between computers. Each registration receives its own token.

If the server is unreachable, events remain in `agent.db` and upload when the connection returns. Restarting the agent does not drop the queue. A crash before a clean quit is recorded as a monitoring gap on the next start.

## Roles

Create named accounts in Settings and retire the seeded `admin` and `operator` passwords immediately. Administrators manage printers, folders, and users. Operators can search, open history, and export. Neither role can delete a file event.

## Clock

Keep the office server and the printer PCs on the same time source. Detection time comes from the PC. Server received time comes from the server. A large gap between them is shown as a delayed upload, which is different from a reconciled startup record.
