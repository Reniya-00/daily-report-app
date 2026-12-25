import hmac
import secrets as pysecrets
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import store
from config import *
from logic import *

st.set_page_config(page_title=APP_TITLE, page_icon="📋", layout="wide")
TZ = ZoneInfo(TIMEZONE)
now = lambda: datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")
today = datetime.now(TZ).date()


def rupees(v):
    return f"₹{num(v):,.0f}"


def log(who, action, detail):
    store.add_many("Log", [{"time": now(), "who": who, "action": action, "detail": detail}])


def done(message):
    """Show a message after the page refreshes."""
    st.session_state["flash"] = message
    st.rerun()


def one(df, key):
    hit = df[df["key"].astype(str) == key]
    return None if hit.empty else hit.iloc[-1].to_dict()


# ================= sign in =================
@st.cache_resource
def attempts():
    return {}


def locked(who):
    count, until = attempts().get(who, (0, None))
    if until and datetime.now(TZ) < until:
        st.error(f"Too many wrong tries. Please wait {LOCK_MINUTES} minutes.")
        return True
    return False


def failed(who):
    count = attempts().get(who, (0, None))[0] + 1
    until = datetime.now(TZ) + timedelta(minutes=LOCK_MINUTES) if count >= MAX_LOGIN_TRIES else None
    attempts()[who] = (0 if until else count, until)
    st.error("That is not correct. Please try again.")


def sign_in():
    st.title(APP_TITLE)
    st.caption(f"Centre: {CENTRE}")
    role = st.radio("I am a", ["Trainer", "Director"], horizontal=True)
    if role == "Trainer":
        staff = store.load("Staff")
        staff = staff[(staff["active"] == "Yes") & (staff["pin_hash"] != "")].sort_values("name")
        if staff.empty:
            st.info("No trainer logins yet. The director needs to sign in and set the PINs first.")
            return
        with st.form("trainer_login"):
            names = dict(zip(staff["staff_id"].astype(str), staff["name"]))
            sid = st.selectbox("Your name", list(names), format_func=names.get, index=None,
                               placeholder="Choose your name")
            pin = st.text_input("PIN", type="password")
            go = st.form_submit_button("Sign in", type="primary")
        if go:
            if not sid:
                st.error("Choose your name first.")
            elif not locked(sid):
                if pin_ok(pin, staff[staff["staff_id"].astype(str) == sid].iloc[0]["pin_hash"]):
                    attempts().pop(sid, None)
                    st.session_state["user"] = {"role": "trainer", "id": sid}
                    st.rerun()
                failed(sid)
    else:
        with st.form("director_login"):
            pw = st.text_input("Director password", type="password")
            go = st.form_submit_button("Sign in", type="primary")
        if go and not locked("director"):
            if hmac.compare_digest(pw.encode(), str(st.secrets["director_password"]).encode()):
                attempts().pop("director", None)
                st.session_state["user"] = {"role": "director", "id": "director"}
                st.rerun()
            failed("director")


def header(name, sub):
    left, right = st.columns([5, 1], vertical_alignment="center")
    left.title(name)
    left.caption(sub)
    if right.button("Sign out", width="stretch"):
        st.session_state.clear()
        st.rerun()
    if not store.backend().permanent:
        st.warning("Test mode: Google Sheet is not connected, so entries here may be lost.")
    if msg := st.session_state.pop("flash", None):
        st.success(msg)


# ================= shared views =================
def batch_table(r):
    if r["day_type"] != "Working day":
        st.write(f"**{r['day_type']}**")
    else:
        st.dataframe(pd.DataFrame([{
            "Batch": f"{b}: {BATCHES[b - 1]}",
            "Continued": "" if b == 1 else str(int(num(r[f"b{b}_cont"]))),
            "New": int(num(r[f"b{b}_new"])), "Present": present(r, b),
            "Other work": text(r[f"b{b}_other"])} for b in (1, 2, 3, 4)]),
            hide_index=True, width="stretch")
    if text(r["remarks"]):
        st.write("**Trainer's remarks:**", text(r["remarks"]))


