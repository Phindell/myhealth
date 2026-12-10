"""Build the doctor summary as a PDF (pure Python via fpdf2, light enough for a Raspberry Pi)."""
import datetime as dt
from pathlib import Path

from fpdf import FPDF

FONT_DIRS = [Path("/usr/share/fonts/truetype/dejavu"), Path(__file__).resolve().parent / "static" / "fonts"]
BLUE = (37, 125, 224)
GREY = (102, 102, 102)
LIGHT = (226, 226, 223)
RED = (193, 31, 32)
LOWBLUE = (27, 100, 190)
GREEN = (10, 125, 30)

# Characters missing from the built-in PDF fonts, used only if DejaVu is not installed.
_ASCII = {"–": "-", "—": "-", "≥": ">=", "≤": "<=", "↑": "^", "↓": "v", "µ": "u", "²": "2", "·": "-", "’": "'"}


class Report(FPDF):
    def __init__(self):
        super().__init__(format="A4")
        self.set_margins(16, 16, 16)
        self.set_auto_page_break(True, 18)
        self.unicode = False
        for d in FONT_DIRS:
            reg, bold = d / "DejaVuSans.ttf", d / "DejaVuSans-Bold.ttf"
            if reg.exists() and bold.exists():
                self.add_font("Body", "", str(reg))
                self.add_font("Body", "B", str(bold))
                self.unicode = True
                break
        self.family = "Body" if self.unicode else "Helvetica"

    def t(self, s):
        s = "" if s is None else str(s)
        if not self.unicode:
            for k, v in _ASCII.items():
                s = s.replace(k, v)
            s = s.encode("latin-1", "replace").decode("latin-1")
        return s

    def font(self, size=10, bold=False, color=(25, 25, 25)):
        self.set_font(self.family, "B" if bold else "", size)
        self.set_text_color(*color)

    def footer(self):
        self.set_y(-12)
        self.font(8, color=GREY)
        self.cell(0, 5, self.t(f"GLP-1 Tracker · personal record, not medical advice · page {self.page_no()}"), align="C")

    def section(self, title):
        if self.get_y() > self.h - 50:
            self.add_page()
        self.ln(4)
        self.font(11, True, BLUE)
        self.cell(0, 7, self.t(title.upper()), new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*LIGHT)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(2)

    def kv(self, rows):
        for k, v in rows:
            self.font(10, color=GREY)
            self.cell(60, 6.5, self.t(k))
            self.font(10, True)
            self.cell(0, 6.5, self.t(v), new_x="LMARGIN", new_y="NEXT")

    def table(self, headers, rows, widths, aligns=None, colors=None):
        aligns = aligns or ["L"] * len(headers)
        self.font(8.5, True, GREY)
        for h, w, a in zip(headers, widths, aligns):
            self.cell(w, 6, self.t(h), align=a)
        self.ln()
        self.set_draw_color(*LIGHT)
        for i, r in enumerate(rows):
            if self.get_y() > self.h - 24:
                self.add_page()
            y = self.get_y()
            self.line(self.l_margin, y, self.w - self.r_margin, y)
            for j, (v, w, a) in enumerate(zip(r, widths, aligns)):
                c = colors[i][j] if colors and colors[i] and colors[i][j] else (25, 25, 25)
                self.font(9.5, j == 0 or c != (25, 25, 25), c)
                self.cell(w, 6.5, self.t(v), align=a)
            self.ln()

    def line_chart(self, points, markers, goal, unit, height=62):
        """points: [(date_str, value)], markers: [{'date','label'}]."""
        if len(points) < 2:
            return
        x0, y0 = self.l_margin + 12, self.get_y() + 4
        w, h = self.w - self.l_margin - self.r_margin - 14, height
        xs = [dt.date.fromisoformat(p[0]).toordinal() for p in points]
        ys = [p[1] for p in points]
        lo_y, hi_y = min(ys + ([goal] if goal else [])), max(ys)
        pad = (hi_y - lo_y) * 0.08 or 1
        lo_y, hi_y = lo_y - pad, hi_y + pad
        lo_x, hi_x = min(xs), max(xs)
        span_x = max(hi_x - lo_x, 1)
        px = lambda x: x0 + (x - lo_x) / span_x * w  # noqa: E731
        py = lambda y: y0 + h - (y - lo_y) / (hi_y - lo_y) * h  # noqa: E731
        # grid + y labels
        self.set_line_width(0.15)
        self.set_draw_color(*LIGHT)
        self.font(7, color=GREY)
        for i in range(5):
            v = lo_y + (hi_y - lo_y) * i / 4
            yy = py(v)
            self.line(x0, yy, x0 + w, yy)
            self.set_xy(x0 - 13, yy - 2)
            self.cell(12, 4, f"{v:.0f}", align="R")
        # x labels
        for i in range(4):
            xv = lo_x + span_x * i / 3
            self.set_xy(px(xv) - 12, y0 + h + 1)
            self.cell(24, 4, self.t(dt.date.fromordinal(int(xv)).strftime("%-d %b %y")), align="C")
        # dose markers
        self.set_draw_color(150, 150, 150)
        self.set_dash_pattern(dash=1.2, gap=1.2)
        last_lx = -1e9
        for m in markers:
            mx = dt.date.fromisoformat(m["date"]).toordinal()
            if lo_x <= mx <= hi_x:
                xx = px(mx)
                self.line(xx, y0, xx, y0 + h)
                if xx - last_lx > 12:
                    self.set_xy(xx + 0.5, y0 - 3.5)
                    self.font(6.5, color=GREY)
                    self.cell(14, 3.5, self.t(m["label"]))
                    last_lx = xx
        if goal and lo_y <= goal <= hi_y:
            self.set_draw_color(*GREEN)
            self.line(x0, py(goal), x0 + w, py(goal))
            self.set_xy(x0 + 1, py(goal) - 4)
            self.font(6.5, color=GREEN)
            self.cell(20, 3.5, self.t(f"Goal {goal:g}"))
        self.set_dash_pattern()
        # line
        self.set_draw_color(*BLUE)
        self.set_line_width(0.6)
        pts = [(px(x), py(y)) for x, y in zip(xs, ys)]
        for a, b in zip(pts, pts[1:]):
            self.line(a[0], a[1], b[0], b[1])
        self.set_line_width(0.2)
        self.set_xy(self.l_margin, y0 + h + 7)
        self.font(7.5, color=GREY)
        self.cell(0, 4, self.t(f"Weight ({unit}). Dashed lines mark dose changes."), new_x="LMARGIN", new_y="NEXT")


