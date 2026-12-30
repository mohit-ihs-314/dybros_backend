
from flask import Flask
from flask_cors import CORS
from flask_jwt_extended import JWTManager

from app.config import Config
from app.extensions import init_mongodb
from app.database import initialize_database

from app.routes.health import health_bp
from app.routes.auth import auth_bp
from app.routes.products import products_bp
from app.routes.orders import orders_bp
from app.routes.dealers import dealers_bp
from app.routes.invoices import invoices_bp
from app.routes.presence import presence_bp
from app.routes.carts import carts_bp
from app.routes.media import media_bp


def create_app():
    """
    Create and configure the DYABROS Flask application.
    """

    app = Flask(__name__)

    # --------------------------------------------------
    # LOAD CONFIGURATION
    # --------------------------------------------------

    app.config.from_object(Config)

    # Validate configuration
    Config.validate()

    # --------------------------------------------------
    # CORS CONFIGURATION
    # --------------------------------------------------

    cors_origins = Config.FRONTEND_ORIGINS

    if isinstance(cors_origins, str):
        cors_origins = [
            origin.strip().rstrip("/")
            for origin in cors_origins.split(",")
            if origin.strip()
        ]

    CORS(
        app,
        resources={
            r"/api/*": {
                "origins": cors_origins
            }
        },
        methods=[
            "GET",
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
            "OPTIONS"
        ],
        allow_headers=[
            "Content-Type",
            "Authorization",
            "Accept"
        ],
        supports_credentials=True,
        max_age=600
    )

    app.logger.info("CORS allowed origins: %s", cors_origins)

    # --------------------------------------------------
    # JWT INITIALIZATION
    # --------------------------------------------------

    JWTManager(app)

    # --------------------------------------------------
    # MONGODB INITIALIZATION
    # --------------------------------------------------

    init_mongodb(app)

    # --------------------------------------------------
    # DATABASE INITIALIZATION
    # --------------------------------------------------

    database_info = initialize_database()

    app.logger.info(
        "DYABROS database initialized: %s",
        database_info
    )

    # --------------------------------------------------
    # REGISTER BLUEPRINTS
    # --------------------------------------------------

    app.register_blueprint(health_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(products_bp)
    app.register_blueprint(orders_bp)
    app.register_blueprint(dealers_bp)
    app.register_blueprint(invoices_bp)
    app.register_blueprint(presence_bp)
    app.register_blueprint(carts_bp)
    app.register_blueprint(media_bp)

    return app