def dues_view(df):
    out = pd.DataFrame({
        "Student": df["student"], "SARF No.": df["sarf"].map(text), "Course": df["course"],
        "Actual due": df["actual_due"].map(lambda v: num(v, None)),
        "Collected": df["collected"].map(num),
        "Pending": [pending(d) for d in df.to_dict("records")],
        "Due date": df["due_date"].map(to_date),
        "Status": [due_status(d, today) for d in df.to_dict("records")],
        "Follow-up": df["followup"].map(text), "Centre": df["centre"],
        "Fee balance": df["balance"].map(lambda v: num(v, None))})
    money = st.column_config.NumberColumn(format="₹%,.0f")
    st.dataframe(out, hide_index=True, width="stretch", column_config={
        **{c: money for c in ("Actual due", "Collected", "Pending", "Fee balance")},
        "Due date": st.column_config.DateColumn(format="DD MMM YYYY")})


def pick_month(dues, key):
    months = sorted(dues["month"].astype(str).unique(), reverse=True)
    if not months:
        st.info("No student due list has been added yet.")
        return None
    current = today.strftime("%Y-%m")
    return st.selectbox("Month", months, format_func=month_label, key=key,
                        index=months.index(current) if current in months else 0)


# ================= trainer =================
def trainer_report(me):
    sid = text(me["staff_id"])
    day = st.date_input("Date", today, min_value=today - timedelta(days=EDIT_DAYS_BACK),
                        max_value=today, format="DD/MM/YYYY")
    key = f"{sid}|{day.isoformat()}"
    old = one(store.load("Reports"), key)
    review = one(store.load("Reviews"), key)
    state = report_status(old, review)
    if review:
        st.info(f"**Director: {review['status']}**, score {num(review['average']):.1f} out of 5. "
                f"{text(review['remark'])}")
    if state == "Reviewed":
        batch_table(old)
        st.caption("This report has been reviewed, so it can no longer be changed.")
        return
    if old:
        st.success("Already submitted. You can still correct it below.")
    base = old or {}
    k = lambda f: f"{key}|{f}"
    r = {f: "" if f.endswith("other") else 0 for f in FIELDS}
    r["day_type"] = st.radio("Type of day", DAY_TYPES, horizontal=True, key=k("type"),
                             index=DAY_TYPES.index(base.get("day_type", DAY_TYPES[0])))
    if r["day_type"] == "Working day":
        for b in (1, 2, 3, 4):
            with st.container(border=True):
                st.markdown(f"**Batch {b}** · {BATCHES[b - 1]}")
                cols = st.columns(3)
                if b > 1:
                    r[f"b{b}_cont"] = cols[0].number_input(
                        "Same students continued", 0, 200, int(num(base.get(f"b{b}_cont"))), key=k(f"c{b}"),
                        help="മുമ്പത്തെ ബാച്ചിലെ അതേ students തുടരുന്നെങ്കിൽ അവരുടെ എണ്ണം.")
                r[f"b{b}_new"] = cols[0 if b == 1 else 1].number_input(
                    "New", 0, 200, int(num(base.get(f"b{b}_new"))), key=k(f"n{b}"),
                    help="ആ ബാച്ചിൽ പുതിയതായി വന്ന students-ന്റെ എണ്ണം.")
                cols[2].metric("Present", present(r, b))
                r[f"b{b}_other"] = st.text_input(
                    "Other work" + (" (needed, no students)" if present(r, b) == 0 else " (optional)"),
                    text(base.get(f"b{b}_other")), key=k(f"o{b}"), max_chars=300)
        st.metric("Total students", total_students(r), help="New മാത്രം കൂട്ടിയത്.")
    r["remarks"] = st.text_area("Remarks", text(base.get("remarks")), key=k("rem"), max_chars=1000)
    if st.button("Update report" if old else "Submit report", type="primary", width="stretch"):
        errors = check_report(r)
        latest = one(store.load("Reviews"), key)
        if errors:
            for e in errors:
                st.error(e)
        elif latest and latest["status"] == "Reviewed":
            st.error("The director has just reviewed this report, so it can no longer be changed.")
        else:
            stamp = now()
            store.save("Reports", key, {**r, "staff_id": sid, "date": day.isoformat(),
                                        "total": total_students(r), "updated_at": stamp,
                                        "submitted_at": base.get("submitted_at") or stamp})
            done(f"Report for {day:%d %B} saved.")


