"""Pull weigh-ins (from the Mi scale, via Garmin Connect) and daily stats into the local database.

Usage:
  python garmin_sync.py --login     one-time interactive login (asks for email, password, MFA code)
  python garmin_sync.py             normal sync (uses the saved login tokens)
  python garmin_sync.py --days 365  re-check a longer history
"""
import argparse
import datetime as dt
import getpass
import os
import sys
from pathlib import Path

import db

TOKEN_DIR = os.environ.get("GARMINTOKENS", str(Path.home() / ".garminconnect"))


class LoginNeeded(Exception):
    pass


def interactive_login():
    from garminconnect import Garmin

    print("Log in to Garmin Connect. Your password is used once and not saved;")
    print(f"only Garmin's login tokens are stored in {TOKEN_DIR} (readable only by you).")
    email = input("Garmin email: ").strip()
    password = getpass.getpass("Garmin password: ")
    Path(TOKEN_DIR).mkdir(mode=0o700, parents=True, exist_ok=True)
    g = Garmin(email, password, prompt_mfa=lambda: input("Garmin MFA code (check email/app): ").strip())
    g.login(TOKEN_DIR)
    os.chmod(TOKEN_DIR, 0o700)
    for f in Path(TOKEN_DIR).iterdir():
        os.chmod(f, 0o600)
    print(f"Logged in as {g.get_full_name() or email}.")
    return g


def logged_in():
    p = Path(TOKEN_DIR)
    return p.is_dir() and any(p.iterdir())


def _save_tokens(g):
    Path(TOKEN_DIR).mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(TOKEN_DIR, 0o700)
    g.client.dump(TOKEN_DIR)
    for f in Path(TOKEN_DIR).iterdir():
        os.chmod(f, 0o600)


def web_login(email, password):
    """Log in from the web page. Returns ("ok", None) or ("mfa", pending) where pending goes to web_mfa()."""
    from garminconnect import Garmin

    g = Garmin(email, password, return_on_mfa=True)
    status, state = g.login()
    if status == "needs_mfa":
        return "mfa", (g, state)
    _save_tokens(g)
    return "ok", None


def web_mfa(pending, code):
    g, state = pending
    g.resume_login(state, code)
    _save_tokens(g)


def client():
    from garminconnect import Garmin

    if not logged_in():
        raise LoginNeeded("Not connected to Garmin yet. Open Settings → Connect Garmin account.")
    g = Garmin()
    try:
        g.login(TOKEN_DIR)
    except Exception as e:  # noqa: BLE001 - library raises several types
        raise LoginNeeded(f"Garmin login expired or failed ({e}). Open Settings → Connect Garmin account.") from e
    return g


def _num(v, scale=1.0):
    try:
        return None if v is None else round(float(v) * scale, 2)
    except (TypeError, ValueError):
        return None


def min_weight_kg(conn):
    """Weigh-ins below this are someone else (the kids) using the scale, and are skipped."""
    try:
        return float(db.get_setting(conn, "ignore_below_kg") or 0)
    except ValueError:
        return 0.0


def sync_weights(g, conn, days):
    floor = min_weight_kg(conn)
    end = dt.date.today()
    start = end - dt.timedelta(days=days)
    data = g.get_body_composition(start.isoformat(), end.isoformat()) or {}
    entries = data.get("dateWeightList") or []
    # Several weigh-ins on one day: keep the latest one.
    entries.sort(key=lambda e: e.get("date") or e.get("timestampGMT") or 0)
    n = 0
    for e in entries:
        day = e.get("calendarDate")
        if not day and e.get("date"):
            day = dt.datetime.fromtimestamp(e["date"] / 1000).date().isoformat()
        w = _num(e.get("weight"), 0.001)  # grams -> kg
        if not day or not w or w < floor:
            continue
        conn.execute(
            """INSERT INTO weights(date, weight_kg, fat_pct, muscle_kg, water_pct, bone_kg, bmi, source)
               VALUES (?,?,?,?,?,?,?,'garmin')
               ON CONFLICT(date) DO UPDATE SET weight_kg=excluded.weight_kg, fat_pct=excluded.fat_pct,
               muscle_kg=excluded.muscle_kg, water_pct=excluded.water_pct, bone_kg=excluded.bone_kg,
               bmi=excluded.bmi, source='garmin'
               WHERE weights.source='garmin'""",
            (day, w, _num(e.get("bodyFat")), _num(e.get("muscleMass"), 0.001),
             _num(e.get("bodyWater")), _num(e.get("boneMass"), 0.001), _num(e.get("bmi"))),
        )
        n += 1
    return n


