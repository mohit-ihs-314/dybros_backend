import os
from pathlib import Path
from dotenv import load_dotenv


# --------------------------------------------------
# ENVIRONMENT CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"

load_dotenv(dotenv_path=ENV_FILE)

def clean_origins(value):
    import re
    origins = []
    for item in value.split(","):
        item = item.strip()
        item = re.sub(r"^\[([^\]]+)\]\([^)]+\)$", r"\1", item)
        item = item.replace("\\:", ":")
        if item:
            origins.append(item)
    return origins


class Config:

    # Application
    APP_NAME = os.getenv("APP_NAME", "DYABROS")
    DEBUG = os.getenv("DEBUG", "False").lower() == "true"
    PORT = int(os.getenv("PORT", 5000))

    # Security
    SECRET_KEY = os.getenv("SECRET_KEY")
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")

    # MongoDB
    MONGO_URI = os.getenv("MONGO_URI")
    MONGO_DB_NAME = os.getenv("MONGO_DB_NAME", "dyabros_db")

    # Cloudinary image storage (persistent external storage for Render)
    CLOUDINARY_CLOUD_NAME = os.getenv("ujf3egqt")
    CLOUDINARY_API_KEY = os.getenv("278842526583159")
    CLOUDINARY_API_SECRET = os.getenv("zAZs__2oWu8TM60zjVvYvJ_CCug")
    MAX_CONTENT_LENGTH = 32 * 1024 * 1024  # 32 MB total multipart request limit

    # Frontend CORS
    FRONTEND_ORIGINS = clean_origins(
        os.getenv(
            "FRONTEND_ORIGINS",
            "http" + chr(58) + chr(47) + chr(47) + "localhost:8443"
        )
    )

    @classmethod
    def validate(cls):

        required = [
            "SECRET_KEY",
            "JWT_SECRET_KEY",
            "MONGO_URI",
        ]

        missing = [
            key for key in required
            if not getattr(cls, key)
        ]

        if missing:
            raise ValueError(
                "Missing required environment variables: "
                + ", ".join(missing)
            )

        if not cls.MONGO_DB_NAME:
            raise ValueError("MONGO_DB_NAME cannot be empty.")

        if not cls.FRONTEND_ORIGINS:
            raise ValueError("At least one frontend origin is required.")
