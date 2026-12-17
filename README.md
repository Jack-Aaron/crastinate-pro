# Crastinate Pro

A Linux terminal to-do app for people who know they're going to put things off.

```bash
crast add "Put up the shelf" "in 1 hour"
crast show
crast punt
```

That last command moves today's outstanding reminders to tomorrow, keeping their times. Paused tasks and suspended bundles stay put.

![Example terminal output with active reminders, a shelf project and one paused task](docs/terminal.png)

## Install

The initial desktop target is Ubuntu 24.04 or newer with GNOME and a systemd user session. Run the installer as your regular user. It copies three scripts into `~/.local/bin`, installs user units in `~/.config/systemd/user` and enables a timer that checks once per minute.

```bash
sudo apt install git python3 libnotify-bin zenity libglib2.0-bin util-linux
git clone https://github.com/Jack-Aaron/crastinate-pro.git
cd crastinate-pro
bash install.sh
export PATH="$HOME/.local/bin:$PATH"
crast help
```

To try the CLI without setting up notifications, use `bash install.sh --cli-only` in place of the normal install step. This requires Linux, Bash, Python 3.10+ with SQLite, GNU coreutils and flock. It leaves any existing timer alone. If your shell can't find crast after reopening the terminal, add the PATH line above to your shell profile.

For a desktop check, run `crast add "Test notification" "in 1 minute"` and stay logged in with the screen unlocked for two minutes. Try Snooze or Done. If no notification appears, check `systemctl --user status crast.timer` and `journalctl --user -u crast.service -n 30`. Notification actions depend on the desktop. The daily overview uses GNOME's idle monitor.

## Using crast

Run `crast show` to find the current task IDs. IDs are reused after completion or deletion. The examples below are independent.

| Command | Effect |
| --- | --- |
| `crast add "Buy coffee" "tomorrow 9am" "Get filters too"` | Schedule a reminder with optional details |
| `crast show 2` | Read a task's details |
| `crast snooze 2 30m` | Postpone it with automatic spacing. Add `--exact` to skip spacing |
| `crast punt 2` | Move one task to tomorrow |
| `crast punt --all` | Include earlier overdue tasks in today's punt |
| `crast spread` | Preview spacing changes. Use `crast spread --apply` to save |
| `crast bundle create "The shelf" 4 5 6` | Group reminders under a named bundle |
| `crast pause B1` | Suspend a bundle |
| `crast resume B1` | Review expired times and resume |
| `crast unbundle B1` | Dissolve the group and keep the tasks |
| `crast done 2` | Complete one task |
| `crast undo --last` | Undo the latest recorded change |
| `crast undo` | Pick a completed reminder to restore |

Run `crast help` or `crast bundle help` for more. Dates use your local clock and GNU date syntax.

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

Run `bash tests/smoke.sh` and `bash tests/notify.sh` from the repository. Both use temporary home directories. The second simulates desktop actions. Please also check notifications on a real desktop when changing them.

[MIT license](LICENSE)

## Merge tasks

```bash
crast merge 3 4 5
crast merge 3 4 --edit
crast edit 3 --info
```

The first ID keeps its title, status, bundle and schedule. Each other task's title, original date and notes are appended in order. Confirm with **y** to remove the source reminders and release their IDs. A paused destination stays paused. Use `crast undo --last` immediately to reverse the whole change.

With `--edit`, review the combined notes before confirming. Use `edit ID --info` to edit notes separately. Both use a local temporary file and your VISUAL or EDITOR setting, defaulting to nano. Use a blocking editor, such as `EDITOR="code --wait"`. Decline the final prompt to discard edits. Ordinary edit preserves multiline notes.
