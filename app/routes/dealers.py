
from flask import Blueprint, jsonify, request

from app.models import Dealer
from app.extensions import get_db
from app.utils.auth import admin_required
from bson import ObjectId
from app.services.geocoding import geocode_address


dealers_bp = Blueprint("dealers", __name__, url_prefix="/api/dealers")


@dealers_bp.route("", methods=["GET"])
@admin_required
def list_dealers():
    dealers = list(
        get_db().dealers.find(
            {},
            {"password_hash": 0}
        ).sort("created_at", -1)
    )

    for dealer in dealers:
        dealer["id"] = str(dealer.pop("_id"))

    return jsonify({
        "success": True,
        "total": len(dealers),
        "dealers": dealers
    }), 200


@dealers_bp.route("", methods=["POST"])
@admin_required
def create_dealer():
    data = request.get_json(silent=True) or {}

    required_fields = [
        "dealer_id",
        "business_name",
        "contact_name",
        "phone",
        "password"
    ]

    missing = [
        field for field in required_fields
        if not data.get(field)
    ]

    if missing:
        return jsonify({
            "success": False,
            "message": "Missing required fields.",
            "missing_fields": missing
        }), 400

    try:
        address = data.get("address")
        coordinates = geocode_address(address) if address else None

        dealer_id = Dealer.create(
            dealer_id=data["dealer_id"],
            business_name=data["business_name"],
            contact_name=data["contact_name"],
            phone=data["phone"],
            password=data["password"],
            email=data.get("email"),
            gst_number=data.get("gst_number"),
            address=address,
            latitude=coordinates["latitude"] if coordinates else None,
            longitude=coordinates["longitude"] if coordinates else None,
        )

        return jsonify({
            "success": True,
            "message": "Dealer account created successfully.",
            "dealer_id": dealer_id
        }), 201

    except ValueError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 400


@dealers_bp.route("/<dealer_id>/status", methods=["PATCH"])
@admin_required
def update_dealer_status(dealer_id):
    if not ObjectId.is_valid(dealer_id):
        return jsonify({
            "success": False,
            "message": "Invalid dealer ID."
        }), 400

    data = request.get_json(silent=True) or {}
    status = data.get("status")

    try:
        updated = Dealer.update_status(dealer_id, status)

        if not updated:
            return jsonify({
                "success": False,
                "message": "Dealer not found or status unchanged."
            }), 404

        return jsonify({
            "success": True,
            "message": "Dealer status updated successfully."
        }), 200

    except ValueError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 400


@dealers_bp.route("/<dealer_id>", methods=["PATCH"])
@admin_required
def update_dealer(dealer_id):
    if not ObjectId.is_valid(dealer_id):
        return jsonify({
            "success": False,
            "message": "Invalid dealer ID."
        }), 400

    data = request.get_json(silent=True) or {}

    allowed_fields = [
        "business_name",
        "contact_name",
        "phone",
        "email",
        "gst_number",
        "address",
        "latitude",
        "longitude"
    ]

    updates = {}

    for field in allowed_fields:
        if field in data:
            value = data[field]

            if field in ["latitude", "longitude"]:
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    return jsonify({
                        "success": False,
                        "message": f"Invalid value for {field}."
                    }), 400

                if field == "latitude" and not -90 <= value <= 90:
                    return jsonify({
                        "success": False,
                        "message": "Latitude must be between -90 and 90."
                    }), 400

                if field == "longitude" and not -180 <= value <= 180:
                    return jsonify({
                        "success": False,
                        "message": "Longitude must be between -180 and 180."
                    }), 400

                updates[field] = value

            else:
                if not isinstance(value, str):
                    return jsonify({
                        "success": False,
                        "message": f"Invalid value for {field}."
                    }), 400

                updates[field] = value.strip()

    if not updates:
        return jsonify({
            "success": False,
            "message": "No valid fields provided for update."
        }), 400

    for field in ["business_name", "contact_name", "phone"]:
        if field in updates and not updates[field]:
            return jsonify({
                "success": False,
                "message": f"{field} cannot be empty."
            }), 400

    result = get_db().dealers.update_one(
        {"_id": ObjectId(dealer_id)},
        {"$set": updates}
    )

    if result.matched_count == 0:
        return jsonify({
            "success": False,
            "message": "Dealer not found."
        }), 404

    return jsonify({
        "success": True,
        "message": "Dealer details updated successfully."
    }), 200


@dealers_bp.route("/<dealer_id>/reset-password", methods=["PATCH"])
@admin_required
def reset_dealer_password(dealer_id):
    if not ObjectId.is_valid(dealer_id):
        return jsonify({
            "success": False,
            "message": "Invalid dealer ID."
        }), 400

    data = request.get_json(silent=True) or {}
    new_password = data.get("password")

    if not new_password:
        return jsonify({
            "success": False,
            "message": "New password is required."
        }), 400

    try:
        updated = Dealer.reset_password(
            dealer_id,
            new_password
        )

        if not updated:
            return jsonify({
                "success": False,
                "message": "Dealer not found."
            }), 404

        return jsonify({
            "success": True,
            "message": "Dealer password reset successfully. Password change is required on next login."
        }), 200

    except ValueError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 400

@dealers_bp.route("/map-locations", methods=["GET"])
def get_dealer_map_locations():
    dealers = get_db().dealers.find(
        {
            "status": "approved",
            "is_active": True,
            "latitude": {"$exists": True},
            "longitude": {"$exists": True}
        },
        {
            "_id": 0,
            "latitude": 1,
            "longitude": 1,
            "address": 1
        }
    )

    locations = []

    for dealer in dealers:
        try:
            latitude = float(dealer["latitude"])
            longitude = float(dealer["longitude"])

            if not (-90 <= latitude <= 90):
                continue

            if not (-180 <= longitude <= 180):
                continue

            locations.append({
                "latitude": latitude,
                "longitude": longitude
            })

        except (TypeError, ValueError, KeyError):
            continue

    return jsonify({
        "success": True,
        "total": len(locations),
        "locations": locations
    }), 200