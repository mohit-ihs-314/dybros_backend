
from datetime import datetime, timedelta, timezone
import math

from bson import ObjectId
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity

from app.extensions import get_db
from app.utils.auth import admin_required, dealer_required


carts_bp = Blueprint("carts", __name__, url_prefix="/api/carts")

ABANDONMENT_MINUTES = 1


def get_current_dealer_id():
    return str(get_jwt_identity())


def serialize_cart(cart, dealer=None):
    dealer = dealer or {}

    return {
        "id": str(cart["_id"]),
        "dealer_id": cart.get("dealer_id"),
        "business_name": dealer.get("business_name", "Unknown Dealer"),
        "contact_name": dealer.get("contact_name", ""),
        "phone": dealer.get("phone", ""),
        "email": dealer.get("email", ""),
        "items": cart.get("items", []),
        "subtotal": cart.get("subtotal", 0),
        "total": cart.get("total", 0),
        "status": cart.get("status", "active"),
        "created_at": (
            cart["created_at"].isoformat()
            if cart.get("created_at") else None
        ),
        "updated_at": (
            cart["updated_at"].isoformat()
            if cart.get("updated_at") else None
        ),
    }


# ---------------------------------------------------------
# SAVE / UPDATE CURRENT DEALER CART
# ---------------------------------------------------------

@carts_bp.route("/current", methods=["PUT"])
@dealer_required
def sync_current_cart():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "A valid JSON request body is required."
        }), 400

    items = data.get("items")

    if not isinstance(items, list):
        return jsonify({
            "success": False,
            "message": "Cart items must be a list."
        }), 400

    dealer_id = get_current_dealer_id()
    db = get_db()
    now = datetime.now(timezone.utc)

    # An empty cart should no longer appear as abandoned.
    if not items:
        db.carts.delete_one({"dealer_id": dealer_id})

        return jsonify({
            "success": True,
            "message": "Cart cleared."
        }), 200

    clean_items = []
    subtotal = 0

    for item in items:
        if not isinstance(item, dict):
            return jsonify({
                "success": False,
                "message": "Invalid cart item."
            }), 400

        name = str(item.get("name", "")).strip()
        sku = str(item.get("sku", "")).strip()
        product_id = str(item.get("product_id", "")).strip()

        try:
            quantity = int(item.get("quantity", 0))
            price = float(item.get("price", 0))
        except (TypeError, ValueError):
            return jsonify({
                "success": False,
                "message": "Invalid product quantity or price."
            }), 400

        if (
            not name
            or quantity <= 0
            or not math.isfinite(price)
            or price < 0
        ):
            return jsonify({
                "success": False,
                "message": "Invalid cart product details."
            }), 400

        line_total = round(price * quantity, 2)
        subtotal += line_total

        clean_items.append({
            "product_id": product_id,
            "name": name,
            "sku": sku,
            "quantity": quantity,
            "price": round(price, 2),
            "line_total": line_total,
        })

    subtotal = round(subtotal, 2)
    total = round(subtotal * 1.18, 2)

    db.carts.update_one(
        {"dealer_id": dealer_id},
        {
            "$set": {
                "items": clean_items,
                "subtotal": subtotal,
                "total": total,
                "status": "active",
                "updated_at": now,
            },
            "$setOnInsert": {
                "dealer_id": dealer_id,
                "created_at": now,
            },
        },
        upsert=True,
    )

    return jsonify({
        "success": True,
        "message": "Cart saved successfully.",
        "subtotal": subtotal,
        "total": total,
    }), 200


# ---------------------------------------------------------
# MARK CART AS CONVERTED AFTER SUCCESSFUL ORDER
# ---------------------------------------------------------

@carts_bp.route("/current/convert", methods=["POST"])
@dealer_required
def convert_current_cart():
    data = request.get_json(silent=True) or {}
    order_id = str(data.get("order_id", "")).strip()

    if not ObjectId.is_valid(order_id):
        return jsonify({
            "success": False,
            "message": "A valid order ID is required."
        }), 400

    dealer_id = get_current_dealer_id()
    db = get_db()

    result = db.carts.update_one(
        {
            "dealer_id": dealer_id,
            "status": "active",
        },
        {
            "$set": {
                "status": "converted",
                "order_id": order_id,
                "converted_at": datetime.now(timezone.utc),
            }
        }
    )

    return jsonify({
        "success": True,
        "message": (
            "Cart marked as converted."
            if result.modified_count
            else "No active cart found."
        ),
    }), 200


# ---------------------------------------------------------
# GET ABANDONED CARTS - ADMIN
# ---------------------------------------------------------

@carts_bp.route("/abandoned", methods=["GET"])
@admin_required
def get_abandoned_carts():
    db = get_db()

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=ABANDONMENT_MINUTES)

    # Automatically mark carts inactive for at least 1 hour.
    db.carts.update_many(
        {
            "status": "active",
            "updated_at": {"$lte": cutoff},
        },
        {
            "$set": {
                "status": "abandoned",
                "abandoned_at": now,
            }
        }
    )

    carts = list(
        db.carts.find({
            "status": "abandoned"
        }).sort("updated_at", -1)
    )

    results = []

    for cart in carts:
        dealer = {}

        dealer_id = cart.get("dealer_id", "")

        if ObjectId.is_valid(dealer_id):
            dealer = db.dealers.find_one(
                {"_id": ObjectId(dealer_id)},
                {"password_hash": 0}
            ) or {}

        results.append(serialize_cart(cart, dealer))

    return jsonify({
        "success": True,
        "total": len(results),
        "carts": results,
    }), 200
