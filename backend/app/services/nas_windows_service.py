"""Windows Service host for the NAS monitor.

Install from an elevated prompt:
  python -m app.services.nas_windows_service install
  python -m app.services.nas_windows_service start
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

try:
    import servicemanager
    import win32event
    import win32service
    import win32serviceutil
except ImportError as exc:  # pragma: no cover
    raise SystemExit("pywin32 is required to install the NAS monitor service.") from exc


class NasMonitorService(win32serviceutil.ServiceFramework):
    _svc_name_ = "FileTrackNasMonitor"
    _svc_display_name_ = "FileTrack NAS Monitor"
    _svc_description_ = "Monitors configured NAS shares independently of the File Tracking dashboard."

    def __init__(self, args):
        super().__init__(args)
        self._stop = threading.Event()
        self._wait = win32event.CreateEvent(None, 0, 0, None)

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        self._stop.set()
        win32event.SetEvent(self._wait)

    def SvcDoRun(self):
        servicemanager.LogInfoMsg("FileTrack NAS Monitor starting")
        from app.services.nas_service import run_monitor

        thread = threading.Thread(target=run_monitor, args=(self._stop,), name="nas-monitor-service", daemon=True)
        thread.start()
        win32event.WaitForSingleObject(self._wait, win32event.INFINITE)
        thread.join(timeout=8)
        servicemanager.LogInfoMsg("FileTrack NAS Monitor stopped")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(NasMonitorService)
        servicemanager.StartServiceCtrlDispatcher()
    else:
        win32serviceutil.HandleCommandLine(NasMonitorService)
