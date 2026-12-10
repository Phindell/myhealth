"""Fill a database with ~5 months of made-up data for testing. Never run this against the real data folder.

    MYHEALTH_DATA=/tmp/mh python scripts/seed_demo.py
"""
import datetime as dt
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if not os.environ.get("MYHEALTH_DATA"):
    sys.exit("Set MYHEALTH_DATA to a test folder first (not the real data folder).")
import db  # noqa: E402

db.init_db()
c = db.connect()
if c.execute("SELECT COUNT(*) FROM weights").fetchone()[0]:
    sys.exit("That database already has data; use an empty test folder.")
random.seed(3)
today = dt.date.today()
start = today - dt.timedelta(days=150)
w = 104.0
for i in range(151):
    d = start + dt.timedelta(days=i)
    if i > 5:
        w -= random.uniform(-0.15, 0.32)
    if random.random() < 0.8:
        c.execute("INSERT INTO weights VALUES (?,?,?,?,?,?,?,'garmin')",
                  (d.isoformat(), round(w, 2), round(36 - (104 - w) * 0.35, 1), round(62 - (104 - w) * 0.08, 2),
                   round(46 + (104 - w) * 0.2, 1), 3.1, round(w / 1.68 ** 2, 1)))
    c.execute("INSERT INTO daily_stats VALUES (?,?,?,?)",
              (d.isoformat(), random.randint(3000, 12000), round(random.uniform(5.5, 8.5), 1), random.randint(58, 70)))
sites = ["Abdomen L", "Abdomen R", "Thigh L", "Thigh R", "Arm L", "Arm R"]
for k, mg in enumerate([2.5] * 4 + [5] * 4 + [7.5] * 4 + [10] * 10):
    d = start + dt.timedelta(days=7 + 7 * k)
    if d > today:
        break
    c.execute("INSERT INTO doses(date,time,medication,dose_mg,site) VALUES (?,?,?,?,?)",
              (d.isoformat(), "08:00", "Mounjaro (tirzepatide)", mg, sites[k % 6]))
    for s in random.sample(["Nausea", "Constipation", "Fatigue", "Low appetite"], 2):
        c.execute("INSERT INTO side_effects(date,symptom,severity) VALUES (?,?,?)",
                  ((d + dt.timedelta(days=1)).isoformat(), s, random.randint(1, 4)))
for i in range(0, 150, 4):
    d = start + dt.timedelta(days=i)
    c.execute("INSERT INTO blood_pressure(taken_at,systolic,diastolic,pulse,arm) VALUES (?,?,?,?,?)",
              (d.isoformat() + " 07:30", int(142 - i * 0.1 + random.randint(-5, 5)),
               int(91 - i * 0.06 + random.randint(-4, 4)), random.randint(62, 78), "Left"))
panels = [
    (-10, {"HbA1c": 48, "Fasting glucose": 6.4, "LDL cholesterol": 3.6, "Triglycerides": 2.1, "ALT": 44, "eGFR": 82}),
    (70, {"HbA1c": 43, "Fasting glucose": 5.8, "LDL cholesterol": 3.2, "Triglycerides": 1.7, "ALT": 35, "eGFR": 85}),
    (140, {"HbA1c": 39, "Fasting glucose": 5.2, "LDL cholesterol": 2.8, "Triglycerides": 1.3, "ALT": 28, "eGFR": 86, "Lipase": 72}),
]
for offset, vals in panels:
    d = (start + dt.timedelta(days=offset)).isoformat()
    for n, v in vals.items():
        t = c.execute("SELECT * FROM lab_tests WHERE name=?", (n,)).fetchone()
        c.execute("INSERT INTO lab_results(date,test_name,value,unit,ref_low,ref_high) VALUES (?,?,?,?,?,?)",
                  (d, n, v, t["unit"], t["ref_low"], t["ref_high"]))
db.set_setting(c, "goal_weight_kg", "80")
c.commit()
print(f"Demo data written to {db.DB_PATH}")
