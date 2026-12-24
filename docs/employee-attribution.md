# Employee attribution assessment

This note records what the current File Tracking app can see, and what Windows Server auditing must supply before a NAS row can name the employee who added or deleted a file.

The NAS monitoring engine stays as it is. Attribution is a separate module. It reads stored NAS events and server audit records. It does not walk the shares and it does not change scan, baseline, or delete detection.

## Current application

| Area | What exists now |
|---|---|
| Backend | FastAPI in `backend/app`. SQLite. NAS monitor is a server thread started from `app.main`. |
| Dashboard login | Users `admin` and `operator`. Passwords are PBKDF2 hashes. JWT bearer tokens. This login is not a Windows employee account. |
| NAS login | `NAS_USERNAME` / `NAS_PASSWORD` in the server `.env`. Used only to read shares. |
| NAS tables | `nas_locations`, `nas_nodes`, `nas_events`, `nas_pending`, `nas_scan_checkpoints`, `nas_access_issues`. |
| NAS event time | `detected_at` is when this app noticed the change. `server_received_at` is when the row was stored. `copy_completed_at` is set after a file is stable. Reconstructed rows are not verified copy times. |
| NAS identity fields | `nas_events.host_user` and `nas_events.host_name` are the monitoring process user and this computer. They are not the employee who used Explorer. |

Printer monitoring is different. The Windows agent runs on the employee PC, so `file_events.employee_username` and `computer_name` come from that PC. NAS monitoring runs on the File Tracking server and only sees the share.

## NAS to server mapping

Checked from the 28 configured locations on 24 Dec 2026:

| Server | Locations | Share roots seen |
|---|---|---|
| `publishing` (`192.168.2.216`) | 15 | `\\publishing\gph\...`, `\\publishing\GPHNEW\...` |
| `publishing2122` (`192.168.2.142`) | 12 | `\\publishing2122\Public\PUBLISHING DATA\...` |
| `wdmycloudex4` | 1 | `\\wdmycloudex4\facsimilepublisher\978935298` |

`publishing` and `publishing2122` are separate Windows servers. `wdmycloudex4` is outside the two confirmed audit servers. Its rows stay unattributed.

Server names in UNC paths differ only by case (`Publishing`, `PUBLISHING2122`). Attribution compares them case-insensitively.

## What the share listing cannot supply

A directory listing shows that a path appeared, changed, or disappeared. It does not include:

- the Windows user who made the change
- that user's SID
- the employee PC name
- the employee PC IP address

A check of a file on `\\publishing2122\Public\PUBLISHING DATA\FACSIMILE_PUBLISHER\Facsimile_Publisher_978936158` returned owner SID `S-1-5-21-2122760288-881170616-4077346287-2000`. The folder had the same owner. This PC could not translate that SID to a name. File owner is not used as employee identity.

The current NAS rows for `new test status.xlsx` store `host_user=abhis` and `host_name=Asus_Tuf`. That is the monitoring computer. It must not be shown as the employee.

## Four identities

These stay in separate fields:

| Identity | Meaning | Source |
|---|---|---|
| Monitoring computer | The PC running File Tracking | `nas_events.host_name` / `host_user` |
| NAS server | `publishing` or `publishing2122` | UNC host of the NAS location |
| Employee | The Windows user who performed the operation | Security audit SubjectUserName, SubjectDomainName, SubjectUserSid |
| Source computer | The PC that opened the share | 5145 IP address, and a computer name only when the audit record supplies one |

The dashboard names an employee only when attribution status is `VERIFIED`.

## Server-side information required

On each Windows file server:

1. Audit File System success events, and Audit Detailed File Share or File Share success events.
2. A SACL on the monitored folders for the employee accounts, covering write, append, delete, and delete-child. Read-only access is collected only when needed to correlate a handle. It is not treated as a modification.
3. Security log retention large enough that events are forwarded before the log wraps.
4. Windows Event Forwarding from `publishing`, and later from `publishing2122`, to the collector. The collector reads the forwarded log. The browser never opens the Security log.
5. An account that can read the forwarded events. The share account `view` is not that account.

From this PC on 24 Dec 2026, remote Security log queries failed with "The RPC server is unavailable", and the Windows Event Collector service was stopped. Until forwarding or another approved collection path works, new NAS rows stay `PENDING_AUDIT`.

## Event IDs

| Event | Use |
|---|---|
| 4663 | File-system access. The access mask decides read, write, or delete. A 4663 is not automatically a modification. |
| 4660 | Object deleted. Correlated with the earlier 4663 on the same server and handle. |
| 5145 | Detailed share access. Supplies share name, relative path, access mask, user, and source IP when present. |
| 1102 | Security log cleared. Recorded as a collection gap. |

Raw event XML is stored with the parsed fields.

## Attribution results

| Status | Meaning |
|---|---|
| `VERIFIED` | Exactly one Windows SID matches the server, path, operation, and time window. |
| `AMBIGUOUS` | More than one SID could have performed the operation. No employee is chosen. |
| `UNKNOWN` | Audit collection for that server has succeeded, and no matching write or delete record was found. |
| `PENDING_AUDIT` | Audit records for that server are not available yet. |

Historical NAS times are not rewritten. The audit timestamp is stored beside the NAS detection time.

## publishing first

Live validation starts on `publishing` only, with two employee accounts and two computers:

1. Copy a PDF
2. Delete a PDF
3. Rename a PDF
4. Modify an existing file
5. Move a file
6. Create a folder
7. Delete a folder

`publishing2122` stays out of collection until that comparison succeeds. This assessment does not mark that validation complete. The servers were not reachable for Security log collection from this PC.