def trainer_students(me):
    sid = text(me["staff_id"])
    dues = store.load("Dues")
    dues = dues[dues["staff_id"].astype(str) == sid]
    month = pick_month(dues, "t_month")
    mine = dues[dues["month"] == month] if month else dues
    if month:
        recs = mine.to_dict("records")
        a, b, c = st.columns(3)
        a.metric("Collected", rupees(sum(num(d["collected"]) for d in recs)))
        b.metric("Pending", rupees(sum(pending(d) for d in recs)))
        c.metric("Overdue students", sum(due_status(d, today) == "Overdue" for d in recs))
        dues_view(mine)
        st.subheader("Update a payment or follow-up")
        by_key = {d["key"]: d for d in recs}
        pick = st.selectbox("Student", list(by_key), index=None, placeholder="Choose a student",
                            format_func=lambda x: f"{by_key[x]['student']} ({text(by_key[x]['sarf']) or 'no SARF'})")
        if pick:
            d = by_key[pick]
            with st.form(f"pay_{pick}"):
                got = st.number_input(f"Total collected in {month_label(month)} (₹)", 0.0,
                                      value=num(d["collected"]), step=500.0, format="%.0f",
                                      help="Enter the full amount for the month, not only today's payment.")
                note = st.text_input("Follow-up remarks", text(d["followup"]), max_chars=300)
                if st.form_submit_button("Save", type="primary"):
                    if text(d["balance"]) != "" and got > num(d["balance"]):
                        st.error(f"That is more than the fee balance of {rupees(d['balance'])}. Please check.")
                    else:
                        store.save("Dues", pick, {"collected": got, "followup": note})
                        if got != num(d["collected"]):
                            log(me["name"], "Collected changed",
                                f"{d['student']} {month}: {rupees(d['collected'])} to {rupees(got)}")
                        done(f"{d['student']} updated.")
    with st.expander("Add a new student"):
        with st.form("new_student", clear_on_submit=True):
            c1, c2 = st.columns(2)
            name = c1.text_input("Student name *", max_chars=100)
            sarf = c2.text_input("SARF No. *", max_chars=20)
            course = c1.text_input("Course", max_chars=60)
            centre = c2.text_input("Centre", CENTRE, max_chars=30)
            adm = c1.date_input("Date of admission", today, format="DD/MM/YYYY")
            due_date = c2.date_input("Due date", None, format="DD/MM/YYYY")
            balance = c1.number_input("Fee balance (₹)", 0.0, step=500.0, format="%.0f")
            due = c2.number_input("Due this month (₹)", 0.0, step=500.0, format="%.0f")
            if st.form_submit_button("Add student"):
                m = month or today.strftime("%Y-%m")
                allrows = store.load("Dues")
                if not name.strip() or not sarf.strip():
                    st.error("Student name and SARF No. are needed.")
                elif ((allrows["month"] == m) & (allrows["sarf"].map(text) == sarf.strip())).any():
                    st.error("That SARF No. is already in this month's list.")
                else:
                    store.save("Dues", pysecrets.token_hex(6), {
                        "month": m, "staff_id": sid, "centre": centre.strip(), "sarf": sarf.strip(),
                        "student": name.strip().upper(), "admission": iso(adm), "course": course.strip(),
                        "balance": balance, "due": due, "cf": "", "actual_due": due,
                        "due_date": iso(due_date)})
                    log(me["name"], "Student added", f"{name.strip().upper()} ({sarf.strip()})")
                    done("Student added.")


