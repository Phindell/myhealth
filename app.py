"""MyHealth: a small Flask web app meant to run on a Raspberry Pi."""
import csv
import datetime as dt
import io
import os
import threading

from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import db

app = Flask(__name__)
app.secret_key = os.environ.get("MYHEALTH_SECRET") or os.urandom(24)
app.config.update(SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_HTTPONLY=True,
                  PERMANENT_SESSION_LIFETIME=dt.timedelta(days=90))

MEDICATIONS = ["Mounjaro (tirzepatide)", "Zepbound (tirzepatide)", "Ozempic (semaglutide)",
               "Wegovy (semaglutide)", "Rybelsus (oral semaglutide)", "Saxenda (liraglutide)",
               "Victoza (liraglutide)", "Other"]
SITES = ["Abdomen L", "Abdomen R", "Thigh L", "Thigh R", "Arm L", "Arm R"]
SYMPTOMS = ["Nausea", "Vomiting", "Diarrhoea", "Constipation", "Heartburn / reflux", "Burping",
            "Bloating", "Stomach pain", "Low appetite", "Fatigue", "Headache", "Dizziness",
            "Injection site reaction", "Hair loss", "Food noise", "Cravings"]
LB = 2.2046226218


# ---------- helpers ----------

@app.before_request
def _open_db():
    g.db = db.connect()
    g.settings = db.get_settings(g.db)
    # PIN lock: everything except the PIN page, static files and the health check needs an unlocked session.
    if (g.settings.get("pin_hash") and request.endpoint not in ("pin", "static", "health")
            and session.get("pin_ok") != g.settings["pin_hash"][-12:]):
        if request.path.startswith("/api/"):
            abort(401)
        return redirect(url_for("pin", next=request.full_path if request.method == "GET" else None))


@app.teardown_request
def _close_db(exc):
    conn = g.pop("db", None)
    if conn is not None:
        if exc is None:
            conn.commit()
        conn.close()


def unit():
    return "lb" if g.settings.get("weight_unit") == "lb" else "kg"


def to_disp(kg, nd=1):
    if kg is None:
        return None
    return round(kg * LB, nd) if unit() == "lb" else round(kg, nd)


def from_disp(v):
    v = float(v)
    return v / LB if unit() == "lb" else v


def fnum(name, cast=float):
    v = (request.form.get(name) or "").strip().replace(",", ".")
    if v == "":
        return None
    try:
        return cast(v)
    except ValueError:
        abort(400, f"{name} must be a number")


def today():
    return dt.date.today().isoformat()


def parse_date(s):
    return dt.date.fromisoformat(s[:10])


@app.context_processor
def _inject():
    return dict(unit=unit(), to_disp=to_disp, settings=g.settings, today=today(),
                fmt_date=fmt_date)


def fmt_date(s, with_year=False):
    if not s:
        return ""
    d = parse_date(s)
    return d.strftime("%-d %b %Y" if with_year else "%-d %b")


def bp_category(sys_, dia):
    if sys_ >= 180 or dia >= 120:
        return ("crisis", "Very high – seek advice")
    if sys_ >= 140 or dia >= 90:
        return ("stage2", "High (stage 2)")
    if sys_ >= 130 or dia >= 80:
        return ("stage1", "High (stage 1)")
    if sys_ >= 120:
        return ("elevated", "Elevated")
    if sys_ < 90 or dia < 60:
        return ("low", "Low")
    return ("normal", "Normal")


app.jinja_env.globals["bp_category"] = bp_category


def lab_flag(value, lo, hi):
    if lo is not None and value < lo:
        return "low"
    if hi is not None and value > hi:
        return "high"
    return ""


def ref_text(lo, hi):
    f = lambda x: f"{x:g}"  # noqa: E731
    if lo is not None and hi is not None:
        return f"{f(lo)}–{f(hi)}"
    if lo is not None:
        return f"≥ {f(lo)}"
    if hi is not None:
        return f"≤ {f(hi)}"
    return ""


app.jinja_env.globals["ref_text"] = ref_text


