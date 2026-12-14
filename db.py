"""SQLite storage for MyHealth."""
import os
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("MYHEALTH_DATA", BASE_DIR / "data"))
DB_PATH = DATA_DIR / "myhealth.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS weights (
    date TEXT PRIMARY KEY,
    weight_kg REAL NOT NULL,
    fat_pct REAL, muscle_kg REAL, water_pct REAL, bone_kg REAL, bmi REAL,
    source TEXT NOT NULL DEFAULT 'garmin'
);
CREATE TABLE IF NOT EXISTS doses (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL, time TEXT,
    medication TEXT NOT NULL, dose_mg REAL NOT NULL,
    site TEXT, notes TEXT
);
CREATE TABLE IF NOT EXISTS side_effects (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL, symptom TEXT NOT NULL,
    severity INTEGER NOT NULL CHECK (severity BETWEEN 1 AND 5),
    notes TEXT
);
CREATE TABLE IF NOT EXISTS daily_stats (
    date TEXT PRIMARY KEY,
    steps INTEGER, sleep_hours REAL, resting_hr INTEGER
);
CREATE TABLE IF NOT EXISTS blood_pressure (
    id INTEGER PRIMARY KEY,
    taken_at TEXT NOT NULL,
    systolic INTEGER NOT NULL, diastolic INTEGER NOT NULL, pulse INTEGER,
    arm TEXT, notes TEXT
);
CREATE TABLE IF NOT EXISTS lab_tests (
    name TEXT PRIMARY KEY,
    unit TEXT, ref_low REAL, ref_high REAL,
    sort INTEGER NOT NULL DEFAULT 100
);
CREATE TABLE IF NOT EXISTS lab_results (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL, test_name TEXT NOT NULL,
    value REAL NOT NULL, unit TEXT, ref_low REAL, ref_high REAL, notes TEXT
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE INDEX IF NOT EXISTS idx_doses_date ON doses(date);
CREATE INDEX IF NOT EXISTS idx_se_date ON side_effects(date);
CREATE INDEX IF NOT EXISTS idx_bp_taken ON blood_pressure(taken_at);
CREATE INDEX IF NOT EXISTS idx_lab_test ON lab_results(test_name, date);
CREATE TABLE IF NOT EXISTS periods (
    id INTEGER PRIMARY KEY,
    start_date TEXT NOT NULL,
    end_date TEXT,
    flow TEXT,
    notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_periods_start ON periods(start_date);
"""

# Typical adult reference ranges. Labs differ: always prefer the range printed on your report.
LAB_PRESETS = {
    "uk": [
        ("HbA1c", "mmol/mol", 20, 41),
        ("Fasting glucose", "mmol/L", 3.9, 5.5),
        ("Total cholesterol", "mmol/L", None, 5.0),
        ("LDL cholesterol", "mmol/L", None, 3.0),
        ("HDL cholesterol", "mmol/L", 1.0, None),
        ("Triglycerides", "mmol/L", None, 1.7),
        ("ALT", "U/L", None, 40),
        ("Creatinine", "µmol/L", 45, 110),
        ("eGFR", "mL/min/1.73m²", 60, None),
        ("Lipase", "U/L", 13, 60),
        ("TSH", "mU/L", 0.4, 4.0),
        ("Vitamin B12", "ng/L", 197, 771),
    ],
    "us": [
        ("HbA1c", "%", 4.0, 5.6),
        ("Fasting glucose", "mg/dL", 70, 99),
        ("Total cholesterol", "mg/dL", None, 200),
        ("LDL cholesterol", "mg/dL", None, 100),
        ("HDL cholesterol", "mg/dL", 40, None),
        ("Triglycerides", "mg/dL", None, 150),
        ("ALT", "U/L", 7, 56),
        ("Creatinine", "mg/dL", 0.6, 1.3),
        ("eGFR", "mL/min/1.73m²", 60, None),
        ("Lipase", "U/L", 13, 60),
        ("TSH", "mIU/L", 0.4, 4.0),
        ("Vitamin B12", "pg/mL", 200, 900),
    ],
}

DEFAULT_SETTINGS = {
    "weight_unit": "kg",          # kg | lb | st
    "dose_interval_days": "7",
    "goal_weight_kg": "",
    "lab_region": "uk",
    "last_sync": "",
    "last_sync_status": "",
    "pin_hash": "",
    "ignore_below_kg": "65.77",   # 145 lb: lighter weigh-ins are the kids, not you
    "ignore_below_applied": "",
}


def connect():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    with connect() as conn:
        conn.executescript(SCHEMA)
        # Additive migrations for databases created by older versions.
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(weights)")}
        if "notes" not in cols:
            conn.execute("ALTER TABLE weights ADD COLUMN notes TEXT")
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, v))
        if conn.execute("SELECT COUNT(*) FROM lab_tests").fetchone()[0] == 0:
            load_lab_presets(conn, get_setting(conn, "lab_region") or "uk")


def load_lab_presets(conn, region):
    for i, (name, unit, lo, hi) in enumerate(LAB_PRESETS[region]):
        conn.execute(
            """INSERT INTO lab_tests(name, unit, ref_low, ref_high, sort) VALUES (?,?,?,?,?)
               ON CONFLICT(name) DO UPDATE SET unit=excluded.unit, ref_low=excluded.ref_low,
               ref_high=excluded.ref_high, sort=excluded.sort""",
            (name, unit, lo, hi, i),
        )


def get_setting(conn, key):
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else DEFAULT_SETTINGS.get(key)


def get_settings(conn):
    s = dict(DEFAULT_SETTINGS)
    s.update({r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM settings")})
    return s


def set_setting(conn, key, value):
    conn.execute(
        "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, "" if value is None else str(value)),
    )


def backup(dest_dir=None, keep=30):
    """Make a consistent copy of the database and keep the newest `keep` copies."""
    import datetime as _dt

    dest = Path(dest_dir or DATA_DIR / "backups")
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / f"myhealth-{_dt.date.today().isoformat()}.db"
    src = connect()
    out = sqlite3.connect(target)
    with out:
        src.backup(out)
    out.close()
    src.close()
    old = sorted(dest.glob("myhealth-*.db"))[:-keep]
    for f in old:
        f.unlink()
    return target


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "backup":
        print(f"Backup written to {backup()}")
    elif len(sys.argv) > 1 and sys.argv[1] == "reset-pin":
        init_db()
        with connect() as c:
            set_setting(c, "pin_hash", "")
        print("PIN removed. Set a new one in the app under Settings.")
    else:
        init_db()
        print(f"Database ready at {DB_PATH}")
