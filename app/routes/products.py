
from flask import Blueprint, jsonify, request
import cloudinary
import cloudinary.uploader
from app.config import Config

from app.models import Product
from app.utils.auth import admin_required, admin_or_dealer_required

products_bp = Blueprint(
    "products",
    __name__,
    url_prefix="/api/products"
)


def _configure_cloudinary():
    cloud_name = getattr(Config, "CLOUDINARY_CLOUD_NAME", None)
    api_key = getattr(Config, "CLOUDINARY_API_KEY", None)
    api_secret = getattr(Config, "CLOUDINARY_API_SECRET", None)
    if not all((cloud_name, api_key, api_secret)):
        raise RuntimeError("Cloudinary is not configured. Set CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY and CLOUDINARY_API_SECRET.")
    cloudinary.config(
        cloud_name=cloud_name,
        api_key=api_key,
        api_secret=api_secret,
        secure=True,
    )


@products_bp.route("/upload-images", methods=["POST"])
@admin_required
def upload_product_images():
    try:
        _configure_cloudinary()
        model_image_url = None
        product_image_urls = []

        model_file = request.files.get("model_image")
        if model_file and model_file.filename:
            result = cloudinary.uploader.upload(
                model_file, folder="dyabros/products/models", resource_type="image"
            )
            model_image_url = result.get("secure_url")

        product_files = request.files.getlist("product_images")
        for image_file in product_files:
            if not image_file or not image_file.filename:
                continue
            result = cloudinary.uploader.upload(
                image_file, folder="dyabros/products", resource_type="image"
            )
            secure_url = result.get("secure_url")
            if secure_url:
                product_image_urls.append(secure_url)

        if not model_image_url and not product_image_urls:
            return jsonify({"success": False, "message": "Choose at least one image to upload."}), 400

        return jsonify({
            "success": True,
            "model_image": model_image_url,
            "images": product_image_urls,
        }), 200
    except RuntimeError as error:
        return jsonify({"success": False, "message": str(error)}), 503
    except Exception as error:
        return jsonify({"success": False, "message": f"Image upload failed: {error}"}), 500



def serialize_product(product, include_private=True):
    result = {
        "id": str(product["_id"]),
        "name": product.get("name", ""),
        "sku": product.get("sku", ""),
        "spec": product.get("spec", ""),
        "category": product.get("category", ""),
        "brand": product.get("brand"),
        "model": product.get("model"),
        "variety": product.get("variety"),
        "description": product.get("description", ""),
        "image": product.get("image"),
        "images": product.get("images", []),
        "tone": product.get("tone"),
        "is_active": product.get("is_active", True),
        "is_new_arrival": product.get("is_new_arrival", False),
    }

    if include_private:
        result.update({
            "price": product.get("price", 0),
            "moq": product.get("moq", 1),
            "stock": product.get("stock", 0),
        })

    return result


# PUBLIC CATALOGUE — no price, MOQ or stock
@products_bp.route("/public", methods=["GET"])
def get_public_products():
    products = Product.get_all(active_only=True)

    return jsonify({
        "success": True,
        "total": len(products),
        "products": [
            serialize_product(product, include_private=False)
            for product in products
        ]
    }), 200


# DEALER / ADMIN CATALOGUE — includes pricing
@products_bp.route("", methods=["GET"])
@admin_or_dealer_required
def get_products():
    products = Product.get_all(active_only=True)

    return jsonify({
        "success": True,
        "total": len(products),
        "products": [
            serialize_product(product)
            for product in products
        ]
    }), 200


# ADMIN — all products, including inactive
@products_bp.route("/all", methods=["GET"])
@admin_required
def get_all_products():
    products = Product.get_all(active_only=False)

    return jsonify({
        "success": True,
        "total": len(products),
        "products": [
            serialize_product(product)
            for product in products
        ]
    }), 200