def dose_changes(conn):
    """First dose plus every change of medication or strength: used as chart markers."""
    out, prev = [], None
    for r in conn.execute("SELECT date, medication, dose_mg FROM doses ORDER BY date, id"):
        key = (r["medication"], r["dose_mg"])
        if key != prev:
            out.append({"date": r["date"], "label": f"{r['dose_mg']:g} mg"})
            prev = key
    return out


# ---------- dashboard ----------

def summary(conn):
    s = {}
    weights = conn.execute("SELECT * FROM weights ORDER BY date").fetchall()
    first_dose = conn.execute("SELECT * FROM doses ORDER BY date, id LIMIT 1").fetchone()
    last_dose = conn.execute("SELECT * FROM doses ORDER BY date DESC, id DESC LIMIT 1").fetchone()
    s["last_dose"] = last_dose
    s["first_dose"] = first_dose
    if weights:
        cur = weights[-1]
        s["current"] = cur
        start = weights[0]
        if first_dose:
            before = [w for w in weights if w["date"] <= first_dose["date"]]
            start = before[-1] if before else weights[0]
        s["start"] = start
        lost = start["weight_kg"] - cur["weight_kg"]
        s["lost_kg"] = lost
        s["lost_pct"] = lost / start["weight_kg"] * 100 if start["weight_kg"] else 0
        days = (parse_date(cur["date"]) - parse_date(start["date"])).days
        s["per_week_kg"] = lost / days * 7 if days >= 7 else None
        wk_ago = (parse_date(cur["date"]) - dt.timedelta(days=7)).isoformat()
        prev = [w for w in weights if w["date"] <= wk_ago]
        s["week_change_kg"] = cur["weight_kg"] - prev[-1]["weight_kg"] if prev else None
        goal = g.settings.get("goal_weight_kg")
        if goal:
            goal = float(goal)
            s["goal_kg"] = goal
            total = start["weight_kg"] - goal
            s["goal_pct"] = max(0, min(100, lost / total * 100)) if total > 0 else None
            s["to_go_kg"] = cur["weight_kg"] - goal
    if last_dose:
        interval = int(g.settings.get("dose_interval_days") or 7)
        nxt = parse_date(last_dose["date"]) + dt.timedelta(days=interval)
        s["next_dose"] = nxt
        s["next_in_days"] = (nxt - dt.date.today()).days
        s["weeks_on"] = (dt.date.today() - parse_date(first_dose["date"])).days // 7
    s["last_bp"] = conn.execute("SELECT * FROM blood_pressure ORDER BY taken_at DESC LIMIT 1").fetchone()
    since = (dt.date.today() - dt.timedelta(days=7)).isoformat()
    s["recent_symptoms"] = conn.execute(
        "SELECT symptom, MAX(severity) sev, COUNT(*) n FROM side_effects WHERE date >= ? "
        "GROUP BY symptom ORDER BY sev DESC, n DESC LIMIT 6", (since,)).fetchall()
    s["lab_flags"] = conn.execute(
        """SELECT r.* FROM lab_results r JOIN (SELECT test_name, MAX(date) d FROM lab_results GROUP BY test_name) m
           ON r.test_name=m.test_name AND r.date=m.d
           WHERE (r.ref_low IS NOT NULL AND r.value < r.ref_low) OR (r.ref_high IS NOT NULL AND r.value > r.ref_high)
           ORDER BY r.test_name""").fetchall()
    return s


@app.route("/")
def dashboard():
    import garmin_sync
    return render_template("dashboard.html", s=summary(g.db), garmin_ok=garmin_sync.logged_in(), page="home")


# ---------- doses ----------

