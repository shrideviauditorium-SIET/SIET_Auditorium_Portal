import os
from pathlib import Path
import certifi
from dotenv import load_dotenv
from pymongo import MongoClient
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"
load_dotenv(ENV_FILE)

MONGO_URI = os.getenv("MONGO_URI")
if not MONGO_URI:
    try:
        MONGO_URI = st.secrets.get("MONGO_URI")
    except Exception:
        MONGO_URI = None

if not MONGO_URI:
    raise ValueError(
        f"MONGO_URI not found! Set it in Streamlit Secrets or {ENV_FILE}"
    )

if not MONGO_URI.startswith("mongodb+srv://"):
    raise ValueError("Invalid MongoDB Atlas URI. Expected mongodb+srv://")

client = MongoClient(
    MONGO_URI,
    tls=True,
    tlsCAFile=certifi.where(),
    serverSelectionTimeoutMS=20000,
)

db = client["siet_auditorium"]