# ADMIN — create product
@products_bp.route("", methods=["POST"])
@admin_required
def create_product():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "A valid JSON request body is required."
        }), 400

    required_fields = [
        "name", "sku", "price", "moq",
        "stock", "category"
    ]

    missing_fields = [
        field for field in required_fields
        if field not in data or data[field] is None
    ]

    if missing_fields:
        return jsonify({
            "success": False,
            "message": "Missing required fields.",
            "fields": missing_fields
        }), 400

    try:
        if not isinstance(data.get("is_new_arrival", False), bool):
            return jsonify({"success": False, "message": "is_new_arrival must be a boolean."}), 400

        if data.get("is_new_arrival", False) is True:
            selected_count = sum(
                1 for item in Product.get_all(active_only=True)
                if item.get("is_new_arrival", False) is True
            )
            if selected_count >= 8:
                return jsonify({
                    "success": False,
                    "message": "You can select a maximum of 8 products for New Arrivals. Remove one selection first."
                }), 400

        product_id = Product.create(
            name=data["name"],
            sku=data["sku"],
            spec=data.get("spec", ""),
            price=float(data["price"]),
            moq=int(data["moq"]),
            stock=int(data["stock"]),
            category=data["category"],
            image=data.get("image"),
            tone=data.get("tone"),
            brand=data.get("brand"),
            model=data.get("model"),
            variety=data.get("variety"),
            images=data.get("images"),
            description=data.get("description", ""),
            is_new_arrival=data.get("is_new_arrival", False),
        )

        product = Product.get_by_id(product_id)

        return jsonify({
            "success": True,
            "message": "Product created successfully.",
            "product": serialize_product(product)
        }), 201

    except (ValueError, TypeError) as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 400


# ADMIN — update product
@products_bp.route("/<product_id>", methods=["PUT"])
@admin_required
def update_product(product_id):
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "A valid JSON request body is required."
        }), 400

    try:
        product = Product.get_by_id(product_id)

        if not product:
            return jsonify({
                "success": False,
                "message": "Product not found."
            }), 404

        allowed_fields = {
            "name", "spec", "price", "moq",
            "stock", "category", "image", "tone",
            "brand", "model", "variety",
            "images", "description", "is_new_arrival",
        }

        if "is_new_arrival" in data and not isinstance(data["is_new_arrival"], bool):
            return jsonify({"success": False, "message": "is_new_arrival must be a boolean."}), 400

        if data.get("is_new_arrival") is True and product.get("is_new_arrival", False) is not True:
            selected_count = sum(
                1 for item in Product.get_all(active_only=True)
                if item.get("is_new_arrival", False) is True
            )
            if selected_count >= 8:
                return jsonify({
                    "success": False,
                    "message": "You can select a maximum of 8 products for New Arrivals. Remove one selection first."
                }), 400

        updates = {
            key: value
            for key, value in data.items()
            if key in allowed_fields
        }

        if not updates:
            return jsonify({
                "success": False,
                "message": "No valid product fields provided."
            }), 400

        Product.update(product_id, updates)
        updated_product = Product.get_by_id(product_id)

        return jsonify({
            "success": True,
            "message": "Product updated successfully.",
            "product": serialize_product(updated_product)
        }), 200

    except (ValueError, TypeError) as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 400




# ADMIN — restore an archived product
@products_bp.route("/<product_id>/activate", methods=["PATCH"])
@admin_required
def activate_product(product_id):
    try:
        product = Product.get_by_id(product_id)
        if not product:
            return jsonify({"success": False, "message": "Product not found."}), 404

        Product.activate(product_id)
        return jsonify({
            "success": True,
            "message": "Product restored to the active catalogue."
        }), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400

# ADMIN — deactivate product (soft delete)
@products_bp.route("/<product_id>", methods=["DELETE"])
@admin_required
def deactivate_product(product_id):
    try:
        product = Product.get_by_id(product_id)
        if not product:
            return jsonify({"success": False, "message": "Product not found."}), 404

        Product.deactivate(product_id)
        return jsonify({
            "success": True,
            "message": "Product moved out of the active catalogue."
        }), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