@app.route("/doses", methods=["GET", "POST"])
def doses():
    if request.method == "POST":
        med = request.form.get("medication", "").strip()
        if med == "Other":
            med = request.form.get("medication_other", "").strip() or "Other"
        mg = fnum("dose_mg")
        if not med or mg is None:
            flash("Medication and dose are required.", "error")
            return redirect(url_for("doses"))
        g.db.execute("INSERT INTO doses(date, time, medication, dose_mg, site, notes) VALUES (?,?,?,?,?,?)",
                     (request.form.get("date") or today(), request.form.get("time") or None, med, mg,
                      request.form.get("site") or None, request.form.get("notes", "").strip() or None))
        flash(f"Logged {mg:g} mg {med}.", "ok")
        return redirect(url_for("dashboard"))
    rows = g.db.execute("SELECT * FROM doses ORDER BY date DESC, id DESC").fetchall()
    last = rows[0] if rows else None
    next_site = SITES[0]
    if last and last["site"] in SITES:
        next_site = SITES[(SITES.index(last["site"]) + 1) % len(SITES)]
    return render_template("doses.html", rows=rows, last=last, next_site=next_site, meds=MEDICATIONS,
                           sites=SITES, page="doses")


# ---------- side effects ----------

@app.route("/symptoms", methods=["GET", "POST"])
def symptoms():
    if request.method == "POST":
        date = request.form.get("date") or today()
        notes = request.form.get("notes", "").strip() or None
        n = 0
        for sym in SYMPTOMS + ["custom"]:
            sev = request.form.get(f"sev_{sym}")
            name = sym
            if sym == "custom":
                name = request.form.get("custom_name", "").strip()
            if sev and name:
                g.db.execute("INSERT INTO side_effects(date, symptom, severity, notes) VALUES (?,?,?,?)",
                             (date, name, int(sev), notes))
                n += 1
        flash(f"Logged {n} symptom(s)." if n else "Nothing selected.", "ok" if n else "error")
        return redirect(url_for("symptoms"))
    rows = g.db.execute("SELECT * FROM side_effects ORDER BY date DESC, id DESC LIMIT 200").fetchall()
    return render_template("symptoms.html", rows=rows, symptoms=SYMPTOMS, page="symptoms")


# ---------- blood pressure ----------

@app.route("/bp", methods=["GET", "POST"])
def bp():
    if request.method == "POST":
        sys_, dia = fnum("systolic", int), fnum("diastolic", int)
        if not sys_ or not dia:
            flash("Enter both numbers.", "error")
            return redirect(url_for("bp"))
        taken = (request.form.get("date") or today()) + " " + (request.form.get("time") or dt.datetime.now().strftime("%H:%M"))
        g.db.execute("INSERT INTO blood_pressure(taken_at, systolic, diastolic, pulse, arm, notes) VALUES (?,?,?,?,?,?)",
                     (taken, sys_, dia, fnum("pulse", int), request.form.get("arm") or None,
                      request.form.get("notes", "").strip() or None))
        flash(f"Saved {sys_}/{dia}.", "ok")
        return redirect(url_for("bp"))
    rows = g.db.execute("SELECT * FROM blood_pressure ORDER BY taken_at DESC").fetchall()

    def avg(days):
        since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
        r = g.db.execute("SELECT AVG(systolic) s, AVG(diastolic) d, AVG(pulse) p, COUNT(*) n FROM blood_pressure "
                         "WHERE taken_at >= ?", (since,)).fetchone()
        return r if r["n"] else None
    return render_template("bp.html", rows=rows, avg7=avg(7), avg30=avg(30), page="bp")


# ---------- labs ----------

def lab_overview(conn):
    tests = conn.execute("SELECT * FROM lab_tests ORDER BY sort, name").fetchall()
    names = [t["name"] for t in tests]
    extra = [r["test_name"] for r in conn.execute("SELECT DISTINCT test_name FROM lab_results ORDER BY test_name")
             if r["test_name"] not in names]
    out = []
    for name in names + extra:
        res = conn.execute("SELECT * FROM lab_results WHERE test_name=? ORDER BY date DESC, id DESC LIMIT 2",
                           (name,)).fetchall()
        if not res:
            continue
        cur = res[0]
        prev = res[1] if len(res) > 1 else None
        out.append({"name": name, "cur": cur, "prev": prev,
                    "diff": cur["value"] - prev["value"] if prev else None,
                    "flag": lab_flag(cur["value"], cur["ref_low"], cur["ref_high"])})
    return tests, out


