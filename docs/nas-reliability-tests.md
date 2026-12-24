# NAS reliability checks

Checked on 24 December 2026. The Windows Service named `FileTrackNasMonitor` is not installed: this account is not an administrator, and `sc.exe` returned Access is denied. The monitor is running as a separate process (`launcher.py --nas-monitor`) with a single-instance lock. Installing the service later needs an elevated prompt:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_nas_service.ps1
```

That script sets automatic startup and restart-on-failure recovery.

| Test | Result | How events are classified |
|---|---|---|
| Close the React dashboard | The monitor process stayed up. Heartbeat moved from 11:49:23Z to 11:49:39Z while the API was stopped. | No new file events were created by closing the page. Live notifications remain `LIVE_MONITOR`. |
| Close the browser | Same as closing the dashboard. The browser is only a reader. | No events. |
| Restart FastAPI | API stopped, monitor heartbeat continued, API started again and reported the same monitor. | Events already stored stayed in `nas_events`. New detections after restart use the existing source rules. |
| Restart the monitoring process | Stopped and started the monitor. It resumed `Gyan Publishing House 97881212`, which was still scanning. | Changes found by the resumed walk are `RECONCILIATION`. `detected_at` is the detection time. `last_observed_at` keeps the previous observation. |
| Restart the monitoring computer | Not run. It would power off this machine. The service installer is ready for boot startup once an administrator runs it. | After boot, unfinished scans resume from checkpoints. Those findings are `RECONCILIATION`. |
| Disconnect and reconnect a NAS | Automated test `test_unreachable_share_does_not_delete_and_reconnect_is_reconstructed`. A missing share was left disconnected and existing files stayed present. After it returned, the new file was `RECONCILIATION`. | Disconnect itself is `NAS_DISCONNECTED` / `RECONCILIATION`. Files found after the share returns are `RECONCILIATION`. Live notifications while the share stays reachable are `LIVE_MONITOR`. |
| Disconnect the database temporarily | Automated test `test_queued_event_survives_a_database_write_failure`. A queued `FILE_ADDED` stayed pending while the database commit failed, then was written once the database accepted commits. | The stored row kept `event_source = RECONCILIATION`. |
| Duplicate prevention | Automated test `test_duplicate_queue_drain_does_not_insert_twice`. Draining the same event id again left one `nas_events` row. | Source is unchanged on retry. |

Existing event history was not deleted. The 7 unreachable NAS locations remain configured. A disconnected share is probed lightly; a full walk starts only after the share answers. Permission errors stay in `nas_access_issues` and are not treated as deletions.
