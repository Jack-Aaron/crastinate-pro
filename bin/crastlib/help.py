HELP = """Crastinate Pro (crast) - local desktop reminders

Usage:
  crast prob "TASK" ["WHEN" ["INFO"]]
  crast k "TASK" ["INFO"]
  crast what [all|paused|whenever|THING]
  crast hmm THING [--info]
  crast nacho DEST SOURCE [SOURCE ...] [--edit]
  crast noice THING
  crast oops [--last]
  crast punt [THING|--all]
  crast bruh [--apply]
  crast snooze THING [DURATION] [--exact]
  crast later THING|CLUMP_ID
  crast ugh THING ["WHEN"]
  crast ugh CLUMP_ID
  crast nah THING [THING...]
  crast clump COMMAND [ARGS...]
  crast declump CLUMP_ID
  crast omg

Existing conventional commands remain supported as aliases.
Omitting WHEN or specifying "whenever" creates an unscheduled task.

What does any of this mean?

  prob     Add a task, with or without a scheduled date.
  k        Add an unscheduled task (shorthand for prob).
  what     See everything you should be doing.
  hmm      Edit a task or its notes.
  nacho    Merge multiple tasks into one.
  noice    Mark a task complete.
  oops     Undo an action.
  punt     Push tasks to tomorrow.
  bruh     Redistribute crowded reminder times.
  snooze   Postpone a reminder.
  later    Suspend a task or clump indefinitely.
  ugh      Resume or schedule a task or clump.
  nah      Discard one or more tasks.
  clump    Create and manage clumps of tasks.
  declump  Dissolve a clump without losing its tasks.
  omg      Display this help.

What do the statuses mean?

  finna       Scheduled for the future.
  now         Due, but not yet notified.
  panic       Due and notification delivered.
  not now     Individually suspended.
  whenever    No scheduled date.
  can't even  Suspended clump or active member.
  noice       Completed.

Examples:
  crast k "Clean garage"
  crast k "Call dentist" "Ask about insurance"
  crast prob "Organize photos" whenever
  crast what whenever
  crast nacho 3 4 5    # Keep 3 and append notes from 4 and 5
  crast nacho 3 4 --edit
  crast hmm 3 --info
  crast prob "Call dentist" "3pm"
  crast prob "Submit paperwork" "tomorrow 3pm"
  crast prob "Check server" "2 hours from now"
  crast prob "Call insurance" "next friday 3pm" "Have claim number ready."
  crast snooze 12 30m
  crast snooze 12 2h
  crast later 12
  crast oops
  crast oops --last
  crast punt
  crast punt 12
  crast punt --all
  crast bruh
  crast bruh --apply
  crast ugh 12 "tomorrow 9am"
  crast what paused
  crast what 12"""

CLUMPS = """Clump commands:
  crast clump create "NAME" [THING...]
  crast clump list
  crast clump show CLUMP_ID
  crast clump add CLUMP_ID THING...
  crast clump remove CLUMP_ID THING...
  crast clump rename CLUMP_ID "NEW_NAME"
  crast declump CLUMP_ID
  crast clump help

Clump examples:
  crast clump create "Home Projects" 17 2 16
  crast clump list
  crast clump show C1
  crast clump add C1 12
  crast clump remove C1 12
  crast clump rename C1 "House Projects"
  crast later C1
  crast ugh C1
  crast declump C1

Declumping preserves the tasks."""
