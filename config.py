"""Settings you can safely edit. No names, PINs or student data belong here."""

APP_TITLE = "Daily Activity Report"
CENTRE = "A-KSD"
TIMEZONE = "Asia/Kolkata"

BATCHES = ["9:00 – 11:00", "11:00 – 1:00", "1:30 – 3:00", "3:00 – 5:00"]

# What the director scores each day, 1 (poor) to 5 (excellent). Keep exactly four.
CRITERIA = [
    "Report complete and on time",
    "Batches and student attendance",
    "Use of time without students",
    "Fee follow-up",
]

DAY_TYPES = ["Working day", "Leave", "Holiday"]
EDIT_DAYS_BACK = 7       # how many past days a trainer can still fill in or correct
MIN_PIN_LENGTH = 6
MAX_LOGIN_TRIES = 5
LOCK_MINUTES = 5
