# =============================================================================

# FILE: app/blueprints/cfpb_routes.py

# DESCRIPTION: Routes for handling CFPB-related API requests.

# =============================================================================



import json

from datetime import datetime, timezone



from flask import Blueprint, current_app, jsonify, request

from flask_jwt_extended import get_jwt_identity, jwt_required



from app.extensions import db

from app.models import ComplaintLog

from app.services.letter_renderer import render_letter

from app.services.pdf_generator import render_pdf_from_markdown

from app.utils.rate_limit_guard import rate_limit_if_enabled

from app.utils.redis_utils import get_redis_client



cfpb_bp = Blueprint("cfpb", __name__)



COMPLAINT_DESCRIPTION_MAX = 5000

COMPLAINT_FIELD_MAX = 200





@cfpb_bp.route("/generate_cfpb_complaint/<template_name>", methods=["POST"])

@jwt_required()

def generate_cfpb_pdf(template_name):

    try:

        context = request.get_json()

        markdown_text = render_letter(f"{template_name}.md", context)

        pdf = render_pdf_from_markdown(markdown_text)



        return (

            jsonify(

                {

                    "message": "Complaint generated",

                    "pdf_size_bytes": len(pdf),

                    "pdf_base64": pdf.decode("utf-8"),

                }

            ),

            200,

        )

    except FileNotFoundError:

        current_app.logger.error(f"Template not found: {template_name}.md")

        return jsonify({"error": "Template not found"}), 404

    except Exception as e:

        current_app.logger.error(f"An error occurred while generating PDF: {e}")

        return jsonify({"error": "Failed to generate PDF"}), 500





def _clean_field(value, default, max_length):

    if value is None:

        return default

    if not isinstance(value, str):

        return None

    cleaned = value.strip()

    if not cleaned:

        return default

    if len(cleaned) > max_length:

        return None

    return cleaned





@cfpb_bp.route("/api/cfpb/complaint", methods=["POST"])

@rate_limit_if_enabled("10/minute")

@jwt_required()

def submit_complaint():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):

        return jsonify({"error": "JSON object required"}), 400



    user_id = get_jwt_identity()

    if not user_id:

        return jsonify({"error": "Unauthorized"}), 401



    description = _clean_field(data.get("description"), None, COMPLAINT_DESCRIPTION_MAX)

    if not description:

        return jsonify({"error": f"description is required and must be at most {COMPLAINT_DESCRIPTION_MAX} characters"}), 400



    product = _clean_field(data.get("product"), "Unspecified", COMPLAINT_FIELD_MAX)

    issue = _clean_field(data.get("issue"), "General", COMPLAINT_FIELD_MAX)

    company = _clean_field(data.get("company"), "PlaidBridge", COMPLAINT_FIELD_MAX)

    if product is None or issue is None or company is None:

        return jsonify({"error": f"Optional fields must be strings of at most {COMPLAINT_FIELD_MAX} characters"}), 400



    try:

        cfpb_payload = {

            "description": description,

            "user_id": str(user_id),

            "product": product,

            "issue": issue,

            "company": company,

            "submitted_at": datetime.now(timezone.utc).isoformat(),

        }



        redis_client = get_redis_client()

        if redis_client:

            redis_client.lpush("cfpb:complaints", json.dumps(cfpb_payload))



        db.session.add(ComplaintLog(user_id=str(user_id), payload=json.dumps(cfpb_payload), status="submitted"))

        db.session.commit()

        return jsonify({"message": "Complaint submitted successfully"}), 200

    except Exception as e:

        db.session.rollback()

        current_app.logger.error(f"Error submitting CFPB complaint: {e}")

        return jsonify({"error": "Internal server error"}), 500

