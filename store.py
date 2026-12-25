"""Saves to a private Google Sheet, or to local files when testing on a computer."""
import csv
import threading
from pathlib import Path

import pandas as pd
import streamlit as st

from logic import FIELDS

TABLES = {
    "Staff": ["staff_id", "name", "department", "pin_hash", "active"],
    "Reports": ["key", "staff_id", "date", "day_type", *FIELDS, "total", "remarks",
                "submitted_at", "updated_at"],
    "Reviews": ["key", "staff_id", "date", "c1", "c2", "c3", "c4", "average", "remark",
                "status", "reviewed_at"],
    "Dues": ["key", "month", "staff_id", "centre", "sarf", "student", "admission", "course",
             "balance", "due", "cf", "actual_due", "long_leave", "collected", "due_date", "followup"],
    "Log": ["time", "who", "action", "detail"],
}


class GoogleStore:
    permanent = True

    def __init__(self, info, sheet_id):
        import gspread
        client = gspread.service_account_from_dict(dict(info), http_client=gspread.BackOffHTTPClient)
        book = client.open_by_key(sheet_id)
        have = {w.title: w for w in book.worksheets()}
        self.ws = {}
        for name, cols in TABLES.items():
            w = have.get(name) or book.add_worksheet(name, rows=200, cols=len(cols))
            first = w.row_values(1)
            if not first:
                w.update([cols], "A1", value_input_option="RAW")
            elif first != cols:
                raise ValueError(f"The '{name}' tab has different headings. Use a new, blank Google Sheet.")
            self.ws[name] = w

    def rows(self, table):
        return self.ws[table].get_all_values(value_render_option="UNFORMATTED_VALUE")[1:]

    def set_row(self, table, index, row):
        self.ws[table].update([row], f"A{index + 2}", value_input_option="RAW")

    def add_rows(self, table, rows):
        self.ws[table].append_rows(rows, value_input_option="RAW", table_range="A1")


class LocalStore:
    permanent = False

    def __init__(self, folder="local_data"):
        self.dir = Path(folder)
        self.dir.mkdir(exist_ok=True)
        for name, cols in TABLES.items():
            if not self._p(name).exists():
                self._write(name, [cols])

    def _p(self, name):
        return self.dir / f"{name}.csv"

    def _write(self, name, rows):
        with open(self._p(name), "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(rows)

    def _all(self, name):
        with open(self._p(name), newline="", encoding="utf-8") as f:
            return list(csv.reader(f))

    def rows(self, table):
        return self._all(table)[1:]

    def set_row(self, table, index, row):
        data = self._all(table)
        data[index + 1] = row
        self._write(table, data)

    def add_rows(self, table, rows):
        self._write(table, self._all(table) + rows)


@st.cache_resource(show_spinner="Opening saved records…")
def backend():
    if "gcp_service_account" in st.secrets:
        return GoogleStore(st.secrets["gcp_service_account"], st.secrets["sheet_id"])
    return LocalStore()


@st.cache_resource
def lock():
    return threading.RLock()


def _frame(table, rows):
    cols = TABLES[table]
    return pd.DataFrame([(list(r) + [""] * len(cols))[:len(cols)] for r in rows], columns=cols, dtype=object)


@st.cache_data(ttl=20, show_spinner=False)
def load(table):
    return _frame(table, backend().rows(table))


def _clean(v):
    if v is None or (isinstance(v, float) and v != v):
        return ""
    return v.item() if hasattr(v, "item") else v


def save(table, key, values):
    """Change one row, or add it. Reads the latest copy first so other people's edits are kept."""
    cols = TABLES[table]
    with lock():
        rows = backend().rows(table)
        for i, r in enumerate(rows):
            if r and str(r[0]) == key:
                old = dict(zip(cols, list(r) + [""] * (len(cols) - len(r))))
                backend().set_row(table, i, [_clean({**old, **values}[c]) for c in cols])
                break
        else:
            backend().add_rows(table, [[_clean({cols[0]: key, **values}.get(c, "")) for c in cols]])
        load.clear()


def add_many(table, records):
    if records:
        with lock():
            backend().add_rows(table, [[_clean(r.get(c, "")) for c in TABLES[table]] for r in records])
            load.clear()
