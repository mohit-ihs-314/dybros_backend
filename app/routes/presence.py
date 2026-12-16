
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from flask import Blueprint, jsonify
from flask_jwt_extended import get_jwt_identity

from app.extensions import get_db
from app.utils.auth import admin_required, dealer_required


presence_bp = Blueprint(
    "presence",
    __name__,
    url_prefix="/api/presence"
)

ONLINE_WINDOW_SECONDS = 90


@presence_bp.route("/heartbeat", methods=["POST"])
@dealer_required
def dealer_heartbeat():
    dealer_id = get_jwt_identity()
    now = datetime.now(timezone.utc)

    result = get_db().dealers.update_one(
        {
            "_id": ObjectId(dealer_id),
            "is_active": True,
            "status": "approved"
        },
        {
            "$set": {
                "last_seen": now
            }
        }
    )

    if result.matched_count == 0:
        return jsonify({
            "success": False,
            "message": "Dealer account is unavailable."
        }), 403

    return jsonify({
        "success": True,
        "message": "Heartbeat received.",
        "last_seen": now.isoformat()
    }), 200


@presence_bp.route("/dealers", methods=["GET"])
@admin_required
def get_online_dealers():
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=ONLINE_WINDOW_SECONDS)

    dealers = list(
        get_db().dealers.find(
            {
                "is_active": True,
                "status": "approved",
                "last_seen": {"$gte": cutoff}
            },
            {
                "password_hash": 0
            }
        ).sort("last_seen", -1)
    )

    online_dealers = []

    for dealer in dealers:
        last_seen = dealer.get("last_seen")

        online_dealers.append({
            "id": str(dealer["_id"]),
            "dealer_id": dealer.get("dealer_id"),
            "business_name": dealer.get("business_name"),
            "contact_name": dealer.get("contact_name"),
            "phone": dealer.get("phone"),
            "email": dealer.get("email"),
            "last_seen": (
                last_seen.isoformat()
                if last_seen else None
            )
        })

    return jsonify({
        "success": True,
        "online_count": len(online_dealers),
        "online_dealers": online_dealers,
        "checked_at": now.isoformat(),
        "online_window_seconds": ONLINE_WINDOW_SECONDS
    }), 200
