
import os
from pathlib import Path
from pymongo import MongoClient
from dotenv import load_dotenv

# Locate .env in the same directory as database.py
BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"

load_dotenv(ENV_FILE)

MONGO_URI = os.getenv("MONGO_URI")

# Prevent accidental localhost connections
if not MONGO_URI:
    raise ValueError(
        f"MONGO_URI not found! Check your .env file: {ENV_FILE}"
    )

if not MONGO_URI.startswith("mongodb+srv://"):
    raise ValueError(
        "Invalid MongoDB Atlas URI. Expected mongodb+srv://"
    )

# Connect to MongoDB Atlas
client = MongoClient(
    MONGO_URI,
    serverSelectionTimeoutMS=10000
)

db = client["siet_auditorium"]

try:
    client.admin.command("ping")
    print("Successfully connected to MongoDB Atlas!")
    print("Database:", db.name)

except Exception as e:
    print("MongoDB connection failed:", e)

