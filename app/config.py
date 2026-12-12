
import os
import re
from pathlib import Path
from dotenv import load_dotenv


# --------------------------------------------------
# ENVIRONMENT CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"

load_dotenv(dotenv_path=ENV_FILE, override=True)


# --------------------------------------------------
# CORS ORIGIN CLEANER
# --------------------------------------------------


def clean_origins(value):
    origins = []

    for item in value.split(","):
        item = item.strip()

        # Convert Markdown links into plain URLs
        item = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", item)

        # Remove escaped colons
        item = item.replace("\\:", ":")

        # Remove trailing slash
        item = item.rstrip("/")

        if item:
            origins.append(item)

    return origins


# --------------------------------------------------
# APPLICATION CONFIGURATION
# --------------------------------------------------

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

    # --------------------------------------------------
    # CLOUDINARY CONFIGURATION
    # --------------------------------------------------

    CLOUDINARY_CLOUD_NAME = os.getenv("CLOUDINARY_CLOUD_NAME")
    CLOUDINARY_API_KEY = os.getenv("CLOUDINARY_API_KEY")
    CLOUDINARY_API_SECRET = os.getenv("CLOUDINARY_API_SECRET")

    # Maximum multipart request size: 32 MB
    MAX_CONTENT_LENGTH = 32 * 1024 * 1024

    # --------------------------------------------------
    # FRONTEND CORS
    # --------------------------------------------------

    FRONTEND_ORIGINS = clean_origins(
        os.getenv(
            "FRONTEND_ORIGINS",
            "http://localhost:8443"
        )
    )

    # --------------------------------------------------
    # CONFIGURATION VALIDATION
    # --------------------------------------------------

    @classmethod
    def validate(cls):

        # Required application environment variables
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

        # MongoDB database validation
        if not cls.MONGO_DB_NAME:
            raise ValueError(
                "MONGO_DB_NAME cannot be empty."
            )

        # Frontend CORS validation
        if not cls.FRONTEND_ORIGINS:
            raise ValueError(
                "At least one frontend origin is required."
            )

        # Cloudinary validation
        cloudinary_required = [
            "CLOUDINARY_CLOUD_NAME",
            "CLOUDINARY_API_KEY",
            "CLOUDINARY_API_SECRET",
        ]

        missing_cloudinary = [
            key for key in cloudinary_required
            if not getattr(cls, key)
        ]

        if missing_cloudinary:
            raise ValueError(
                "Missing Cloudinary configuration: "
                + ", ".join(missing_cloudinary)
            )

        print("Configuration validated successfully.")

        print(
            "Cloudinary configured:",
            bool(cls.CLOUDINARY_CLOUD_NAME),
            bool(cls.CLOUDINARY_API_KEY),
            bool(cls.CLOUDINARY_API_SECRET)
        )
