"""Bundle operations for Crastinate Pro."""

def bundle_id(value):
    if not value.upper().startswith(("B", "C")) or not value[1:].isdigit():
        raise ValueError("Clump ID must look like C1.")
    return int(value[1:])


def get_bundle(db, value):
    bid = bundle_id(value)
    row = db.execute(
        "SELECT * FROM bundles WHERE id=?", (bid,)
    ).fetchone()
    if row is None:
        raise ValueError(f"Clump C{bid} does not exist.")
    return row


def get_reminder(db, display_id):
    if not display_id.isdigit():
        raise ValueError(f"Invalid reminder ID: {display_id}")

    row = db.execute(
        "SELECT * FROM reminders WHERE display_id=?",
        (int(display_id),)
    ).fetchone()

    if row is None:
        raise ValueError(f"Reminder #{display_id} does not exist.")

    return row


def create(db, args):
    if not args:
        raise ValueError("Usage: crast clump create NAME [THING...]")

    name, *ids = args
    name = name.strip()

    if not name:
        raise ValueError("Clump name cannot be empty.")

    cursor = db.execute(
        "INSERT INTO bundles(name) VALUES(?)",
        (name,)
    )
    bid = cursor.lastrowid

    for display_id in ids:
        reminder = get_reminder(db, display_id)

        if reminder["bundle_id"] is not None:
            raise ValueError(
                f"Reminder #{display_id} already belongs to a clump."
            )

        db.execute(
            "UPDATE reminders SET bundle_id=? WHERE id=?",
            (bid, reminder["id"])
        )

    print(f"Created C{bid}: {name} ({len(ids)} reminders)")


def list_bundles(db):
    rows = db.execute("""
        SELECT b.id, b.name, b.paused, COUNT(r.id) AS members
        FROM bundles b
        LEFT JOIN reminders r ON r.bundle_id=b.id
        GROUP BY b.id
        ORDER BY b.id
    """).fetchall()

    if not rows:
        print("No clumps.")
        return

    for row in rows:
        label = " [CAN'T EVEN]" if row["paused"] else ""
        print(f'C{row["id"]}  {row["name"]} ({row["members"]} reminders){label}')


def show(db, args):
    if len(args) != 1:
        raise ValueError("Usage: crast clump show CLUMP_ID")

    bundle = get_bundle(db, args[0])

    label = " [CAN'T EVEN]" if bundle["paused"] else ""
    print(f'C{bundle["id"]}: {bundle["name"]}{label}')

    rows = db.execute("""
        SELECT display_id, status, due_at, task_b64
        FROM reminders
        WHERE bundle_id=?
        ORDER BY (due_at=0), due_at, id
    """, (bundle["id"],)).fetchall()

    import base64
    from datetime import datetime
    now = int(datetime.now().timestamp())

    for row in rows:
        task = base64.b64decode(row["task_b64"]).decode(
            "utf-8", errors="replace"
        )
        due = (
            datetime.fromtimestamp(row["due_at"]).strftime("%b %d %H:%M")
            if row["due_at"] else "Whenever"
        )
        number = (
            f'{row["display_id"]:02d}'
            if row["display_id"] is not None
            else "--"
        )
        status = row["status"]

        if bundle["paused"] and status in ("pending", "notified"):
            status = "can't even"
        elif status == "pending":
            status = "now" if row["due_at"] <= now else "finna"
        elif status == "notified":
            status = "panic"
        elif status == "paused":
            status = "not now"
        elif status == "completed":
            status = "noice"
        print(f"  {number}  {status:<11} {due}  {task}")


def add(db, args):
    if len(args) < 2:
        raise ValueError("Usage: crast clump add CLUMP_ID THING...")

    bundle = get_bundle(db, args[0])

    for display_id in args[1:]:
        reminder = get_reminder(db, display_id)

        if reminder["bundle_id"] is not None:
            raise ValueError(
                f"Reminder #{display_id} already belongs to a clump."
            )

        db.execute(
            "UPDATE reminders SET bundle_id=? WHERE id=?",
            (bundle["id"], reminder["id"])
        )

    print(f'Added {len(args)-1} reminder(s) to C{bundle["id"]}.')


def remove(db, args):
    if len(args) < 2:
        raise ValueError("Usage: crast clump remove CLUMP_ID THING...")

    bundle = get_bundle(db, args[0])

    for display_id in args[1:]:
        reminder = get_reminder(db, display_id)

        if reminder["bundle_id"] != bundle["id"]:
            raise ValueError(
                f"Reminder #{display_id} is not in C{bundle['id']}."
            )

        db.execute(
            "UPDATE reminders SET bundle_id=NULL WHERE id=?",
            (reminder["id"],)
        )

    print(f'Removed {len(args)-1} reminder(s) from C{bundle["id"]}.')


def rename(db, args):
    if len(args) != 2:
        raise ValueError("Usage: crast clump rename CLUMP_ID NEW_NAME")

    bundle = get_bundle(db, args[0])
    name = args[1].strip()

    if not name:
        raise ValueError("Clump name cannot be empty.")

    db.execute(
        "UPDATE bundles SET name=? WHERE id=?",
        (name, bundle["id"])
    )

    print(f'Renamed C{bundle["id"]}: {name}')


def dissolve(db, args):
    if len(args) != 1:
        raise ValueError("Usage: crast declump CLUMP_ID")

    bundle = get_bundle(db, args[0])

    db.execute(
        "DELETE FROM bundles WHERE id=?",
        (bundle["id"],)
    )

    print(f'Declumped C{bundle["id"]}. Tasks preserved.')