@app.route("/labs", methods=["GET", "POST"])
def labs():
    if request.method == "POST":
        date = request.form.get("date") or today()
        tests = {t["name"]: t for t in g.db.execute("SELECT * FROM lab_tests")}
        n = 0
        names = request.form.getlist("test_name")
        values = request.form.getlist("value")
        for name, val in zip(names, values):
            name, val = name.strip(), val.strip().replace(",", ".")
            if not name or not val:
                continue
            try:
                v = float(val.lstrip("<>"))
            except ValueError:
                flash(f"Skipped {name}: '{val}' is not a number.", "error")
                continue
            t = tests.get(name)
            g.db.execute("INSERT INTO lab_results(date, test_name, value, unit, ref_low, ref_high, notes) "
                         "VALUES (?,?,?,?,?,?,?)",
                         (date, name, v, t["unit"] if t else None, t["ref_low"] if t else None,
                          t["ref_high"] if t else None, request.form.get("notes", "").strip() or None))
            n += 1
        flash(f"Saved {n} result(s) for {fmt_date(date, True)}." if n else "No values entered.",
              "ok" if n else "error")
        return redirect(url_for("labs"))
    tests, overview = lab_overview(g.db)
    dates = g.db.execute("SELECT date, COUNT(*) n FROM lab_results GROUP BY date ORDER BY date DESC").fetchall()
    return render_template("labs.html", tests=tests, overview=overview, dates=dates, page="labs")


@app.route("/labs/test/<path:name>")
def lab_detail(name):
    rows = g.db.execute("SELECT * FROM lab_results WHERE test_name=? ORDER BY date DESC, id DESC", (name,)).fetchall()
    if not rows:
        abort(404)
    test = g.db.execute("SELECT * FROM lab_tests WHERE name=?", (name,)).fetchone()
    return render_template("lab_detail.html", name=name, rows=rows, test=test, lab_flag=lab_flag, page="labs")


@app.route("/labs/date/<date>")
def lab_date(date):
    rows = g.db.execute("SELECT * FROM lab_results WHERE date=? ORDER BY test_name", (date,)).fetchall()
    enriched = []
    for r in rows:
        prev = g.db.execute("SELECT * FROM lab_results WHERE test_name=? AND date<? ORDER BY date DESC LIMIT 1",
                            (r["test_name"], date)).fetchone()
        enriched.append({"r": r, "prev": prev, "flag": lab_flag(r["value"], r["ref_low"], r["ref_high"])})
    return render_template("lab_date.html", date=date, rows=enriched, page="labs")


@app.route("/labs/tests", methods=["POST"])
def lab_tests_save():
    name = request.form.get("name", "").strip()
    if not name:
        flash("Test name is required.", "error")
        return redirect(url_for("settings"))
    g.db.execute("""INSERT INTO lab_tests(name, unit, ref_low, ref_high, sort) VALUES (?,?,?,?,100)
                    ON CONFLICT(name) DO UPDATE SET unit=excluded.unit, ref_low=excluded.ref_low,
                    ref_high=excluded.ref_high""",
                 (name, request.form.get("unit", "").strip() or None, fnum("ref_low"), fnum("ref_high")))
    flash(f"Saved test '{name}'.", "ok")
    return redirect(request.form.get("next") or url_for("settings"))


@app.route("/labs/tests/delete", methods=["POST"])
def lab_test_delete():
    g.db.execute("DELETE FROM lab_tests WHERE name=?", (request.form.get("name"),))
    flash("Test removed from the list (past results are kept).", "ok")
    return redirect(url_for("settings"))


# ---------- period log (dates and flow only: no symptoms, reminders or predictions) ----------

FLOWS = ["Spotting", "Light", "Medium", "Heavy"]


def _period_rows(conn):
    rows = [dict(r) for r in conn.execute("SELECT * FROM periods ORDER BY start_date DESC, id DESC")]
    for i, r in enumerate(rows):
        start = parse_date(r["start_date"])
        end = parse_date(r["end_date"]) if r["end_date"] else None
        r["days"] = (end - start).days + 1 if end else None
        r["day_now"] = (dt.date.today() - start).days + 1 if not end else None
        nxt_older = rows[i + 1] if i + 1 < len(rows) else None
        r["cycle"] = (start - parse_date(nxt_older["start_date"])).days if nxt_older else None
    return rows


