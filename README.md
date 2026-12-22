# Crastinate Pro

A terminal to-do app for people who know they're going to put things off. Runs locally on Linux and Windows.

```bash
crast prob "Put up the shelf" "in 1 hour"
crast what
crast punt
```

That last command moves today's outstanding reminders to tomorrow, keeping their times. Paused tasks, unscheduled tasks and suspended clumps stay put.

![Example Crastinate Pro terminal output](docs/terminal.png)

## Install

### Windows 10 and 11, x64 preview

The Windows port is awaiting native desktop acceptance testing. No release has been published by this change. A successful [GitHub Actions run](https://github.com/Jack-Aaron/crastinate-pro/actions) produces the **Crastinate-Pro-Windows-x64** artifact. Download it from a trusted build, extract the ZIP and run **Crastinate-Pro-Setup.exe** as your regular user. Preview builds are unsigned. See [Windows builds and desktop checks](docs/windows.md) for details.

Setup installs the CLI and a background worker under `%LOCALAPPDATA%\Programs\Crastinate Pro`, updates your user PATH and starts reminders at sign-in. Python is bundled. No administrator access, WSL, Unix shell or manual PATH changes are required. Close and reopen your terminal application, then try these commands in PowerShell or Command Prompt.

```powershell
crast omg
crast prob "Test notification" "in 1 minute"
crast what
```

Keep the desktop unlocked for two minutes. Look for **deets**, **snooze** and **noice**. Notifications use Windows PowerShell 5.1 and Windows Runtime. Disabled notifications, Do Not Disturb, Startup settings or workplace policy can affect delivery. Launch **Crastinate Pro** from Start to restart the worker. Check `%LOCALAPPDATA%\Crastinate Pro\worker.log` for errors.

### Linux

The desktop target is Ubuntu 24.04 or newer with GNOME and a systemd user session. Run the installer as your regular user. It copies the CLI, desktop helper and shared Python package into `~/.local/bin`, installs user units in `~/.config/systemd/user` and enables a timer that checks once per minute.

```bash
sudo apt install git python3 python3-gi libnotify-bin zenity libglib2.0-bin util-linux
git clone https://github.com/Jack-Aaron/crastinate-pro.git
cd crastinate-pro
bash install.sh
export PATH="$HOME/.local/bin:$PATH"
crast omg
```

To try the CLI without setting up notifications, use `bash install.sh --cli-only` in place of the normal install step. This requires Linux, Bash, Python 3.10+ with SQLite, and GNU coreutils. It leaves any existing timer alone. If your shell can't find crast after reopening the terminal, add the PATH line above to your shell profile.

For a desktop check, run `crast prob "Test notification" "in 1 minute"` and stay logged in with the screen unlocked for two minutes. Try snooze or noice. If no notification appears, check `systemctl --user status crast.timer` and `journalctl --user -u crast.service -n 30`. Notification actions depend on the desktop. The daily overview uses GNOME's idle monitor.

## Using crast

Crastinate Pro uses a deliberately unserious command vocabulary.
Conventional command names remain supported as aliases.

### Putting things off indefinitely

```bash
crast k "Clean garage"
crast k "Call dentist" "Ask about insurance"
crast prob "Organize photos" whenever
crast what whenever
crast ugh 1 "next friday 3pm"
```

Tasks with the `whenever` status have no scheduled date and do not
generate notifications. They remain visible in your task list until
you schedule, complete or delete them.

Unlike paused tasks, unscheduled tasks have no previous scheduling
commitment. Use `ugh` (also `resume` or `schedule`) to assign a date.
Future scheduled tasks display the status `finna`.

### Status vocabulary

| Status | Meaning |
| --- | --- |
| `finna` | Scheduled for the future |
| `now` | Due, not yet notified |
| `panic` | Due, notification delivered |
| `not now` | Individually paused |
| `whenever` | Unscheduled |
| `can't even` | Suspended clump or member |
| `noice` | Completed |

Completed reminders can be viewed with `crast what all`.
Use `crast what paused` to find paused reminders and suspended clumps.

### Command reference

Run `crast what` to find the current task IDs. IDs are reused after completion or deletion. The examples below are independent.

| Command | Effect |
| --- | --- |
| `crast prob "Buy coffee" "tomorrow 9am" "Get filters too"` | Schedule a reminder with optional details |
| `crast k "Clean garage"` | Create an unscheduled task |
| `crast what whenever` | List unscheduled tasks |
| `crast ugh 2 "tomorrow 9am"` | Schedule an unscheduled or paused task |
| `crast later 2` | Pause an individual task |
| `crast nah 2 5 8` | Discard one or more tasks in a single reversible operation |
| `crast what 2` | Read a task's details |
| `crast hmm 2` | Edit a task |
| `crast nacho 2 5 8` | Merge tasks 5 and 8 into task 2 |
| `crast snooze 2 30m` | Postpone it with automatic spacing. Add `--exact` to skip spacing |
| `crast punt 2` | Move one task to tomorrow |
| `crast punt --all` | Include earlier overdue tasks in today's punt |
| `crast bruh` | Preview spacing changes. Use `crast bruh --apply` to save |
| `crast clump create "The shelf" 4 5 6` | Group reminders under a named clump |
| `crast later C1` | Suspend a clump |
| `crast ugh C1` | Review expired times and resume |
| `crast declump C1` | Dissolve the group and keep the tasks |
| `crast noice 2` | Complete one task |
| `crast oops --last` | Undo the latest recorded change |
| `crast oops` | Pick a completed reminder to restore |

Run `crast omg` or `crast clump help` for more.

### Dates and times

Both platforms use your local clock. Quote dates with spaces. Try `10m`, `2h`, `in 1 day`, `2 hours from now`, `3pm`, `14:30`, `tomorrow morning` (9am), `tomorrow 9am`, `next friday 3pm`, `2035-04-25 15:00` or `04/25/2035 15:00`. A clock time that has already passed rolls forward to tomorrow, except during strict clump review. Hours and minutes are elapsed time. Days and punts keep local wall time across daylight-saving changes. Schedules are stored as absolute Unix timestamps. Changing time zones changes how they display.

Linux also accepts other GNU `date -d` expressions. Windows uses the shared English parser and does not support the full GNU grammar. The CLI rejects invalid or past times. Use `NO_COLOR` to disable terminal colors.

## Local data and removal

The unencrypted SQLite database contains tasks and undo history. Linux keeps it in `~/.local/share/crast/crast.db`. Windows uses `%LOCALAPPDATA%\Crastinate Pro\crast.db`. Task text can also appear in shell history and notifications. Deleting a task can leave it in undo history. There is no cloud sync.

The port uses the existing schema and both historical undo formats. No conversion is needed. When moving data, close Crastinate Pro and stop reminders on both computers first. Use a SQLite backup and keep an untouched copy. Transfer only the database to a fresh profile. Desktop notification state and action tokens belong to the original computer. Use `crast what` to review any `panic` tasks and reschedule them with `snooze` if needed.

**Windows** users can remove Crastinate Pro through Settings → Apps → Installed apps. **Linux** users can run `bash uninstall.sh` from the checkout, or `bash uninstall.sh --cli-only` for a CLI-only install. Both uninstallers keep tasks and history.

## Merge tasks

```bash
crast nacho 3 4 5
crast nacho 3 4 --edit
crast hmm 3 --info
```

The first thing keeps its title, status, clump and schedule. Each other task's title, original date and notes are appended in order. Confirm with **y** to remove the source reminders and release their numbers. A paused destination stays paused. An unscheduled destination stays unscheduled. Use `crast oops --last` immediately to reverse the whole change.

With `--edit`, review the combined notes before confirming. Use `hmm THING --info` to edit notes separately. Both use a local temporary file and your VISUAL or EDITOR setting, defaulting to nano on Linux or Notepad on Windows. Use a blocking editor, such as `EDITOR="code --wait"`. Decline the final prompt to discard edits. Ordinary edit preserves multiline notes.

## Contributing

Run `python -m unittest discover -s tests -v` with Python 3.10+ on either platform (use `python3` on Linux). Run `for test in tests/*.sh; do bash "$test" || exit 1; done` as an ordinary Linux user for the original Bash regressions and the installation test. These suites use temporary data and simulate desktop delivery. The Windows-only WinRT test constructs a toast without showing it.

For development, use the [isolated CLI instructions and acceptance checklist](docs/windows.md). Running the source CLI without isolation uses the same data as the installed app. When reporting a bug, include the OS, desktop and steps to reproduce with fictional tasks.

[MIT license](LICENSE)
