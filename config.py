import os


class Config:
    UPLOAD_FOLDER = 'uploads'
    DB_FILE = 'mofa_auth_portal.db'


def ensure_directories():
    os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)