def trainer_history(me):
    sid = text(me["staff_id"])
    reps, revs = store.load("Reports"), store.load("Reviews")
    mine = reps[reps["staff_id"].astype(str) == sid].sort_values("date", ascending=False)
    if mine.empty:
        st.info("Your submitted reports will appear here.")
    for r in mine.head(31).to_dict("records"):
        rv = one(revs, r["key"])
        score = f" · {num(rv['average']):.1f}/5" if rv else ""
        with st.expander(f"{to_date(r['date']):%a %d %b %Y} · {int(num(r['total']))} students · "
                         f"{report_status(r, rv)}{score}"):
            batch_table(r)
            if rv:
                for i, c in enumerate(CRITERIA, 1):
                    st.write(f"{c}: **{int(num(rv[f'c{i}']))}/5**")
                st.write("**Director's remark:**", text(rv["remark"]) or "None")


def help_page():
    st.markdown("""
**ബാച്ചുകൾ:** 9:00–11:00, 11:00–1:00, 1:30–3:00, 3:00–5:00. ഉച്ചഭക്ഷണം 1:00–1:30.

**New:** ആ ബാച്ചിൽ പുതിയതായി വന്ന students-ന്റെ എണ്ണം. ആരും ഇല്ലെങ്കിൽ 0.

**Same students continued:** മുമ്പത്തെ ബാച്ചിലെ അതേ students ഈ ബാച്ചിലും തുടരുന്നെങ്കിൽ അവരുടെ എണ്ണം. ആരും ഇല്ലെങ്കിൽ 0.

**Present:** ആ ബാച്ചിൽ ആകെ ഉള്ളവർ (Continued + New). ഇത് തനിയെ വരും.

**Total students:** New മാത്രം കൂട്ടിയത്. ഒരു student-നെ ഒരു ദിവസം ഒരു തവണ മാത്രം എണ്ണും. ഇത് തനിയെ വരും.

**ഉദാഹരണം 1:** 9–11 ബാച്ചിൽ 4 പേർ. 11 മണിക്ക് ഒരാൾ പോയി, 3 പേർ തുടർന്നു. 11–1 ബാച്ചിൽ Continued 3, New 0 എന്ന് എഴുതുക.

**ഉദാഹരണം 2:** 9:30-ന് വന്ന് 1 മണി വരെ ഇരിക്കുന്ന student: 9–11-ൽ New, 11–1-ൽ Continued.

**Other work:** ആ ബാച്ചിൽ students ഇല്ലെങ്കിൽ ആ സമയത്ത് ചെയ്ത മറ്റു ജോലി ഇവിടെ എഴുതുക.
""")