def build(d, weights, doses, unit, to_disp, ref_text, fmt_date, goal=None):
    s = d["s"]
    pdf = Report()
    pdf.add_page()
    pdf.font(18, True)
    pdf.cell(0, 9, pdf.t("GLP-1 treatment summary"), new_x="LMARGIN", new_y="NEXT")
    pdf.font(9.5, color=GREY)
    line = f"Prepared {dt.date.today().strftime('%-d %B %Y')}"
    if s.get("first_dose"):
        line += f" · on treatment since {fmt_date(s['first_dose']['date'], True)} ({s['weeks_on']} weeks)"
    pdf.cell(0, 6, pdf.t(line), new_x="LMARGIN", new_y="NEXT")

    pdf.section("Weight")
    if s.get("current"):
        cur, st = s["current"], s["start"]
        rows = [("Starting weight", f"{to_disp(st['weight_kg'])} {unit} ({fmt_date(st['date'], True)})"),
                ("Current weight", f"{to_disp(cur['weight_kg'])} {unit} ({fmt_date(cur['date'], True)})"),
                ("Total change", f"{-to_disp(s['lost_kg']):+.1f} {unit} ({-s['lost_pct']:+.1f}%)")]
        if s.get("per_week_kg") is not None:
            rows.append(("Average per week", f"{-to_disp(s['per_week_kg'], 2):+.2f} {unit}"))
        if cur["fat_pct"]:
            rows.append(("Body fat", f"{cur['fat_pct']}%" + (f" (was {st['fat_pct']}%)" if st["fat_pct"] else "")))
        if cur["bmi"]:
            rows.append(("BMI", f"{cur['bmi']}" + (f" (was {st['bmi']})" if st["bmi"] else "")))
        pdf.kv(rows)
        pdf.ln(3)
        pdf.line_chart(weights, doses, goal, unit)
    else:
        pdf.font(10, color=GREY)
        pdf.cell(0, 6, "No weight data.", new_x="LMARGIN", new_y="NEXT")

    pdf.section("Medication history")
    if d["periods"]:
        pdf.table(["Medication", "Dose", "From", "To", "Doses"],
                  [(p["medication"], f"{p['dose_mg']:g} mg", fmt_date(p["start"], True), fmt_date(p["end"], True), p["n"])
                   for p in d["periods"]], [70, 22, 32, 32, 22], ["L", "R", "L", "L", "R"])
    else:
        pdf.font(10, color=GREY)
        pdf.cell(0, 6, "No doses logged.", new_x="LMARGIN", new_y="NEXT")

    pdf.section("Blood pressure")
    rows = []
    for label, a in (("Last 30 days", d["bp30"]), ("Last 90 days", d["bp90"])):
        rows.append((label, f"{round(a['s'])}/{round(a['d'])}" + (f" · pulse {round(a['p'])}" if a["p"] else "")
                     + f" ({a['n']} readings)" if a else "No readings"))
    pdf.kv(rows)

    pdf.section("Blood tests: latest vs previous")
    if d["labs"]:
        rows, colors = [], []
        for o in d["labs"]:
            cur, prev = o["cur"], o["prev"]
            flag = {"high": " H", "low": " L"}.get(o["flag"], "")
            change = ""
            if o["diff"] is not None:
                change = ("↑ " if o["diff"] > 0 else "↓ " if o["diff"] < 0 else "= ") + f"{abs(round(o['diff'], 2)):g}"
            rows.append((o["name"], f"{cur['value']:g} {cur['unit'] or ''}{flag}", fmt_date(cur["date"], True),
                         f"{prev['value']:g} ({fmt_date(prev['date'], True)})" if prev else "-", change,
                         ref_text(cur["ref_low"], cur["ref_high"])))
            c = RED if o["flag"] == "high" else LOWBLUE if o["flag"] == "low" else None
            colors.append([None, c, None, None, None, None])
        pdf.table(["Test", "Latest", "Date", "Previous", "Change", "Ref range"], rows,
                  [38, 34, 26, 36, 18, 26], ["L", "R", "L", "L", "R", "R"], colors)
        pdf.font(7.5, color=GREY)
        pdf.cell(0, 5, pdf.t("H/L = outside the reference range recorded with the result."), new_x="LMARGIN", new_y="NEXT")
    else:
        pdf.font(10, color=GREY)
        pdf.cell(0, 6, "No blood tests recorded.", new_x="LMARGIN", new_y="NEXT")

    pdf.section("Side effects: last 30 days")
    if d["sym"]:
        pdf.table(["Symptom", "Times", "Average", "Worst"],
                  [(r["symptom"], r["n"], f"{r['avg']}/5", f"{r['mx']}/5") for r in d["sym"]],
                  [80, 30, 30, 30], ["L", "R", "R", "R"])
    else:
        pdf.font(10, color=GREY)
        pdf.cell(0, 6, "None logged.", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
