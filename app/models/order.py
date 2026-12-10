from datetime import datetime, timezone
from bson import ObjectId
from app.extensions import get_db
import secrets
import re


class Order:
    COLLECTION = "orders"
    GST_RATE = 0.18

    @staticmethod
    def normalize_variant(value):
        """Normalize text for variant comparison."""
        return re.sub(r"[^a-z0-9]", "", str(value or "").lower())

    @staticmethod
    def product_matches_variant(product, requested_variant):
        """
        Return True only when the selected inventory product explicitly
        identifies the requested variant. A different variant is never
        treated as an acceptable substitute.
        """
        if not requested_variant:
            return True

        searchable_fields = [
            product.get("name"),
            product.get("sku"),
            product.get("variant"),
            product.get("variety"),
            product.get("display_type"),
            product.get("display"),
            product.get("spec"),
            product.get("specification"),
            product.get("product_type"),
            product.get("description"),
        ]

        requested = Order.normalize_variant(requested_variant)
        if not requested:
            return False

        return any(
            requested in Order.normalize_variant(field)
            for field in searchable_fields
            if field
        )

    @staticmethod
    def create(dealer_id: str, items: list, notes: str = ""):
        db = get_db()

        if not ObjectId.is_valid(dealer_id):
            raise ValueError("Invalid dealer account.")

        if not isinstance(items, list) or not items:
            raise ValueError("Your cart is empty.")

        dealer = db.dealers.find_one({"_id": ObjectId(dealer_id)})
        if not dealer:
            raise ValueError("Dealer account not found.")

        order_items = []
        subtotal = 0.0

        for item in items:
            if not isinstance(item, dict):
                raise ValueError("Invalid order item.")

            product_id = item.get("productId") or item.get("product_id")
            try:
                quantity = int(item.get("quantity"))
            except (TypeError, ValueError):
                raise ValueError("Invalid product quantity.")

            if quantity < 1:
                raise ValueError("Quantity must be at least 1.")

            # Keep the dealer's exact requested selection separate from the
            # inventory record used only as a catalogue/reference association.
            requested_brand = str(
                item.get("requested_brand") or item.get("requestedBrand") or ""
            ).strip()
            requested_model = str(
                item.get("requested_model") or item.get("requestedModel") or ""
            ).strip()
            requested_part_type = str(
                item.get("requested_part_type") or item.get("requestedPartType") or ""
            ).strip()
            requested_subcategory = str(
                item.get("requested_subcategory") or item.get("requestedSubcategory") or ""
            ).strip()
            requested_variant = str(
                item.get("requested_variant") or item.get("requestedVariant") or ""
            ).strip()

            if not requested_variant:
                # The subcategory is usually the most specific variant label
                # (for example, "Curve Incell"). Fall back to part type.
                requested_variant = requested_subcategory or requested_part_type

            requested_name = str(
                item.get("requested_name")
                or item.get("requestedName")
                or item.get("requested_product_name")
                or ""
            ).strip()
            requested_sku = str(
                item.get("requested_sku") or item.get("requestedSku") or ""
            ).strip()

            requires_availability_confirmation = item.get(
                "requires_availability_confirmation",
                item.get("requiresAvailabilityConfirmation", False),
            )
            if isinstance(requires_availability_confirmation, str):
                requires_availability_confirmation = (
                    requires_availability_confirmation.strip().lower()
                    in {"1", "true", "yes", "on"}
                )
            else:
                requires_availability_confirmation = bool(
                    requires_availability_confirmation
                )

            # Build a readable dealer-request name without borrowing a
            # potentially different inventory product's name.
            if not requested_name:
                name_parts = [
                    part for part in
                    (requested_brand, requested_model, requested_variant)
                    if part
                ]
                requested_name = " ".join(name_parts) or "Requested product"

            if not requested_sku and requested_variant:
                slug = re.sub(r"[^a-z0-9]+", "-", requested_name.lower()).strip("-")
                requested_sku = f"REQUEST-{slug}" if slug else "REQUEST-QUOTE"

            product = None
            if product_id and ObjectId.is_valid(str(product_id)):
                product = db.products.find_one({
                    "_id": ObjectId(str(product_id)),
                    "is_active": True,
                })

            # When the catalogue explicitly marks an item for availability
            # confirmation, it must remain a quote request even if a reference
            # product ID was supplied.
            variant_to_match = requested_subcategory or requested_variant
            variant_matches = (
                product is not None
                and Order.product_matches_variant(product, variant_to_match)
            )

            if requires_availability_confirmation or (
                variant_to_match and not variant_matches
            ):
                order_items.append({
                    "product_id": None,
                    "name": requested_name,
                    "sku": requested_sku or "REQUEST-QUOTE",
                    "requested_brand": requested_brand or None,
                    "requested_model": requested_model or None,
                    "requested_part_type": requested_part_type or None,
                    "requested_subcategory": requested_subcategory or None,
                    "requested_variant": requested_variant or None,
                    "requested_name": requested_name,
                    "requested_sku": requested_sku or None,
                    "price": 0.0,
                    "quantity": quantity,
                    "requested_quantity": quantity,
                    "stock_at_order": 0,
                    "available_quantity": 0,
                    "pending_quantity": quantity,
                    "availability_status": "Quote Required",
                    "line_total": 0.0,
                })
                continue

            if not product:
                raise ValueError("One or more products are unavailable.")

            moq = int(product.get("moq", 1) or 1)
            if quantity < moq:
                raise ValueError(
                    f'{product.get("name", "Product")}: Minimum order quantity is {moq}.'
                )

            try:
                stock_at_order = max(0, int(product.get("stock", 0) or 0))
            except (TypeError, ValueError):
                stock_at_order = 0

            available_quantity = min(quantity, stock_at_order)
            pending_quantity = max(0, quantity - available_quantity)
            availability_status = (
                "In Stock" if pending_quantity == 0 else "Out of Stock"
            )

            price = round(float(product.get("price", 0) or 0), 2)
            line_total = round(price * quantity, 2)
            subtotal += line_total

            order_items.append({
                "product_id": str(product["_id"]),
                "name": product.get("name", requested_name),
                "sku": product.get("sku", requested_sku),
                "requested_brand": requested_brand or None,
                "requested_model": requested_model or None,
                "requested_part_type": requested_part_type or None,
                "requested_subcategory": requested_subcategory or None,
                "requested_variant": requested_variant or None,
                "requested_name": requested_name or None,
                "requested_sku": requested_sku or None,
                "price": price,
                "quantity": quantity,
                "requested_quantity": quantity,
                "stock_at_order": stock_at_order,
                "available_quantity": available_quantity,
                "pending_quantity": pending_quantity,
                "availability_status": availability_status,
                "line_total": line_total,
            })

        subtotal = round(subtotal, 2)
        gst = round(subtotal * Order.GST_RATE, 2)
        total = round(subtotal + gst, 2)
        now = datetime.now(timezone.utc)

        order_number = f"ORD-{now.strftime('%Y')}-{secrets.token_hex(4).upper()}"

        order = {
            "order_number": order_number,
            "dealer_id": str(dealer["_id"]),
            "dealer_code": dealer.get("dealer_id", ""),
            "business_name": dealer.get("business_name", ""),
            "contact_name": dealer.get("contact_name", ""),
            "phone": dealer.get("phone", ""),
            "email": dealer.get("email"),
            "gst_number": dealer.get("gst_number"),
            "address": dealer.get("address"),
            "items": order_items,
            "subtotal": subtotal,
            "gst_rate": Order.GST_RATE,
            "gst": gst,
            "total": total,
            "notes": notes.strip() if isinstance(notes, str) else "",
            "status": "Awaiting Confirmation",
            "payment_status": "Pending",
            "amount_paid": 0.0,
            "outstanding_amount": total,
            "payments": [],
            "created_at": now,
            "updated_at": now,
        }

        result = db.orders.insert_one(order)
        order["_id"] = result.inserted_id
        return order