@app.route("/period", methods=["GET", "POST"])
def period():
    if request.method == "POST":
        pid = request.form.get("id")
        start = request.form.get("start_date") or None
        end = request.form.get("end_date") or None
        flow = request.form.get("flow") or None
        if flow and flow not in FLOWS:
            abort(400)
        if pid:  # edit or mark ended
            row = g.db.execute("SELECT * FROM periods WHERE id=?", (pid,)).fetchone()
            if not row:
                abort(404)
            start = start or row["start_date"]
            flow = flow or row["flow"]
            if request.form.get("action") == "end":
                end = end or today()
        else:
            start = start or today()
            open_ = g.db.execute("SELECT id FROM periods WHERE end_date IS NULL").fetchone()
            if open_ and not end:
                flash("Your current period hasn't been marked as ended yet. End it first.", "error")
                return redirect(url_for("period"))
        if end and end < start:
            flash("The end date can't be before the start date.", "error")
            return redirect(url_for("period"))
        if pid:
            g.db.execute("UPDATE periods SET start_date=?, end_date=?, flow=? WHERE id=?", (start, end, flow, pid))
            flash("Period ended." if request.form.get("action") == "end" else "Saved.", "ok")
        else:
            g.db.execute("INSERT INTO periods(start_date, end_date, flow) VALUES (?,?,?)", (start, end, flow))
            flash("Period start saved." if not end else "Period saved.", "ok")
        return redirect(url_for("period"))
    rows = _period_rows(g.db)
    current = rows[0] if rows and not rows[0]["end_date"] else None
    cycles = [r["cycle"] for r in rows[:7] if r["cycle"]][:6]
    lengths = [r["days"] for r in rows if r["days"]][:6]
    stats = None
    if cycles:
        stats = {"n": len(cycles), "min": min(cycles), "max": max(cycles), "avg": round(sum(cycles) / len(cycles)),
                 "len_avg": round(sum(lengths) / len(lengths)) if lengths else None}
    since = (dt.date.today() - parse_date(rows[0]["start_date"])).days if rows and not current else None
    return render_template("period.html", rows=rows, current=current, stats=stats, since=since, flows=FLOWS,
                           page="period")


# ---------- trends / weights ----------

@app.route("/trends")
def trends():
    weights = g.db.execute("SELECT * FROM weights ORDER BY date DESC LIMIT 60").fetchall()
    return render_template("trends.html", weights=weights, page="trends")


@app.route("/weights", methods=["POST"])
def weight_add():
    w = fnum("weight")
    if not w:
        flash("Enter a weight.", "error")
        return redirect(url_for("trends"))
    g.db.execute("""INSERT INTO weights(date, weight_kg, fat_pct, source) VALUES (?,?,?,'manual')
                    ON CONFLICT(date) DO UPDATE SET weight_kg=excluded.weight_kg,
                    fat_pct=COALESCE(excluded.fat_pct, weights.fat_pct), source='manual'""",
                 (request.form.get("date") or today(), round(from_disp(w), 2), fnum("fat_pct")))
    flash("Weight saved.", "ok")
    return redirect(url_for("trends"))


# ---------- delete (any table) ----------

DELETABLE = {"periods": "id", "doses": "id", "side_effects": "id", "blood_pressure": "id", "lab_results": "id", "weights": "date"}


@app.route("/delete/<table>/<key>", methods=["POST"])
def delete(table, key):
    if table not in DELETABLE:
        abort(404)
    g.db.execute(f"DELETE FROM {table} WHERE {DELETABLE[table]}=?", (key,))  # noqa: S608 - whitelisted
    flash("Deleted.", "ok")
    return redirect(request.form.get("next") or request.referrer or url_for("dashboard"))


# ---------- chart data ----------

