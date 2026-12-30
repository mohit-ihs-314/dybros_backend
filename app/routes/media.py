from datetime import datetime, timezone

import cloudinary
import cloudinary.uploader
from flask import Blueprint, jsonify, request

from app.config import Config
from app.extensions import get_db
from app.utils.auth import admin_required

media_bp = Blueprint("media", __name__, url_prefix="/api/media")

# Only these named website image slots can be changed from the admin panel.
MEDIA_SLOTS = {
    "hero": {"label": "Homepage hero image", "description": "Main homepage hero visual.", "default_url": "https://images.unsplash.com/photo-1560846389-8c7e1d88eca8?auto=format&fit=crop&w=1600&q=88"},
    "components": {"label": "Components image", "description": "Homepage components / displays visual.", "default_url": "/hero.jpeg"},
    "circuit": {"label": "Technology image", "description": "Technology and product section visual.", "default_url": "https://images.unsplash.com/photo-1651340527836-263c5072968e?auto=format&fit=crop&w=1200&q=85"},
    "warehouse": {"label": "Warehouse image", "description": "Warehouse and fulfilment section visual.", "default_url": "https://images.unsplash.com/photo-1586528116311-ad8dd3c8310d?auto=format&fit=crop&w=1600&q=85"},
    "repair": {"label": "Battery image", "description": "Battery category visual.", "default_url": "/battery.jpeg"},
    "folder": {"label": "Folder image", "description": "Mobile folders category visual.", "default_url": "/folder.jpeg"},
}


def _configure_cloudinary():
    cloud_name = getattr(Config, "CLOUDINARY_CLOUD_NAME", None)
    api_key = getattr(Config, "CLOUDINARY_API_KEY", None)
    api_secret = getattr(Config, "CLOUDINARY_API_SECRET", None)
    if not all((cloud_name, api_key, api_secret)):
        raise RuntimeError("Cloudinary is not configured. Set CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY and CLOUDINARY_API_SECRET.")
    cloudinary.config(cloud_name=cloud_name, api_key=api_key, api_secret=api_secret, secure=True)


def _serialize(slot_key, record=None):
    slot = MEDIA_SLOTS[slot_key]
    return {
        "key": slot_key,
        "label": slot["label"],
        "description": slot["description"],
        "url": (record or {}).get("url") or slot.get("default_url"),
        "updated_at": (record or {}).get("updated_at").isoformat() if (record or {}).get("updated_at") else None,
    }


@media_bp.get("")
def get_public_media():
    db = get_db()
    records = {item["key"]: item for item in db.site_media.find({"key": {"$in": list(MEDIA_SLOTS)}})}
    return jsonify({"success": True, "media": [_serialize(key, records.get(key)) for key in MEDIA_SLOTS]}), 200


@media_bp.put("/<slot_key>")
@admin_required
def replace_site_media(slot_key):
    if slot_key not in MEDIA_SLOTS:
        return jsonify({"success": False, "message": "This image slot is not editable."}), 404

    image_file = request.files.get("image")
    if not image_file or not image_file.filename:
        return jsonify({"success": False, "message": "Choose an image to upload."}), 400
    if not (image_file.content_type or "").startswith("image/"):
        return jsonify({"success": False, "message": "Only image files are allowed."}), 400
    if request.content_length and request.content_length > 8 * 1024 * 1024:
        return jsonify({"success": False, "message": "Image must be 8 MB or smaller."}), 413

    try:
        _configure_cloudinary()
        upload = cloudinary.uploader.upload(
            image_file,
            folder="dyabros/site-media",
            public_id=f"{slot_key}_{int(datetime.now(timezone.utc).timestamp())}",
            overwrite=False,
            resource_type="image",
        )
        url = upload.get("secure_url")
        if not url:
            raise RuntimeError("Cloudinary did not return an image URL.")

        now = datetime.now(timezone.utc)
        get_db().site_media.update_one(
            {"key": slot_key},
            {"$set": {"key": slot_key, "url": url, "public_id": upload.get("public_id"), "updated_at": now}},
            upsert=True,
        )
        return jsonify({"success": True, "media": _serialize(slot_key, {"url": url, "updated_at": now}), "message": "Website image updated."}), 200
    except RuntimeError as error:
        return jsonify({"success": False, "message": str(error)}), 503
    except Exception:
        return jsonify({"success": False, "message": "Image upload failed. Check the backend logs."}), 500
