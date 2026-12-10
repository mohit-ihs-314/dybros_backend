
from datetime import datetime, timezone
from bson import ObjectId
from flask import Blueprint, jsonify, request, send_file
from flask_jwt_extended import get_jwt, get_jwt_identity
import math

from app.extensions import get_db
from app.models import Order
from app.models.invoice import Invoice
from app.utils.invoice_pdf import generate_order_availability_pdf
from app.utils.auth import (
    admin_or_dealer_required,
    admin_required,
    dealer_required,
)


orders_bp = Blueprint("orders", __name__, url_prefix="/api/orders")


def serialize_order(order):
    """Convert a MongoDB order into a JSON-safe response."""

    serialized_items = []

    for item in order.get("items", []):

        serialized_items.append({
            # Matched inventory product.
            # This can be None for quote-required items.
            "product_id": item.get("product_id"),
            "name": item.get("name"),
            "sku": item.get("sku"),

            # Original dealer-requested product.
            "requested_brand": item.get("requested_brand"),
            "requested_model": item.get("requested_model"),
            "requested_variant": item.get("requested_variant"),
            "requested_name": item.get("requested_name"),
            "requested_sku": item.get("requested_sku"),

            # Pricing.
            "price": float(item.get("price", 0) or 0),
            "line_total": float(item.get("line_total", 0) or 0),

            # Quantities.
            "quantity": item.get("quantity", 0),
            "requested_quantity": item.get(
                "requested_quantity",
                item.get("quantity", 0)
            ),
            "stock_at_order": item.get(
                "stock_at_order",
                item.get("available_quantity", 0)
            ),
            "available_quantity": item.get(
                "available_quantity", 0
            ),
            "pending_quantity": item.get("pending_quantity", 0),

            # Availability.
            "availability_status": item.get(
                "availability_status",
                "In Stock"
            ),
        })

    return {
        "id": str(order["_id"]),
        "order_number": order.get("order_number"),
        "dealer_id": order.get("dealer_id"),
        "dealer_code": order.get("dealer_code"),

        "business_name": order.get("business_name"),
        "contact_name": order.get("contact_name"),
        "phone": order.get("phone"),
        "email": order.get("email"),
        "gst_number": order.get("gst_number"),
        "address": order.get("address"),

        "items": serialized_items,

        "subtotal": float(order.get("subtotal", 0) or 0),
        "gst_rate": float(order.get("gst_rate", 0) or 0),
        "gst": float(order.get("gst", 0) or 0),
        "total": float(order.get("total", 0) or 0),

        "notes": order.get("notes", ""),
        "status": order.get("status", "Awaiting Confirmation"),
        "payment_status": order.get("payment_status", "Pending"),

        "amount_paid": round(
            float(order.get("amount_paid", 0) or 0), 2
        ),

        "outstanding_amount": round(
            float(
                order.get(
                    "outstanding_amount",
                    order.get("total", 0)
                ) or 0
            ), 2
        ),

        "payments": [
            {
                "amount": payment.get("amount", 0),
                "payment_method": payment.get(
                    "payment_method", "Other"
                ),
                "reference": payment.get("reference", ""),
                "notes": payment.get("notes", ""),
                "received_at": (
                    payment["received_at"].astimezone(
                        timezone.utc
                    ).isoformat()
                    if payment.get("received_at")
                    else None
                ),
            }
            for payment in order.get("payments", [])
        ],

        "created_at": (
            order["created_at"].astimezone(
                timezone.utc
            ).isoformat()
            if order.get("created_at")
            else None
        ),

        "updated_at": (
            order["updated_at"].astimezone(
                timezone.utc
            ).isoformat()
            if order.get("updated_at")
            else None
        ),
    }


def has_unresolved_quote_items(order):
    """Check whether an order still contains items requiring a quote."""

    for item in order.get("items", []):

        if item.get("availability_status") == "Quote Required":
            return True

        # A requested variant without an assigned inventory product
        # must not be invoiced or confirmed.
        if (
            item.get("requested_variant")
            and not item.get("product_id")
        ):
            return True

    return False


# ---------------------------------------------------------
# CREATE ORDER
# ---------------------------------------------------------

@orders_bp.route("", methods=["POST"])
@dealer_required
def create_order():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "A valid JSON request body is required."
        }), 400

    items = data.get("items")
    notes = data.get("notes", "")

    if not isinstance(notes, str):
        return jsonify({
            "success": False,
            "message": "Order notes must be text."
        }), 400

    try:

        order = Order.create(
            dealer_id=get_jwt_identity(),
            items=items,
            notes=notes,
        )

        return jsonify({
            "success": True,
            "message": "Order placed successfully.",
            "order": serialize_order(order),
        }), 201

    except (ValueError, TypeError) as error:

        return jsonify({
            "success": False,
            "message": str(error),
        }), 400


# ---------------------------------------------------------
# GET ALL ORDERS - ADMIN
# ---------------------------------------------------------