def sync_daily(g, conn, days):
    """Steps, sleep and resting HR. Re-fetch the last 3 days (they change), fill any missing older days."""
    today = dt.date.today()
    have = {r["date"] for r in conn.execute("SELECT date FROM daily_stats WHERE steps IS NOT NULL")}
    n = 0
    for i in range(days):
        day = (today - dt.timedelta(days=i)).isoformat()
        if i > 2 and day in have:
            continue
        steps = rhr = sleep = None
        try:
            s = g.get_stats(day) or {}
            steps = s.get("totalSteps")
            rhr = s.get("restingHeartRate")
        except Exception as e:  # noqa: BLE001
            print(f"  stats {day}: {e}", file=sys.stderr)
        try:
            sl = (g.get_sleep_data(day) or {}).get("dailySleepDTO") or {}
            if sl.get("sleepTimeSeconds"):
                sleep = round(sl["sleepTimeSeconds"] / 3600, 2)
        except Exception as e:  # noqa: BLE001
            print(f"  sleep {day}: {e}", file=sys.stderr)
        if steps is None and rhr is None and sleep is None:
            continue
        conn.execute(
            """INSERT INTO daily_stats(date, steps, sleep_hours, resting_hr) VALUES (?,?,?,?)
               ON CONFLICT(date) DO UPDATE SET steps=excluded.steps, sleep_hours=excluded.sleep_hours,
               resting_hr=excluded.resting_hr""",
            (day, steps, sleep, rhr),
        )
        n += 1
    return n


def run_sync(days=None):
    """Returns (ok, message). Also records the result in settings for the web page."""
    db.init_db()
    conn = db.connect()
    first = conn.execute("SELECT COUNT(*) FROM weights WHERE source='garmin'").fetchone()[0] == 0
    # If the "ignore below" limit changed, drop synced weigh-ins under it and re-check the full history,
    # so a day where a child weighed in after you picks up your own reading again.
    floor = min_weight_kg(conn)
    filter_changed = db.get_setting(conn, "ignore_below_applied") != str(floor)
    if filter_changed:
        conn.execute("DELETE FROM weights WHERE source='garmin' AND weight_kg < ?", (floor,))
    weight_days = days or (730 if first or filter_changed else 14)
    stat_days = min(days or (30 if first else 7), 90)
    try:
        g = client()
        w = sync_weights(g, conn, weight_days)
        db.set_setting(conn, "ignore_below_applied", str(floor))
        conn.commit()
        d = sync_daily(g, conn, stat_days)
        msg = f"Synced {w} weigh-ins and {d} days of activity/sleep."
        ok = True
    except LoginNeeded as e:
        msg, ok = str(e), False
    except Exception as e:  # noqa: BLE001
        msg, ok = f"Sync failed: {e}", False
    db.set_setting(conn, "last_sync", dt.datetime.now().strftime("%Y-%m-%d %H:%M"))
    db.set_setting(conn, "last_sync_status", msg)
    conn.commit()
    conn.close()
    return ok, msg


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--login", action="store_true", help="interactive Garmin login")
    ap.add_argument("--days", type=int, help="how many days back to sync")
    a = ap.parse_args()
    if a.login:
        try:
            interactive_login()
        except Exception as e:  # noqa: BLE001
            sys.exit(f"Login failed: {e}")
        if input("Run a first sync now? [Y/n] ").strip().lower() in ("", "y", "yes"):
            print(run_sync(a.days)[1])
    else:
        ok, msg = run_sync(a.days)
        print(msg)
        sys.exit(0 if ok else 1)
