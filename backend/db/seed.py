"""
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