# ================= director =================
def director_daily(staff):
    day = st.date_input("Date", today, max_value=today, format="DD/MM/YYYY", key="d_day")
    reps, revs = store.load("Reports"), store.load("Reviews")
    rows, items = [], {}
    for s in staff.to_dict("records"):
        key = f"{text(s['staff_id'])}|{day.isoformat()}"
        r, rv = one(reps, key), one(revs, key)
        items[key] = (s, r, rv)
        rows.append({"Trainer": s["name"], "Department": s["department"], "Status": report_status(r, rv),
                     "Day": r["day_type"] if r else "", "Students": int(num(r["total"])) if r else None,
                     "Score": num(rv["average"]) if rv else None,
                     "Submitted": text(r["submitted_at"])[:16] if r else ""})
    df = pd.DataFrame(rows)
    a, b, c = st.columns(3)
    a.metric("Reports in", f"{sum(1 for _, r, _ in items.values() if r)} of {len(items)}")
    b.metric("To review", int(df["Status"].isin(["Waiting for review", "Corrected, review again"]).sum()))
    c.metric("Centre total students", int(df["Students"].fillna(0).sum()))
    st.dataframe(df, hide_index=True, width="stretch",
                 column_config={"Score": st.column_config.NumberColumn(format="%.1f")})
    missing = df[df["Status"] == "Not submitted"]["Trainer"].tolist()
    if missing:
        st.caption("Reminder to copy into the group:")
        st.code(f"Daily report for {day:%d %b} is pending from: {', '.join(missing)}. Please submit it today.",
                language=None, wrap_lines=True)

    st.subheader("Assess a report")
    ready = [k for k, (_, r, _) in items.items() if r]
    if not ready:
        st.info("No reports for this date yet.")
        return
    key = st.selectbox("Trainer", ready,
                       format_func=lambda x: f"{items[x][0]['name']} ({report_status(*items[x][1:])})")
    s, r, rv = items[key]
    batch_table(r)
    dues = store.load("Dues")
    recs = dues[(dues["staff_id"].astype(str) == text(s["staff_id"]))
                & (dues["month"] == day.strftime("%Y-%m"))].to_dict("records")
    if recs:
        st.caption(f"Fees for {day:%B}, as of now: collected {rupees(sum(num(d['collected']) for d in recs))}, "
                   f"pending {rupees(sum(pending(d) for d in recs))}, "
                   f"{sum(due_status(d, today) == 'Overdue' for d in recs)} overdue.")
    with st.form(f"review_{key}"):
        scores = [st.radio(c, [1, 2, 3, 4, 5], horizontal=True, key=f"{key}|s{i}",
                           index=int(num(rv[f"c{i}"])) - 1 if rv else None)
                  for i, c in enumerate(CRITERIA, 1)]
        remark = st.text_area("Remark to the trainer", text(rv["remark"]) if rv else "", max_chars=1000)
        choices = ["Reviewed", "Needs changes"]
        status = st.radio("Decision", choices, horizontal=True,
                          index=choices.index(rv["status"]) if rv else 0,
                          help="Reviewed locks the report. Needs changes lets the trainer correct it.")
        if st.form_submit_button("Save assessment", type="primary"):
            if None in scores:
                st.error("Give a score for all four points.")
            elif status == "Needs changes" and not remark.strip():
                st.error("Write what needs to be changed.")
            else:
                store.save("Reviews", key, {
                    "staff_id": text(s["staff_id"]), "date": day.isoformat(),
                    **{f"c{i}": v for i, v in enumerate(scores, 1)}, "average": sum(scores) / 4,
                    "remark": remark.strip(), "status": status, "reviewed_at": now()})
                done(f"Assessment for {s['name']} saved.")


def director_dues(staff):
    dues = store.load("Dues")
    month = pick_month(dues, "d_month")
    if not month:
        return
    names = dict(zip(staff["staff_id"].astype(str), staff["name"]))
    dues = dues[dues["month"] == month]
    rows = []
    for sid, g in dues.groupby(dues["staff_id"].astype(str)):
        rec = g.to_dict("records")
        over = [d for d in rec if due_status(d, today) == "Overdue"]
        due = sum(num(d["actual_due"]) for d in rec)
        got = sum(num(d["collected"]) for d in rec)
        rows.append({"Trainer": names.get(sid, "Former staff"), "Students": len(rec), "Actual due": due,
                     "Collected": got, "Collected %": 100 * got / due if due else 0,
                     "Pending": sum(map(pending, rec)), "Overdue students": len(over),
                     "Overdue amount": sum(map(pending, over))})
    df = pd.DataFrame(rows).sort_values("Overdue amount", ascending=False)
    a, b, c = st.columns(3)
    a.metric("Collected", rupees(df["Collected"].sum()))
    b.metric("Pending", rupees(df["Pending"].sum()))
    c.metric("Overdue", rupees(df["Overdue amount"].sum()), f"{df['Overdue students'].sum()} students",
             delta_color="off", delta_arrow="off")
    money = st.column_config.NumberColumn(format="₹%,.0f")
    st.dataframe(df, hide_index=True, width="stretch", column_config={
        **{x: money for x in ("Actual due", "Collected", "Pending", "Overdue amount")},
        "Collected %": st.column_config.NumberColumn(format="%.0f%%")})
    st.subheader("Students")
    c1, c2 = st.columns(2)
    who = c1.selectbox("Trainer", ["All"] + list(names), format_func=lambda x: names.get(x, x))
    states = ["Overdue", "Due today", "Upcoming", "Paid", "Long leave", "No due date", "Due not set"]
    want = c2.multiselect("Status", states, placeholder="All statuses")
    if who != "All":
        dues = dues[dues["staff_id"].astype(str) == who]
    if want:
        dues = dues[[due_status(d, today) in want for d in dues.to_dict("records")]]
    dues_view(dues)