@app.route("/api/series")
def api_series():
    conn = g.db
    days = request.args.get("days", type=int)
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat() if days else "0000"
    rows = lambda q, *a: [dict(r) for r in conn.execute(q, a)]  # noqa: E731
    weights = rows("SELECT date, weight_kg, fat_pct, muscle_kg, water_pct, bmi FROM weights WHERE date>=? ORDER BY date", since)
    for w in weights:
        w["weight"] = to_disp(w["weight_kg"], 2)
        w["muscle"] = to_disp(w["muscle_kg"], 2)
    out = {
        "unit": unit(),
        "weights": weights,
        "doses": [d for d in dose_changes(conn) if d["date"] >= since],
        "stats": rows("SELECT * FROM daily_stats WHERE date>=? ORDER BY date", since),
        "bp": rows("SELECT taken_at, systolic, diastolic, pulse FROM blood_pressure WHERE taken_at>=? ORDER BY taken_at", since),
        "symptoms": rows("SELECT date, symptom, severity FROM side_effects WHERE date>=? ORDER BY date", since),
    }
    goal = g.settings.get("goal_weight_kg")
    out["goal"] = to_disp(float(goal), 1) if goal else None
    test = request.args.get("lab")
    if test:
        out["lab"] = rows("SELECT date, value, unit, ref_low, ref_high FROM lab_results WHERE test_name=? ORDER BY date", test)
    return jsonify(out)


# ---------- sync ----------

_sync_lock = threading.Lock()


def _bg_sync():
    import garmin_sync
    with _sync_lock:
        garmin_sync.run_sync()


@app.route("/sync", methods=["POST"])
def sync():
    if _sync_lock.locked():
        flash("A sync is already running.", "ok")
    else:
        threading.Thread(target=_bg_sync, daemon=True).start()
        flash("Syncing with Garmin… refresh in a minute.", "ok")
    return redirect(request.referrer or url_for("dashboard"))


# ---------- Garmin login from the web page ----------

_pending_mfa = {}  # id -> (created, pending)


@app.route("/garmin/login", methods=["GET", "POST"])
def garmin_login():
    import secrets
    import time

    import garmin_sync
    if request.method == "POST":
        try:
            status, pending = garmin_sync.web_login(request.form.get("email", "").strip(),
                                                    request.form.get("password", ""))
        except Exception as e:  # noqa: BLE001
            flash(f"Garmin login failed: {e}", "error")
            return redirect(url_for("garmin_login"))
        if status == "mfa":
            for k in [k for k, v in _pending_mfa.items() if time.time() - v[0] > 600]:
                _pending_mfa.pop(k, None)
            key = secrets.token_urlsafe(16)
            _pending_mfa[key] = (time.time(), pending)
            return render_template("garmin_login.html", mfa_key=key, page="settings")
        flash("Connected to Garmin. Syncing now…", "ok")
        threading.Thread(target=_bg_sync, daemon=True).start()
        return redirect(url_for("dashboard"))
    return render_template("garmin_login.html", mfa_key=None, logged_in=garmin_sync.logged_in(), page="settings")


@app.route("/garmin/mfa", methods=["POST"])
def garmin_mfa():
    import garmin_sync
    item = _pending_mfa.pop(request.form.get("key", ""), None)
    if not item:
        flash("That code request expired. Please log in again.", "error")
        return redirect(url_for("garmin_login"))
    try:
        garmin_sync.web_mfa(item[1], request.form.get("code", "").strip())
    except Exception as e:  # noqa: BLE001
        flash(f"Code not accepted: {e}", "error")
        return redirect(url_for("garmin_login"))
    flash("Connected to Garmin. Syncing now…", "ok")
    threading.Thread(target=_bg_sync, daemon=True).start()
    return redirect(url_for("dashboard"))


# ---------- PIN lock ----------

_pin_fails = {}  # ip -> (count, first_fail_time)
PIN_MAX_TRIES, PIN_LOCK_SECS = 5, 300


def _valid_pin(p):
    return p.isdigit() and 4 <= len(p) <= 8


