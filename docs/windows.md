# Windows build and acceptance testing

## Run the source CLI safely

Use a new PowerShell session in the repository. These settings apply only to this session. Both are needed for an isolated Windows run. They bypass the installed database and disable desktop delivery.

```powershell
$env:CRAST_DEV_ISOLATED = '1'
$env:CRAST_TEST_DIR = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
python bin/crast k "Try crast"
python bin/crast what
python -m unittest discover -s tests -v
```

The same variables work on Linux with a temporary directory and `python3`. Linux shell regressions set their own temporary HOME. Never aim the test directory at an installed application directory.

## Build

Use a Windows x64 build machine with Python 3.12 including Tcl/Tk, and Inno Setup 6.3 or newer in its default location or on PATH. From the root of the checkout, in a development environment, run the following.

```powershell
.\windows\build.ps1
```

The workflow uses the same build. The output is `dist\Crastinate-Pro-Setup.exe`. The build stages the standard CPython 3.12 runtime, including Tcl/Tk, alongside the application source and command launcher. The CLI uses python.exe and the background worker uses pythonw.exe. Inno Setup packages that directory into one per-user installer. Copying the command launcher alone does not install its runtime, shortcuts or toast registration. Signing and publication are separate release steps.

## How delivery works

- A Startup shortcut launches a windowless process at sign-in. A per-user file lock prevents duplicate workers. Each minute it checks for an active, unlocked session and queries SQLite for overdue work. The worker catches up after unlock or sleep. The daily summary waits for recent input. Signing out ends delivery. If the worker exits unexpectedly, launch Crastinate Pro from Start or sign in again.
- [Task Scheduler supports interactive tokens](https://learn.microsoft.com/en-us/windows/win32/taskschd/security-contexts-for-running-tasks). The Startup shortcut keeps the worker in the interactive user's session and avoids task registration, account credentials and battery-specific task settings. No Windows service is installed.
- A Start menu shortcut supplies the [application identity for desktop toasts](https://learn.microsoft.com/en-us/uwp/api/windows.ui.notifications.toastnotificationmanager). The worker invokes Windows PowerShell without loading profiles. Notification text travels as data on standard input. No task text is evaluated as code. Toast tags use permanent reminder IDs, so replacement and [history removal](https://learn.microsoft.com/en-us/uwp/api/windows.ui.notifications.toastnotificationhistory.remove) survive reuse of display numbers.
- The per-user `crastinate-pro:` handler accepts only a fixed action, permanent ID and random token. Actions recheck the delivery timestamp, due date and suspension state. Editing, pausing, completing or deleting a notified reminder invalidates the previous action. A removal failure can leave an inert card. The Windows snooze dialog accepts a duration or a custom time. Linux uses a list and a custom entry.
- Windows can suppress banners or truncate long notes and summaries. **deets** opens the reminder details. Delivery means the notification API accepted the toast. There is no read receipt. A rejected send leaves the task pending. Windows uses the system time zone. Command Prompt and older PowerShell versions may render redirected UTF-8 text differently from the interactive console.
- Setup registers shortcuts, the protocol and a user PATH entry. Removal stops the worker, attempts to clear its toast history and leaves the data folder intact. Close any action or editor dialogs before upgrading or uninstalling.

## Automated coverage

The shared suite exercises the CLI in subprocesses and uses isolated SQLite databases, historical fixtures, simultaneous writers, mocked desktop transports and simulated actions. The DST zone-switch test runs on Linux. Windows CI also constructs a WinRT toast without sending it. A disposable GitHub-hosted runner builds, installs, upgrades and removes the package, checks registration and both shells, and runs the worker with delivery disabled. Installer tests change that runner's user settings and must stay on disposable runners.

## Desktop acceptance checklist

Use a fresh standard-user Windows 10 or 11 x64 test profile or a disposable VM. Use a separate normal terminal session without the isolation variables above. Keep all test tasks fictional.

1. Install the artifact and reopen PowerShell and Command Prompt. Check `where.exe crast` and `crast omg` in both. Confirm no elevation request and one background worker. Check `crast k "Café 雪"` and `crast what`.
2. Add three tasks with `crast prob "Test A" "in 1 minute" "Tea & toast"`, changing the title each time. Check the buttons on the resulting cards. Open **deets**, snooze another for 10 minutes and complete the third with **noice**. Verify `crast what all` and `crast oops --last`.
3. With a fresh toast visible, run `crast later ID` using its number. Check that the card disappears. Run `crast ugh ID "in 1 minute"` and check for a single replacement. Complete it, reuse the number and verify an old card cannot change the new task.
4. Lock the session before another reminder is due. Unlock at least three minutes later and check for one **MISSED** card. Repeat across sleep and sign-out/sign-in. Check the daily overview appears at most once per local day. Verify a suspended clump stays quiet.
5. Uninstall from Settings. Confirm the worker, shortcuts, command in a new terminal and protocol registration are gone. Check the database remains, then reinstall and verify the tasks and undo history.
