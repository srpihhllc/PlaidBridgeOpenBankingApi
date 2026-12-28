# cockpit/tiles/mysql_auth_monitor.py

from flask import Blueprint
from flask_jwt_extended import jwt_required
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.extensions import db
from app.telemetry.ttl_emit import ttl_emit

mysql_monitor = Blueprint("mysql_monitor", __name__)


@mysql_monitor.route("/cockpit/mysql-auth-health", methods=["GET"])
@jwt_required()
def mysql_auth_health():
    try:
        result = db.session.execute(text("SELECT 1"))
        ttl_emit("ttl:mysql:access:srpihhllc", status="success")
        return {
            "status": "✅ connected",
            "latency_ms": "n/a",
        }
    except OperationalError as e:
        ttl_emit("ttl:mysql:access:srpihhllc", status="error")
        return {"status": "❌ error", "details": str(e)}, 503