def director_reports(staff):
    span = st.date_input("From and to", (today - timedelta(days=6), today), max_value=today,
                         format="DD/MM/YYYY")
    if len(span) != 2:
        st.info("Choose the end date as well.")
        return
    names = dict(zip(staff["staff_id"].astype(str), staff["name"]))
    who = st.multiselect("Trainers", list(names), format_func=names.get, placeholder="All trainers") or list(names)
    days = days_between(*span)
    pick = lambda t: (lambda d: d[d["date"].isin(days) & d["staff_id"].astype(str).isin(who)])(store.load(t))
    reps, revs = pick("Reports"), pick("Reviews")
    rows = []
    for sid in who:
        r = reps[reps["staff_id"].astype(str) == sid]
        v = revs[revs["staff_id"].astype(str) == sid]
        rows.append({"Trainer": names[sid], "Reports": len(r), "Working days": int((r["day_type"] == "Working day").sum()),
                     "Days missing": len(days) - len(r), "Students": int(r["total"].map(num).sum()),
                     **{c: v[f"c{i}"].map(num).mean() if len(v) else None for i, c in enumerate(CRITERIA, 1)},
                     "Average score": v["average"].map(num).mean() if len(v) else None})
    summary = pd.DataFrame(rows)
    st.dataframe(summary, hide_index=True, width="stretch", column_config={
        c: st.column_config.NumberColumn(format="%.1f") for c in [*CRITERIA, "Average score"]})
    st.caption("Days missing counts every date in the range with no report, including Sundays.")
    if len(reps):
        st.subheader("Total students per day")
        per_day = reps.assign(n=reps["total"].map(num)).groupby("date")["n"].sum().reindex(days, fill_value=0)
        st.bar_chart(per_day.rename("Students"), x_label="Date", y_label="Students")
    det = reps.merge(revs.drop(columns=["staff_id", "date"]), on="key", how="left").sort_values(["date", "staff_id"])
    det.insert(0, "trainer", det["staff_id"].astype(str).map(names))
    det = det.drop(columns=["key", "staff_id"]).rename(columns={f"c{i}": c for i, c in enumerate(CRITERIA, 1)})
    d = store.load("Dues")
    d = d[d["staff_id"].astype(str).isin(who) & d["month"].isin({x[:7] for x in days})]
    d = d.assign(trainer=d["staff_id"].astype(str).map(names), pending=[pending(x) for x in d.to_dict("records")],
                 status=[due_status(x, today) for x in d.to_dict("records")]).drop(columns=["key", "staff_id"])
    st.download_button("Download Excel", to_excel({"Summary": summary, "Daily reports": det, "Dues": d}),
                       f"Daily report {span[0]} to {span[1]}.xlsx", type="primary")