@orders_bp.route("", methods=["GET"])
@admin_required
def get_all_orders():

    orders = list(
        get_db().orders.find().sort("created_at", -1)
    )

    return jsonify({
        "success": True,
        "total": len(orders),
        "orders": [
            serialize_order(order)
            for order in orders
        ],
    }), 200


# ---------------------------------------------------------
# GET DEALER ORDERS
# ---------------------------------------------------------

@orders_bp.route("/my-orders", methods=["GET"])
@dealer_required
def get_my_orders():

    dealer_id = get_jwt_identity()

    orders = list(
        get_db().orders.find({
            "dealer_id": dealer_id
        }).sort("created_at", -1)
    )

    return jsonify({
        "success": True,
        "total": len(orders),
        "orders": [
            serialize_order(order)
            for order in orders
        ],
    }), 200


# ---------------------------------------------------------
# GET SINGLE ORDER
# ---------------------------------------------------------

@orders_bp.route("/<order_id>", methods=["GET"])
@admin_or_dealer_required
def get_order(order_id):

    if not ObjectId.is_valid(order_id):
        return jsonify({
            "success": False,
            "message": "Invalid order ID."
        }), 400

    order = get_db().orders.find_one({
        "_id": ObjectId(order_id)
    })

    if not order:
        return jsonify({
            "success": False,
            "message": "Order not found."
        }), 404

    claims = get_jwt()

    if claims.get("role") == "dealer":

        if order.get("dealer_id") != get_jwt_identity():
            return jsonify({
                "success": False,
                "message": "You cannot access another dealer's order."
            }), 403

    return jsonify({
        "success": True,
        "order": serialize_order(order),
    }), 200


# ---------------------------------------------------------
# DOWNLOAD ORDER AVAILABILITY PDF
# ---------------------------------------------------------

@orders_bp.route(
    "/<order_id>/availability-pdf",
    methods=["GET"]
)
@admin_or_dealer_required
def download_order_availability_pdf(order_id):
    """Download the inventory snapshot captured when the order was submitted."""

    if not ObjectId.is_valid(order_id):
        return jsonify({
            "success": False,
            "message": "Invalid order ID."
        }), 400

    order = get_db().orders.find_one({
        "_id": ObjectId(order_id)
    })

    if not order:
        return jsonify({
            "success": False,
            "message": "Order not found."
        }), 404

    claims = get_jwt()

    if (
        claims.get("role") == "dealer"
        and order.get("dealer_id") != get_jwt_identity()
    ):
        return jsonify({
            "success": False,
            "message": "You cannot access another dealer's order."
        }), 403

    pdf_buffer = generate_order_availability_pdf(order)

    order_number = order.get(
        "order_number",
        str(order_id)
    )

    filename = (
        f"DYABROS-Order-Availability-{order_number}.pdf"
    )

    return send_file(
        pdf_buffer,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )


# ---------------------------------------------------------
# UPDATE ORDER STATUS - ADMIN
# ---------------------------------------------------------

@orders_bp.route("/<order_id>/status", methods=["PATCH"])
@admin_required
def update_order_status(order_id):

    if not ObjectId.is_valid(order_id):
        return jsonify({
            "success": False,
            "message": "Invalid order ID."
        }), 400

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "A valid JSON request body is required."
        }), 400

    allowed_statuses = {
        "Awaiting Confirmation",
        "Confirmed",
        "Processing",
        "Dispatched",
        "Delivered",
        "Cancelled",
    }

    allowed_payment_statuses = {
        "Pending",
        "Part Paid",
        "Paid",
    }

    updates = {}

    if "status" in data:

        status = data["status"]

        if status not in allowed_statuses:
            return jsonify({
                "success": False,
                "message": "Invalid order status."
            }), 400

        updates["status"] = status

    if "payment_status" in data:

        payment_status = data["payment_status"]

        if payment_status not in allowed_payment_statuses:
            return jsonify({
                "success": False,
                "message": "Invalid payment status."
            }), 400

        updates["payment_status"] = payment_status

    if not updates:
        return jsonify({
            "success": False,
            "message": (
                "Provide an order status or payment status to update."
            )
        }), 400

    db = get_db()
    order_oid = ObjectId(order_id)

    existing_order = db.orders.find_one({
        "_id": order_oid
    })

    if not existing_order:
        return jsonify({
            "success": False,
            "message": "Order not found."
        }), 404

    # Never confirm or invoice an order that still has quote-required items.
    resulting_status = updates.get(
        "status",
        existing_order.get("status")
    )

    if (
        resulting_status == "Confirmed"
        and has_unresolved_quote_items(existing_order)
    ):
        return jsonify({
            "success": False,
            "message": (
                "This order contains quote-required products. "
                "Assign the correct inventory product, confirm its "
                "price and availability, and resolve the requested "
                "variants before confirming the order."
            ),
        }), 400

    updates["updated_at"] = datetime.now(timezone.utc)

    result = db.orders.update_one(
        {"_id": order_oid},
        {"$set": updates}
    )

    if result.matched_count == 0:
        return jsonify({
            "success": False,
            "message": "Order not found."
        }), 404

    updated_order = db.orders.find_one({
        "_id": order_oid
    })

    # Synchronize payment status with the linked invoice.
    if "payment_status" in updates:

        db.invoices.update_many(
            {"order_id": order_oid},
            {
                "$set": {
                    "payment_status": updates["payment_status"],
                    "updated_at": datetime.now(timezone.utc),
                }
            }
        )

    invoice_created = False

    # Automatically generate an invoice for confirmed orders.
    if updated_order.get("status") == "Confirmed":

        # Additional safeguard before invoice generation.
        if has_unresolved_quote_items(updated_order):
            return jsonify({
                "success": False,
                "message": (
                    "Invoice generation blocked because the order "
                    "contains unresolved quote-required products."
                ),
            }), 400

        existing_invoice = db.invoices.find_one({
            "order_id": order_oid
        })

        if not existing_invoice:
            Invoice.create(updated_order)
            invoice_created = True

    return jsonify({
        "success": True,
        "message": "Order updated successfully.",
        "invoice_created": invoice_created,
        "order": serialize_order(updated_order),
    }), 200


