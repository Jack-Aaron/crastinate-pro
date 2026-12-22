# Crastinate Pro

A Linux terminal to-do app for people who know they're going to put things off.

```bash
crast prob "Put up the shelf" "in 1 hour"
crast what
crast punt
```

That last command moves today's outstanding reminders to tomorrow, keeping their times. Paused tasks, unscheduled tasks and suspended clumps stay put.

![Example Crastinate Pro terminal output](docs/terminal.png)

## Install

The initial desktop target is Ubuntu 24.04 or newer with GNOME and a systemd user session. Run the installer as your regular user. It copies three scripts into `~/.local/bin`, installs user units in `~/.config/systemd/user` and enables a timer that checks once per minute.

```bash
sudo apt install git python3 python3-gi libnotify-bin zenity libglib2.0-bin util-linux
git clone https://github.com/Jack-Aaron/crastinate-pro.git
cd crastinate-pro
bash install.sh
export PATH="$HOME/.local/bin:$PATH"
crast omg
```

To try the CLI without setting up notifications, use `bash install.sh --cli-only` in place of the normal install step. This requires Linux, Bash, Python 3.10+ with SQLite, GNU coreutils and flock. It leaves any existing timer alone. If your shell can't find crast after reopening the terminal, add the PATH line above to your shell profile.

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

Run `crast omg` or `crast clump help` for more. Dates use your local clock and GNU date syntax.

## Local data and removal

The SQLite database in `~/.local/share/crast/crast.db` contains tasks and undo history. It is unencrypted. Task text can also appear in shell history and desktop notifications. Deleting a task can leave it in undo history.

To remove the program and keep your data, run the following as your own user. Skip the systemd commands for a CLI-only installation.

```bash
systemctl --user disable --now crast.timer
systemctl --user stop crast.service 'crast-notify@*.service'
rm -f ~/.config/systemd/user/crast{.timer,.service,-notify@.service}
systemctl --user daemon-reload
rm -f ~/.local/bin/crast{,-local,-bundles.py}
```

## Contributing

Windows and macOS ports are welcome. See [open issues](https://github.com/Jack-Aaron/crastinate-pro/issues) to coordinate or report a bug. Please include your OS, desktop and steps to reproduce with fictional tasks.

Run `bash tests/smoke.sh`, `bash tests/notify.sh`, `bash tests/whenever.sh`, `bash tests/status.sh` and `bash tests/batch.sh` from the repository. All five use temporary home directories. The notification suite simulates the D-Bus notification transport and desktop actions. Please also check notifications on a real desktop when changing them.

[MIT license](LICENSE)

## Merge tasks

```bash
crast nacho 3 4 5
crast nacho 3 4 --edit
crast hmm 3 --info
```

The first thing keeps its title, status, clump and schedule. Each other task's title, original date and notes are appended in order. Confirm with **y** to remove the source reminders and release their numbers. A paused destination stays paused. An unscheduled destination stays unscheduled. Use `crast oops --last` immediately to reverse the whole change.

With `--edit`, review the combined notes before confirming. Use `hmm THING --info` to edit notes separately. Both use a local temporary file and your VISUAL or EDITOR setting, defaulting to nano. Use a blocking editor, such as `EDITOR="code --wait"`. Decline the final prompt to discard edits. Ordinary edit preserves multiline notes.
