from flask import Blueprint, jsonify, request, send_file
from datetime import datetime, timezone
from io import BytesIO
import math
import re

from openpyxl import Workbook, load_workbook
from pymongo import UpdateOne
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
        raise RuntimeError(
            "Cloudinary is not configured. Set CLOUDINARY_CLOUD_NAME, "
            "CLOUDINARY_API_KEY and CLOUDINARY_API_SECRET."
        )

    cloudinary.config(
        cloud_name=cloud_name,
        api_key=api_key,
        api_secret=api_secret,
        secure=True,
    )


ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
MAX_IMAGE_SIZE = 10 * 1024 * 1024  # 10 MB per image


def _validate_image(file):
    if not file or not file.filename:
        raise ValueError("No image selected.")

    extension = file.filename.rsplit(".", 1)[-1].lower()

    if extension not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError("Only JPG, JPEG, PNG and WEBP images are allowed.")

    file.seek(0, 2)
    file_size = file.tell()
    file.seek(0)

    if file_size > MAX_IMAGE_SIZE:
        raise ValueError("Each image must be smaller than 10 MB.")

    if file_size == 0:
        raise ValueError("The selected image is empty.")


@products_bp.route("/upload-images", methods=["POST"])
@admin_required
def upload_product_images():
    try:
        _configure_cloudinary()

        model_image_url = None
        product_image_urls = []

        model_file = request.files.get("model_image")

        if model_file and model_file.filename:
            _validate_image(model_file)

            result = cloudinary.uploader.upload(
                model_file,
                folder="dyabros/products/models",
                resource_type="image",
                transformation=[
                    {"width": 1600, "height": 1600, "crop": "limit"},
                    {"quality": "auto"},
                    {"fetch_format": "auto"},
                ],
            )

            model_image_url = result.get("secure_url")

            if not model_image_url:
                raise RuntimeError("Cloudinary did not return a model image URL.")

        product_files = request.files.getlist("product_images")

        for image_file in product_files:
            if not image_file or not image_file.filename:
                continue

            _validate_image(image_file)

            result = cloudinary.uploader.upload(
                image_file,
                folder="dyabros/products",
                resource_type="image",
                transformation=[
                    {"width": 1600, "height": 1600, "crop": "limit"},
                    {"quality": "auto"},
                    {"fetch_format": "auto"},
                ],
            )

            secure_url = result.get("secure_url")

            if secure_url:
                product_image_urls.append(secure_url)

        if not model_image_url and not product_image_urls:
            return jsonify({
                "success": False,
                "message": "Choose at least one image to upload."
            }), 400

        return jsonify({
            "success": True,
            "message": "Images uploaded successfully.",
            "model_image": model_image_url,
            "images": product_image_urls,
        }), 200

    except ValueError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 400

    except RuntimeError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 503

    except Exception:
        products_bp.logger.exception("Product image upload failed")

        return jsonify({
            "success": False,
            "message": "Image upload failed. Check the backend logs."
        }), 500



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


# ---------------------------------------------------------------------------
# ADMIN — Excel bulk inventory import
# Existing SKU: update product fields and REPLACE stock with Excel stock.
# New SKU: create a product. Images and other non-template fields are preserved
# for existing products and left empty/default for newly created products.
# ---------------------------------------------------------------------------

BULK_IMPORT_FIELDS = (
    "name", "sku", "category", "price", "moq", "stock",
    "spec", "brand", "model", "variety", "description",
)