@app.route("/pin", methods=["GET", "POST"])
def pin():
    import time
    h = g.settings.get("pin_hash")
    if not h:
        return redirect(url_for("dashboard"))
    nxt = request.values.get("next") or ""
    if not nxt.startswith("/") or nxt.startswith("//"):
        nxt = url_for("dashboard")
    ip = request.remote_addr or "?"
    count, first = _pin_fails.get(ip, (0, 0))
    if time.time() - first > PIN_LOCK_SECS:
        count, first = 0, 0
    error = None
    if request.method == "POST":
        if count >= PIN_MAX_TRIES:
            wait = int(PIN_LOCK_SECS - (time.time() - first)) // 60 + 1
            error = f"Too many tries. Wait {wait} min."
        elif check_password_hash(h, request.form.get("pin", "")):
            _pin_fails.pop(ip, None)
            session.permanent = True
            session["pin_ok"] = h[-12:]
            return redirect(nxt)
        else:
            _pin_fails[ip] = (count + 1, first or time.time())
            left = PIN_MAX_TRIES - count - 1
            error = "Wrong PIN." + (f" {left} {'try' if left == 1 else 'tries'} left." if left else " Locked for 5 minutes.")
    return render_template("pin.html", error=error, next=nxt, page="")


@app.route("/settings/pin", methods=["POST"])
def pin_set():
    h = g.settings.get("pin_hash")
    if h and not check_password_hash(h, request.form.get("current", "")):
        flash("Current PIN is wrong.", "error")
        return redirect(url_for("settings"))
    if request.form.get("action") == "remove":
        db.set_setting(g.db, "pin_hash", "")
        session.pop("pin_ok", None)
        flash("PIN removed.", "ok")
        return redirect(url_for("settings"))
    new, again = request.form.get("new", ""), request.form.get("again", "")
    if not _valid_pin(new):
        flash("PIN must be 4–8 digits.", "error")
    elif new != again:
        flash("The two PINs don't match.", "error")
    else:
        nh = generate_password_hash(new)
        db.set_setting(g.db, "pin_hash", nh)
        session.permanent = True
        session["pin_ok"] = nh[-12:]
        flash("PIN saved. Each device asks for it once every 90 days, or after you lock it.", "ok")
    return redirect(url_for("settings"))


@app.route("/lock", methods=["POST"])
def lock():
    session.pop("pin_ok", None)
    return redirect(url_for("pin"))


# ---------- settings ----------