def director_setup(staff):
    dues = store.load("Dues")
    if staff.empty:
        st.subheader("First step: bring in your current Excel report")
        month = st.text_input("Month of the due list (YYYY-MM)", today.strftime("%Y-%m"))
        up = st.file_uploader("A-KSD Daily Activity Report (.xlsx)", type="xlsx")
        if up:
            try:
                datetime.strptime(month, "%Y-%m")
                s, r, d, notes = read_workbook(up.getvalue(), month)
            except Exception:
                st.error("This file or month could not be read. Use the original .xlsx and a month like 2026-12.")
                return
            if not s:
                st.error("No trainer sheets were found in this file.")
                return
            st.write(f"Found **{len(s)} trainers**, **{len(d)} students** and **{len(r)} daily entries**.")
            if notes:
                st.warning("Please check these in your records. They will be brought in as they are:\n\n- "
                           + "\n- ".join(notes))
            if st.button("Bring in this data", type="primary"):
                with store.lock():
                    store.load.clear()
                    if not store.load("Staff").empty:
                        done("The data was already brought in.")
                    store.add_many("Dues", d)
                    store.add_many("Reports", r)
                    store.add_many("Staff", s)
                log("Director", "Excel imported", f"{len(s)} trainers, {len(d)} students")
                done("Data brought in. Now set a PIN for each trainer below.")
        st.divider()

    st.subheader("Trainers and PINs")
    if not staff.empty:
        st.dataframe(pd.DataFrame({"Name": staff["name"], "Department": staff["department"],
                                   "Can sign in": [bool(text(p)) and a == "Yes" for p, a in
                                                   zip(staff["pin_hash"], staff["active"])]}),
                     hide_index=True, width="stretch")
    names = dict(zip(staff["staff_id"].astype(str), staff["name"]))
    sid = st.selectbox("Trainer to change", ["new"] + list(names),
                       format_func=lambda x: names.get(x, "Add a new trainer"))
    cur = staff[staff["staff_id"].astype(str) == sid].iloc[0] if sid != "new" else {}
    with st.form(f"staff_{sid}", clear_on_submit=True):
        name = st.text_input("Name", cur.get("name", ""), max_chars=60)
        dep = st.text_input("Department", cur.get("department", ""), max_chars=60)
        pin = st.text_input(f"New PIN, at least {MIN_PIN_LENGTH} digits" +
                            ("" if sid == "new" else " (leave empty to keep the current one)"), type="password")
        active = st.checkbox("Still working here", cur.get("active", "Yes") == "Yes")
        if st.form_submit_button("Save trainer", type="primary"):
            same = [n for i, n in names.items() if i != sid]
            if not name.strip() or name.strip().lower() in [n.lower() for n in same]:
                st.error("Enter a name that is not already used.")
            elif (pin or sid == "new") and (not pin.isdigit() or len(pin) < MIN_PIN_LENGTH or len(set(pin)) == 1):
                st.error(f"The PIN needs at least {MIN_PIN_LENGTH} digits, and not all the same digit.")
            else:
                vals = {"name": name.strip(), "department": dep.strip(), "active": "Yes" if active else "No"}
                if pin:
                    vals["pin_hash"] = hash_pin(pin)
                store.save("Staff", pysecrets.token_hex(4) if sid == "new" else sid, vals)
                done(f"{name.strip()} saved.")

    if not dues.empty:
        st.divider()
        month = max(dues["month"].astype(str))
        new = next_month(month)
        st.subheader(f"Start the {month_label(new)} due list")
        st.write("Unpaid amounts are carried forward and the due date moves by one month. Check the list, "
                 "correct any amount, then save. Do this only after all collections for "
                 f"{month_label(month)} are entered.")
        if st.toggle("Prepare the list"):
            draft = draft_next_month(dues, month)
            draft.insert(0, "trainer", draft["staff_id"].astype(str).map(names))
            show = ["keep", "trainer", "student", "balance", "due", "cf", "long_leave", "due_date"]
            view = draft[show].copy()
            for c in ("balance", "due", "cf"):
                view[c] = pd.to_numeric(view[c], errors="coerce")
            view["long_leave"] = view["long_leave"] == "Yes"
            view["due_date"] = view["due_date"].map(to_date)
            ed = st.data_editor(view, hide_index=True, width="stretch", disabled=["trainer", "student"],
                                key=f"next_{new}", column_config={
                "keep": "Include", "trainer": "Trainer", "student": "Student",
                "balance": st.column_config.NumberColumn("Fee balance", min_value=0),
                "due": st.column_config.NumberColumn("Due this month", min_value=0),
                "cf": st.column_config.NumberColumn("Carried forward", min_value=0),
                "long_leave": "Long leave", "due_date": st.column_config.DateColumn("Due date", format="DD/MM/YYYY")})
            if st.button(f"Save {month_label(new)} list", type="primary"):
                out = []
                for base, e in zip(draft.to_dict("records"), ed.to_dict("records")):
                    if not e["keep"]:
                        continue
                    leave = bool(e["long_leave"])
                    has = not (pd.isna(e["due"]) and pd.isna(e["cf"]))
                    out.append({**base, "balance": e["balance"], "due": "" if leave else e["due"],
                                "cf": "" if leave else e["cf"],
                                "actual_due": "" if leave or not has else num(e["due"]) + num(e["cf"]),
                                "long_leave": "Yes" if leave else "",
                                "due_date": "" if pd.isna(e["due_date"]) else iso(e["due_date"])})
                with store.lock():
                    store.load.clear()
                    if (store.load("Dues")["month"] == new).any():
                        done("That month was already started.")
                    store.add_many("Dues", out)
                log("Director", "Month started", f"{new}, {len(out)} students")
                done(f"{month_label(new)} started with {len(out)} students.")

    with st.expander("Recent changes to fees and students"):
        st.dataframe(store.load("Log").iloc[::-1].head(200), hide_index=True, width="stretch")