def _normalise_import_row(row, row_number):
    """Validate and normalise one row from an Excel sheet or JSON payload."""
    errors = []
    name = str(row.get("name") or "").strip()
    sku = str(row.get("sku") or "").strip().upper()
    category = str(row.get("category") or "").strip()

    if not name:
        errors.append("Product Name is required.")
    if not sku:
        errors.append("SKU is required.")
    elif len(sku) > 80:
        errors.append("SKU must be 80 characters or fewer.")
    if not category:
        errors.append("Category is required.")

    def number(field, label, integer=False, minimum=0):
        value = row.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            errors.append(f"{label} is required.")
            return None
        try:
            parsed = float(value)
            if not math.isfinite(parsed):
                raise ValueError
            if integer and not parsed.is_integer():
                raise ValueError
            if parsed < minimum:
                raise ValueError
            return int(parsed) if integer else round(parsed, 2)
        except (TypeError, ValueError):
            qualifier = "a whole number" if integer else "a valid number"
            errors.append(f"{label} must be {qualifier} greater than or equal to {minimum}.")
            return None

    price = number("price", "Wholesale Price", minimum=0)
    moq = number("moq", "MOQ", integer=True, minimum=1)
    stock = number("stock", "Available Stock", integer=True, minimum=0)

    clean = {
        "name": name,
        "sku": sku,
        "category": category,
        "price": price,
        "moq": moq,
        "stock": stock,
        "spec": str(row.get("spec") or "").strip(),
        "brand": str(row.get("brand") or "").strip(),
        "model": str(row.get("model") or "").strip(),
        "variety": str(row.get("variety") or "").strip(),
        "description": str(row.get("description") or "").strip(),
        "row_number": row_number,
    }
    return clean, errors