# ---------------------------------------------------------
# RECORD ORDER PAYMENT - ADMIN
# ---------------------------------------------------------

@orders_bp.route(
    "/<order_id>/payments",
    methods=["POST"]
)
@admin_required
def record_order_payment(order_id):

    if not ObjectId.is_valid(order_id):
        return jsonify({
            "success": False,
            "message": "Invalid order ID."
        }), 400

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "A valid JSON request body is required."
        }), 400

    try:
        amount = float(data.get("amount"))

    except (TypeError, ValueError):
        return jsonify({
            "success": False,
            "message": "Enter a valid payment amount."
        }), 400

    if not math.isfinite(amount) or amount <= 0:
        return jsonify({
            "success": False,
            "message": "Payment amount must be greater than zero."
        }), 400

    amount = round(amount, 2)

    db = get_db()
    order_oid = ObjectId(order_id)

    order = db.orders.find_one({
        "_id": order_oid
    })

    if not order:
        return jsonify({
            "success": False,
            "message": "Order not found."
        }), 404

    # Prevent payments against an unresolved quote-only order.
    if has_unresolved_quote_items(order):
        return jsonify({
            "success": False,
            "message": (
                "Payment cannot be recorded until all "
                "quote-required products are resolved."
            ),
        }), 400

    total = round(float(order.get("total", 0)), 2)
    amount_paid = round(float(order.get("amount_paid", 0)), 2)
    outstanding = round(total - amount_paid, 2)

    if amount > outstanding:
        return jsonify({
            "success": False,
            "message": (
                f"Payment exceeds outstanding balance "
                f"of {outstanding:.2f}."
            )
        }), 400

    new_amount_paid = round(amount_paid + amount, 2)
    new_outstanding = round(total - new_amount_paid, 2)

    if new_outstanding <= 0:
        payment_status = "Paid"
    elif new_amount_paid > 0:
        payment_status = "Part Paid"
    else:
        payment_status = "Pending"

    now = datetime.now(timezone.utc)

    payment = {
        "amount": amount,
        "payment_method": str(
            data.get("payment_method", "Other")
        ).strip(),
        "reference": str(
            data.get("reference", "")
        ).strip(),
        "notes": str(
            data.get("notes", "")
        ).strip(),
        "received_at": now,
    }

    result = db.orders.update_one(
        {
            "_id": order_oid,
            "$or": [
                {"amount_paid": amount_paid},
                {"amount_paid": {"$exists": False}},
            ],
        },
        {
            "$set": {
                "amount_paid": new_amount_paid,
                "outstanding_amount": new_outstanding,
                "payment_status": payment_status,
                "updated_at": now,
            },
            "$push": {
                "payments": payment,
            },
        }
    )

    if result.modified_count == 0:
        return jsonify({
            "success": False,
            "message": (
                "Order payment changed simultaneously. "
                "Please refresh and try again."
            )
        }), 409

    # Synchronize the linked invoice.
    db.invoices.update_many(
        {"order_id": order_oid},
        {
            "$set": {
                "payment_status": payment_status,
                "amount_paid": new_amount_paid,
                "outstanding_amount": new_outstanding,
                "updated_at": now,
            }
        }
    )

    updated_order = db.orders.find_one({
        "_id": order_oid
    })

    return jsonify({
        "success": True,
        "message": "Payment recorded successfully.",
        "order": serialize_order(updated_order),
        "amount_paid": new_amount_paid,
        "outstanding_amount": new_outstanding,
        "payment_status": payment_status,
    }), 200
