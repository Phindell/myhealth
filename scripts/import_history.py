"""Import past records (weights, doses, settings) from a small CSV, read from a file or pasted on stdin.

Safe to run more than once: nothing is duplicated, and a backup is made first.

CSV columns: type,date,end_date,value,unit,notes
  weight  date=week start, end_date=week end, value=average weight, unit=lb|kg
          Added as one manual entry on the start date, only if the app has no weigh-in in that week yet
          (real scale readings always win).
  dose    date, value=mg, unit=medication name, notes
          Skipped if a dose is already logged on that date.
  setting date=goal_weight|weight_unit, value, unit=lb|kg (for goal_weight)

Usage:  .venv/bin/python scripts/import_history.py history.csv      (or pipe the CSV in)
        add --dry-run to only show what would happen
"""
import csv
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import db  # noqa: E402

LB = 2.2046226218


def kg(value, unit):
    v = float(value)
    return v / LB if unit.strip().lower() in ("lb", "lbs") else v


def main():
    args = [a for a in sys.argv[1:] if a != "--dry-run"]
    dry = "--dry-run" in sys.argv
    text = Path(args[0]).read_text() if args else sys.stdin.read()
    rows = list(csv.DictReader(io.StringIO(text.strip())))
    if not rows:
        sys.exit("No rows found.")
    db.init_db()
    if not dry:
        print(f"Backup saved: {db.backup()}")
    conn = db.connect()
    added = skipped = 0
    for r in rows:
        t = (r.get("type") or "").strip().lower()
        date, end = (r.get("date") or "").strip(), (r.get("end_date") or "").strip() or None
        value, unit, notes = (r.get("value") or "").strip(), (r.get("unit") or "").strip(), (r.get("notes") or "").strip() or None
        if t == "weight":
            have = conn.execute("SELECT date, source FROM weights WHERE date BETWEEN ? AND ? LIMIT 1",
                                (date, end or date)).fetchone()
            if have:
                print(f"  skip weight {date}: already have a {have['source']} weigh-in on {have['date']}")
                skipped += 1
                continue
            w = round(kg(value, unit), 2)
            print(f"  add  weight {date}: {value} {unit} ({w} kg){' - ' + notes if notes else ''}")
            if not dry:
                conn.execute("INSERT INTO weights(date, weight_kg, source, notes) VALUES (?,?,'manual',?)", (date, w, notes))
            added += 1
        elif t == "dose":
            if conn.execute("SELECT 1 FROM doses WHERE date=?", (date,)).fetchone():
                print(f"  skip dose {date}: a dose is already logged that day")
                skipped += 1
                continue
            print(f"  add  dose {date}: {value} mg {unit}{' - ' + notes if notes else ''}")
            if not dry:
                conn.execute("INSERT INTO doses(date, medication, dose_mg, notes) VALUES (?,?,?,?)",
                             (date, unit, float(value), notes))
            added += 1
        elif t == "setting" and date == "goal_weight":
            print(f"  set  goal weight: {value} {unit}")
            if not dry:
                db.set_setting(conn, "goal_weight_kg", round(kg(value, unit), 2))
        elif t == "setting" and date == "weight_unit" and value in ("kg", "lb"):
            print(f"  set  weight unit: {value}")
            if not dry:
                db.set_setting(conn, "weight_unit", value)
        else:
            print(f"  ?    don't understand row: {dict(r)}")
    if not dry:
        conn.commit()
    conn.close()
    print(f"{'Would add' if dry else 'Added'} {added}, skipped {skipped}.")


if __name__ == "__main__":
    main()
