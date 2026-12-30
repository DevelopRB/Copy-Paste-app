# Releases and updates

The public repository is `https://github.com/DevelopRB/Copy-Paste-app`.

## Install

1. Open the latest release on GitHub.
2. Download `FileTrack-Setup-x.y.z.exe`.
3. Run it. The setup finishes outside the running app, installs for the current Windows user, and opens `http://127.0.0.1:8000`. The same release also publishes `FileTrack-Install.exe` and `FileTrack-payload.zip`, which the setup downloads when they are not already beside it.

The database and NAS login stay in `%LOCALAPPDATA%\FileTrack`. An update replaces the program files and leaves that folder in place, so the user does not install from scratch and does not lose history.

Put the NAS username and password in `%LOCALAPPDATA%\FileTrack\.env` after the first start:

```text
NAS_USERNAME=
NAS_PASSWORD=
```

Printer computers download `FileTrackingAgent.exe` from the same release.

## Publish a later update

1. Change the version in `VERSION`, for example `1.0.1`.
2. Commit the change and push `main`.
3. Create and push the matching tag:

```bat
git tag v1.0.1
git push origin v1.0.1
```

The Release workflow builds the Windows installer and publishes the GitHub release.

An installed copy checks GitHub when it starts and every few hours. When a newer release exists, the dashboard shows an update notice. An administrator clicks **Install update**. The app downloads the new setup file. That setup restarts itself outside the running app, then closes File Tracking, installs over the current program, and opens again.

## Build on this computer

```bat
scripts\build_release.ps1
```

The setup file is written to `release\`.