@app.route("/settings", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        u = request.form.get("weight_unit", "kg")
        db.set_setting(g.db, "weight_unit", u)
        g.settings["weight_unit"] = u
        db.set_setting(g.db, "dose_interval_days", fnum("dose_interval_days", int) or 7)
        goal = fnum("goal_weight")
        db.set_setting(g.db, "goal_weight_kg", round(from_disp(goal), 2) if goal else "")
        floor = fnum("ignore_below")
        db.set_setting(g.db, "ignore_below_kg", round(from_disp(floor), 2) if floor else "0")
        flash("Settings saved.", "ok")
        return redirect(url_for("settings"))
    tests = g.db.execute("SELECT * FROM lab_tests ORDER BY sort, name").fetchall()
    goal = g.settings.get("goal_weight_kg")
    floor = float(g.settings.get("ignore_below_kg") or 0)
    return render_template("settings.html", tests=tests, goal=to_disp(float(goal)) if goal else "",
                           ignore_below=("%g" % to_disp(floor, 0 if unit() == "lb" else 1)) if floor else "",
                           page="settings")


@app.route("/settings/presets", methods=["POST"])
def presets():
    region = request.form.get("region")
    if region not in db.LAB_PRESETS:
        abort(400)
    db.load_lab_presets(g.db, region)
    db.set_setting(g.db, "lab_region", region)
    flash(f"Loaded {'UK/EU' if region == 'uk' else 'US'} lab units and ranges.", "ok")
    return redirect(url_for("settings"))


# ---------- export / report ----------

EXPORTS = {
    "weights": "SELECT date, weight_kg, fat_pct, muscle_kg, water_pct, bone_kg, bmi, source, notes FROM weights ORDER BY date",
    "doses": "SELECT date, time, medication, dose_mg, site, notes FROM doses ORDER BY date",
    "side_effects": "SELECT date, symptom, severity, notes FROM side_effects ORDER BY date",
    "blood_pressure": "SELECT taken_at, systolic, diastolic, pulse, arm, notes FROM blood_pressure ORDER BY taken_at",
    "lab_results": "SELECT date, test_name, value, unit, ref_low, ref_high, notes FROM lab_results ORDER BY test_name, date",
    "daily_stats": "SELECT * FROM daily_stats ORDER BY date",
    "periods": "SELECT start_date, end_date, flow FROM periods ORDER BY start_date",
}


@app.route("/export")
def export_page():
    return render_template("export.html", tables=EXPORTS.keys(), page="settings")


@app.route("/export/<table>.csv")
def export_csv(table):
    if table not in EXPORTS:
        abort(404)
    cur = g.db.execute(EXPORTS[table])
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([c[0] for c in cur.description])
    w.writerows(cur.fetchall())
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=myhealth-{table}-{today()}.csv"})


def report_data(conn):
    s = summary(conn)
    _, labs_ = lab_overview(conn)
    periods = []  # dose history condensed into periods of the same medication and strength
    for d in conn.execute("SELECT * FROM doses ORDER BY date, id"):
        if periods and periods[-1]["medication"] == d["medication"] and periods[-1]["dose_mg"] == d["dose_mg"]:
            periods[-1]["end"] = d["date"]
            periods[-1]["n"] += 1
        else:
            periods.append({"medication": d["medication"], "dose_mg": d["dose_mg"], "start": d["date"], "end": d["date"], "n": 1})

    def bp_avg(days):
        since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
        r = conn.execute("SELECT AVG(systolic) s, AVG(diastolic) d, AVG(pulse) p, COUNT(*) n FROM blood_pressure "
                         "WHERE taken_at >= ?", (since,)).fetchone()
        return r if r["n"] else None
    since30 = (dt.date.today() - dt.timedelta(days=30)).isoformat()
    sym = conn.execute("SELECT symptom, COUNT(*) n, ROUND(AVG(severity),1) avg, MAX(severity) mx FROM side_effects "
                       "WHERE date>=? GROUP BY symptom ORDER BY n DESC", (since30,)).fetchall()
    return dict(s=s, labs=labs_, periods=periods, bp30=bp_avg(30), bp90=bp_avg(90), sym=sym)


@app.route("/report")
def report():
    return render_template("report.html", page="settings", **report_data(g.db))


@app.route("/report.pdf")
def report_pdf():
    import pdf_report
    d = report_data(g.db)
    first = d["s"].get("first_dose")
    since = None
    if first:
        prev = g.db.execute("SELECT MAX(date) d FROM weights WHERE date <= ?", (first["date"],)).fetchone()["d"]
        since = prev or first["date"]
    weights = g.db.execute("SELECT date, weight_kg FROM weights WHERE date >= ? ORDER BY date",
                           (since or "0000",)).fetchall()
    pdf = pdf_report.build(d, weights=[(w["date"], to_disp(w["weight_kg"], 2)) for w in weights],
                           doses=dose_changes(g.db), unit=unit(), to_disp=to_disp, ref_text=ref_text,
                           fmt_date=fmt_date, goal=to_disp(float(g.settings["goal_weight_kg"]))
                           if g.settings.get("goal_weight_kg") else None)
    disp = "inline" if request.args.get("view") else "attachment"
    return Response(pdf, mimetype="application/pdf",
                    headers={"Content-Disposition": f'{disp}; filename="MyHealth summary {today()}.pdf"',
                             "Cache-Control": "no-store"})


@app.route("/health")
def health():
    return {"ok": True}


db.init_db()

if __name__ == "__main__":
    port = int(os.environ.get("MYHEALTH_PORT", 8080))
    if os.environ.get("MYHEALTH_DEV"):
        app.run(host="0.0.0.0", port=port, debug=True)
    else:
        from waitress import serve
        print(f"MyHealth running on port {port}")
        serve(app, host="0.0.0.0", port=port, threads=4)
