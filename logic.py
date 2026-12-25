"""Rules taken from the original Excel report. No Streamlit code in here."""
import calendar
import hashlib
import hmac
import io
import secrets
from datetime import date, datetime, timedelta

import openpyxl
import pandas as pd

FIELDS = ["b1_new", "b1_other"] + [f"b{i}_{f}" for i in (2, 3, 4) for f in ("cont", "new", "other")]


def num(v, default=0.0):
    try:
        if v is None or v == "" or isinstance(v, bool):
            return default
        f = float(v)
        return default if f != f else f
    except (TypeError, ValueError):
        return default


def text(v):
    if v is None or (isinstance(v, float) and v != v):
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def iso(v):
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return ""


def to_date(v):
    try:
        return date.fromisoformat(text(v)[:10])
    except ValueError:
        return None


# ---------- daily report ----------
def present(r, batch):
    cont = 0 if batch == 1 else num(r.get(f"b{batch}_cont"))
    return int(cont + num(r.get(f"b{batch}_new")))


def total_students(r):
    """Only 'New' is added up, so each student is counted once a day."""
    return int(sum(num(r.get(f"b{b}_new")) for b in (1, 2, 3, 4)))


def check_report(r):
    errors = []
    if r["day_type"] != "Working day":
        return errors
    for b in (1, 2, 3, 4):
        if b > 1 and num(r[f"b{b}_cont"]) > present(r, b - 1):
            errors.append(f"Batch {b}: continued students cannot be more than the "
                          f"{present(r, b - 1)} present in batch {b - 1}.")
        if present(r, b) == 0 and not text(r[f"b{b}_other"]):
            errors.append(f"Batch {b}: no students, so write the other work done in that time.")
    return errors


def report_status(report, review):
    if report is None:
        return "Not submitted"
    if review is None:
        return "Waiting for review"
    if review["status"] == "Needs changes" and text(report["updated_at"]) > text(review["reviewed_at"]):
        return "Corrected, review again"
    return review["status"]


# ---------- fees ----------
def pending(d):
    if text(d["long_leave"]) == "Yes":
        return 0.0
    return max(0.0, num(d["actual_due"]) - num(d["collected"]))


def due_status(d, today):
    if text(d["long_leave"]) == "Yes":
        return "Long leave"
    if text(d["actual_due"]) == "":
        return "Due not set"
    if pending(d) == 0:
        return "Paid"
    dd = to_date(d["due_date"])
    if dd is None:
        return "No due date"
    return "Overdue" if dd < today else "Due today" if dd == today else "Upcoming"


def next_month(month):
    y, m = map(int, month.split("-"))
    return f"{y + m // 12}-{m % 12 + 1:02d}"


def month_label(month):
    y, m = map(int, month.split("-"))
    return f"{calendar.month_name[m]} {y}"


def draft_next_month(dues, month):
    """Carry unpaid amounts forward. The director checks the result before saving."""
    new = next_month(month)
    y, m = map(int, new.split("-"))
    rows = []
    for d in dues[dues["month"] == month].to_dict("records"):
        leave = text(d["long_leave"]) == "Yes"
        known = text(d["balance"]) != ""
        balance = max(0.0, num(d["balance"]) - num(d["collected"])) if known else ""
        cf = pending(d)
        due = num(d["due"])
        if known:
            cf = min(cf, balance)
            due = max(0.0, min(due, balance - cf))
        old = to_date(d["due_date"])
        dd = date(y, m, min(old.day, calendar.monthrange(y, m)[1])).isoformat() if old else ""
        rows.append({**d, "key": secrets.token_hex(6), "month": new, "balance": balance,
                     "due": "" if leave else due, "cf": "" if leave else cf,
                     "actual_due": "" if leave else due + cf,
                     "collected": "", "followup": "", "due_date": dd,
                     "keep": not (known and balance == 0)})
    return pd.DataFrame(rows)


# ---------- PINs ----------
def hash_pin(pin):
    salt = secrets.token_hex(8)
    return salt + "$" + hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 200_000).hex()


def pin_ok(pin, stored):
    if "$" not in text(stored):
        return False
    salt, h = stored.split("$", 1)
    return hmac.compare_digest(
        hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 200_000).hex(), h)


# ---------- Excel in and out ----------
def read_workbook(data, month):
    """Read the original A-KSD workbook. Returns staff, reports, dues, notes."""
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    staff, reports, dues, notes = [], [], [], []
    for ws in wb:
        if text(ws["A1"].value) != "CCO / Faculty":
            continue
        name = text(ws["B1"].value) or ws.title
        sid = secrets.token_hex(4)
        staff.append({"staff_id": sid, "name": name, "department": text(ws["B2"].value),
                      "pin_hash": "", "active": "Yes"})
        for row in ws.iter_rows(min_row=5, max_col=37, values_only=True):
            day = iso(row[0])
            cells = dict(zip(FIELDS, [row[i] for i in (1, 2, 3, 4, 6, 7, 8, 10, 11, 12, 14)]))
            if day and any(text(v) for v in cells.values()):
                rec = {k: text(v) if k.endswith("other") else int(num(v)) for k, v in cells.items()}
                rec.update(key=f"{sid}|{day}", staff_id=sid, date=day, day_type="Working day",
                           remarks=text(row[16]), submitted_at="Imported", updated_at="Imported")
                rec["total"] = total_students(rec)
                reports.append(rec)
            student = text(row[25])
            if not student:
                continue
            leave = isinstance(row[31], str) and "leave" in row[31].lower()

            def money(v):
                return float(v) if isinstance(v, (int, float)) else ""

            d = {"key": secrets.token_hex(6), "month": month, "staff_id": sid,
                 "centre": text(row[23]), "sarf": text(row[24]), "student": student,
                 "admission": iso(row[26]), "course": text(row[27]), "balance": money(row[28]),
                 "due": money(row[29]), "cf": money(row[30]), "actual_due": money(row[31]),
                 "long_leave": "Yes" if leave else "", "collected": money(row[32]),
                 "due_date": iso(row[34]), "followup": text(row[36])}
            dues.append(d)
            if not leave and num(d["due"]) + num(d["cf"]) != num(d["actual_due"]):
                notes.append(f"{name}, {student}: due {num(d['due']):,.0f} + carried forward "
                             f"{num(d['cf']):,.0f} is not the actual due {num(d['actual_due']):,.0f}.")
            if not d["sarf"]:
                notes.append(f"{name}, {student}: no SARF number.")
    return staff, reports, dues, notes


def to_excel(sheets):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xl:
        for name, df in sheets.items():
            df.to_excel(xl, sheet_name=name, index=False)
            ws = xl.sheets[name]
            ws.freeze_panes = "A2"
            for col in ws.columns:
                for c in col:
                    if c.data_type == "f":      # typed text must never run as a formula
                        c.data_type = "s"
                width = max(len(text(c.value)) for c in col)
                ws.column_dimensions[col[0].column_letter].width = min(45, max(10, width + 2))
    return buf.getvalue()


def days_between(a, b):
    return [(a + timedelta(n)).isoformat() for n in range((b - a).days + 1)]
