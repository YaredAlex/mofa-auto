import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")

    UPLOAD_FOLDER = os.environ.get(
        "UPLOAD_FOLDER",
        str(BASE_DIR / "uploads")
    )
    DB_FILE = 'mofa_auth_portal.db'


def ensure_directories():
    os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)