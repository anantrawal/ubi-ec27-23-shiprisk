"""
Seed script: creates demo users and verifies the schema.
Run once after docker compose up:
    docker compose exec backend python db/seed.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from dotenv import load_dotenv
load_dotenv()

from db.session import SessionLocal
from models.orm import User
from core.security import hash_password


def seed():
    db = SessionLocal()
    try:
        users = [
            User(
                username="analyst_user",
                email="analyst@shiprisk.local",
                hashed_password=hash_password("analyst123"),
                role="analyst",
                is_active=True,
            ),
            User(
                username="lead_user",
                email="lead@shiprisk.local",
                hashed_password=hash_password("lead123"),
                role="lead",
                is_active=True,
            ),
        ]
        for u in users:
            existing = db.query(User).filter(User.username == u.username).first()
            if not existing:
                db.add(u)
                print(f"Created user: {u.username} (role={u.role})")
            else:
                # Update password hash
                existing.hashed_password = u.hashed_password
                print(f"Updated user: {u.username}")

        db.commit()
        print("Seed complete.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