# ================= start =================
def main():
    if not st.secrets.get("director_password"):
        st.title(APP_TITLE)
        st.error("Setup is not finished. Add director_password in the app's Secrets. See README.md.")
        return
    user = st.session_state.get("user")
    if not user:
        sign_in()
        return
    staff = store.load("Staff")
    if user["role"] == "director":
        header("Director", f"{CENTRE} · {today:%A, %d %B %Y}")
        pages = {"Daily review": director_daily, "Fee dues": director_dues,
                 "Reports": director_reports, "Setup": director_setup}
        first = "Setup" if staff.empty else "Daily review"
        page = st.segmented_control("Page", list(pages), default=first, label_visibility="collapsed",
                                    key="d_page") or first
        active = staff[staff["active"] == "Yes"].sort_values("name")
        if page != "Setup" and staff.empty:
            st.info("Open Setup first to bring in your Excel report.")
        else:
            pages[page](active if page == "Daily review" else staff.sort_values("name"))
        return
    me = staff[(staff["staff_id"].astype(str) == user["id"]) & (staff["active"] == "Yes")]
    if me.empty:
        st.session_state.clear()
        st.rerun()
    me = me.iloc[0]
    header(me["name"], f"{me['department']} · {today:%A, %d %B %Y}")
    pages = {"Daily report": trainer_report, "Students and fees": trainer_students,
             "My feedback": trainer_history, "Help": lambda _: help_page()}
    page = st.segmented_control("Page", list(pages), default="Daily report",
                                label_visibility="collapsed", key="t_page") or "Daily report"
    pages[page](me)


try:
    main()
except Exception as e:                       # rerun/stop signals are not Exceptions of this kind
    if type(e).__module__.startswith("streamlit.runtime.scriptrunner"):
        raise
    print("APP ERROR:", type(e).__name__, e)  # visible to the owner under Manage app > Logs
    st.error("Something went wrong and the last action may not have been saved. "
             "Please wait a minute, refresh and check. If it continues, tell the app owner.")
