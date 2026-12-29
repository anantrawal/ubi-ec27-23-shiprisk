import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from dotenv import load_dotenv; load_dotenv()
from db.session import engine
from models.orm import Base
print("Creating tables...")
Base.metadata.create_all(bind=engine)
print("Tables ready.")
