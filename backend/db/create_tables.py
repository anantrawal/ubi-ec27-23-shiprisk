"""Creates all tables from ORM models before seed runs."""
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