def _excel_header_key(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").strip().lower())


@products_bp.route("/bulk-import/template", methods=["GET"])
@admin_required
def download_bulk_inventory_template():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Inventory"
    headers = [
        "Product Name", "SKU", "Category", "Wholesale Price", "MOQ",
        "Available Stock", "Specification", "Brand", "Model", "Variant / Type",
        "Description",
    ]
    sheet.append(headers)
    sheet.append(["iPhone 13 Display", "APL-IP13-DD", "Apple", 1200, 1, 25,
                  "DD OLED", "Apple", "iPhone 13", "DD OLED", "Sample row — replace or delete"])
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:K{sheet.max_row}"
    widths = [26, 20, 18, 18, 10, 18, 22, 16, 18, 20, 36]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[__import__("openpyxl").utils.get_column_letter(index)].width = width
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return send_file(
        output,
        as_attachment=True,
        download_name="DYABROS-Inventory-Import-Template.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@products_bp.route("/bulk-import/preview", methods=["POST"])
@admin_required
def preview_bulk_inventory_import():
    uploaded = request.files.get("file")
    if not uploaded or not uploaded.filename:
        return jsonify({"success": False, "message": "Choose an Excel file first."}), 400
    if not uploaded.filename.lower().endswith(".xlsx"):
        return jsonify({"success": False, "message": "Only .xlsx Excel files are supported."}), 400

    try:
        workbook = load_workbook(uploaded, read_only=True, data_only=True)
        sheet = workbook.active
        iterator = sheet.iter_rows(values_only=True)
        headers = next(iterator, None)
        if not headers:
            return jsonify({"success": False, "message": "The Excel sheet is empty."}), 400

        aliases = {
            "productname": "name", "name": "name",
            "sku": "sku", "category": "category",
            "wholesaleprice": "price", "price": "price",
            "moq": "moq", "minimumorderquantity": "moq",
            "availablestock": "stock", "stock": "stock", "quantity": "stock",
            "specification": "spec", "spec": "spec",
            "brand": "brand", "model": "model",
            "varianttype": "variety", "variant": "variety", "variety": "variety",
            "description": "description",
        }
        column_map = {}
        for index, heading in enumerate(headers):
            key = aliases.get(_excel_header_key(heading))
            if key:
                column_map[key] = index

        required = {"name", "sku", "category", "price", "moq", "stock"}
        missing = sorted(required - set(column_map))
        if missing:
            return jsonify({
                "success": False,
                "message": "Missing required Excel columns: " + ", ".join(missing),
            }), 400

        parsed_rows, errors, seen_skus = [], [], set()
        for row_number, values in enumerate(iterator, start=2):
            if not values or not any(value is not None and str(value).strip() for value in values):
                continue
            if row_number > 5002:
                return jsonify({"success": False, "message": "A maximum of 5,000 product rows can be imported at once."}), 400
            raw = {field: (values[index] if index < len(values) else None)
                   for field, index in column_map.items()}
            clean, row_errors = _normalise_import_row(raw, row_number)
            if clean["sku"]:
                if clean["sku"] in seen_skus:
                    row_errors.append(f"Duplicate SKU '{clean['sku']}' appears more than once in this file.")
                seen_skus.add(clean["sku"])
            if row_errors:
                errors.append({"row_number": row_number, "sku": clean["sku"], "errors": row_errors})
            else:
                parsed_rows.append(clean)

        if not parsed_rows and not errors:
            return jsonify({"success": False, "message": "No product rows were found below the header."}), 400

        from app.extensions import get_db
        collection = get_db().products
        existing = {
            item["sku"] for item in collection.find(
                {"sku": {"$in": [item["sku"] for item in parsed_rows]}},
                {"sku": 1},
            )
        } if parsed_rows else set()
        for item in parsed_rows:
            item["action"] = "update" if item["sku"] in existing else "add"

        workbook.close()
        return jsonify({
            "success": True,
            "total_rows": len(parsed_rows) + len(errors),
            "valid_count": len(parsed_rows),
            "error_count": len(errors),
            "add_count": sum(1 for item in parsed_rows if item["action"] == "add"),
            "update_count": sum(1 for item in parsed_rows if item["action"] == "update"),
            "rows": parsed_rows,
            "errors": errors,
        }), 200
    except Exception as error:
        return jsonify({"success": False, "message": f"Unable to read Excel file: {error}"}), 400


@products_bp.route("/bulk-import/confirm", methods=["POST"])
@admin_required
def confirm_bulk_inventory_import():
    data = request.get_json(silent=True) or {}
    rows = data.get("rows")
    if not isinstance(rows, list) or not rows:
        return jsonify({"success": False, "message": "No validated product rows were supplied."}), 400
    if len(rows) > 5000:
        return jsonify({"success": False, "message": "A maximum of 5,000 products can be imported at once."}), 400

    normalised, errors, seen = [], [], set()
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            errors.append({"row_number": index, "errors": ["Invalid product row."]})
            continue
        clean, row_errors = _normalise_import_row(row, row.get("row_number", index))
        if clean["sku"] in seen:
            row_errors.append(f"Duplicate SKU '{clean['sku']}' appears more than once in this import.")
        seen.add(clean["sku"])
        if row_errors:
            errors.append({"row_number": clean["row_number"], "sku": clean["sku"], "errors": row_errors})
        else:
            normalised.append(clean)
    if errors:
        return jsonify({"success": False, "message": "Import validation failed. No products were changed.", "errors": errors}), 400

    from app.extensions import get_db
    collection = get_db().products
    now = datetime.now(timezone.utc)
    operations = []
    for item in normalised:
        row = {key: item[key] for key in BULK_IMPORT_FIELDS}
        row["updated_at"] = now
        operations.append(UpdateOne(
            {"sku": item["sku"]},
            {
                "$set": row,
                "$setOnInsert": {
                    "is_active": True,
                    "is_new_arrival": False,
                    "image": None,
                    "images": [],
                    "tone": None,
                    "created_at": now,
                },
            },
            upsert=True,
        ))

    try:
        result = collection.bulk_write(operations, ordered=False)
        added = len(result.upserted_ids)
        updated = result.matched_count
        return jsonify({
            "success": True,
            "message": "Inventory imported successfully.",
            "added": added,
            "updated": updated,
            "total_processed": added + updated,
        }), 200
    except Exception as error:
        return jsonify({"success": False, "message": f"Bulk import could not be completed: {error}"}), 500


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
