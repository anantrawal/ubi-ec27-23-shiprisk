import sys

def edit(path, edits):
    s = open(path).read()
    print(path)
    for label, old, new, marker in edits:
        if marker in s:
            print(f"  already applied: {label}")
        elif s.count(old) != 1:
            sys.exit(f"  FAILED: {label}. Send me {path}")
        else:
            s = s.replace(old, new)
            print(f"  applied: {label}")
    open(path, "w").write(s)

edit("pipelines/gold/aggregate.py", [
    ("one statement per line in risk_level",
     '        if s >= 75: return "critical"\n        if s >= 50: return "high"\n        if s >= 25: return "medium"\n        return "low"\n',
     '        if s >= 75:\n            return "critical"\n        if s >= 50:\n            return "high"\n        if s >= 25:\n            return "medium"\n        return "low"\n',
     'if s >= 75:\n'),
])

# run_pipeline.py: put every import at the top, then call load_dotenv()
p = "pipelines/run_pipeline.py"
s = open(p).read()
print(p)
if "load_dotenv()\n\nSILVER_DIR" in s:
    print("  already applied: imports at top")
else:
    start, end = s.index("import argparse"), s.index("SILVER_DIR =")
    header = (
        "import argparse\n"
        "import uuid\n"
        "from datetime import datetime, timezone\n"
        "from pathlib import Path\n\n"
        "import pandas as pd\n"
        "from dotenv import load_dotenv\n\n"
        "from bronze.generator import generate\n"
        "from gold.aggregate import (\n"
        "    compute_lane_performance,\n"
        "    compute_risk_scores,\n"
        "    load_to_postgres,\n"
        ")\n"
        "from silver.transform import run as silver_run\n\n"
        "load_dotenv()\n\n"
    )
    open(p, "w").write(s[:start] + header + s[end:])
    print("  applied: imports at top")

def replace_if_present(path, old, new):
    s = open(path).read()
    print(path)
    if old in s:
        open(path, "w").write(s.replace(old, new))
        print("  applied: use .is_(True)")
    else:
        print("  already applied: use .is_(True)")

replace_if_present("backend/core/dependencies.py", "User.is_active == True", "User.is_active.is_(True)")
replace_if_present("backend/routers/auth.py", "User.is_active == True", "User.is_active.is_(True)")
replace_if_present("backend/routers/shipments.py", "Shipment.is_in_transit == True", "Shipment.is_in_transit.is_(True)")

# startup scripts must adjust sys.path before importing project modules, so mark that intentionally
open("backend/db/create_tables.py", "w").write('''"""Creates all tables from ORM models before seed runs."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from db.session import engine  # noqa: E402
from models.orm import Base  # noqa: E402

print("Creating tables...")
Base.metadata.create_all(bind=engine)
print("Tables ready.")
''')
print("backend/db/create_tables.py\n  rewritten")

open("backend/db/seed.py", "w").write('''"""
Seed script: creates demo users.
Uses bcrypt directly instead of passlib to avoid version conflicts.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

import bcrypt  # noqa: E402
from db.session import SessionLocal  # noqa: E402
from models.orm import User  # noqa: E402


def make_hash(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def seed():
    db = SessionLocal()
    try:
        for username, email, password, role in [
            ("analyst_user", "analyst@shiprisk.local", "analyst123", "analyst"),
            ("lead_user",    "lead@shiprisk.local",    "lead123",    "lead"),
        ]:
            existing = db.query(User).filter(User.username == username).first()
            if not existing:
                db.add(User(
                    username=username, email=email,
                    hashed_password=make_hash(password),
                    role=role, is_active=True,
                ))
                print(f"Created: {username}")
            else:
                existing.hashed_password = make_hash(password)
                print(f"Updated: {username}")
        db.commit()
        print("Seed complete.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
''')
print("backend/db/seed.py\n  rewritten")
print("Done.")
