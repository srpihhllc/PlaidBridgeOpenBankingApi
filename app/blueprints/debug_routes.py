import datetime
import logging

from app.constants import OPERATOR_MODE_KEY
from app.decorators import admin_required
from app.decorators.access import is_creator
from app.utils.redis_utils import get_redis_client

from flask import (
    Blueprint,
    abort,
    current_app,
    jsonify,
    render_template,
    request,
    session,
)

from flask_login import current_user, login_required

logger = logging.getLogger(__name__)

debug_bp = Blueprint("debug", __name__, url_prefix="/debug")


def _utc_timestamp() -> str:
    now = datetime.datetime.now(datetime.timezone.utc)
    return now.isoformat().replace("+00:00", "Z")


@debug_bp.before_request
def enforce_gods_mode_stealth():
    """Return 404 in production unless operator or creator mode is active."""
    role = getattr(current_user, "role", None)
    is_privileged = getattr(current_user, "is_authenticated", False) and (
        session.get(OPERATOR_MODE_KEY) is True
        or is_creator(current_user)
        or role in ("creator", "owner", "admin")
    )
    if current_app.debug or current_app.testing:
        return
    if not getattr(current_user, "is_authenticated", False):
        abort(404)
    if not is_privileged:
        abort(403)


@debug_bp.route("/test")
@login_required
@admin_required
def debug_test():
    """Admin-only diagnostic endpoint."""
    now = datetime.datetime.now(datetime.timezone.utc)
    return (
        jsonify(
            {
                "status": "success",
                "message": "Debug route is working.",
                "timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
                "utc_now": _utc_timestamp(),
            }
        ),
        200,
    )


@debug_bp.route("/config")
@login_required
@admin_required
def debug_config():
    """Return non-sensitive configuration status."""
    redis_client = get_redis_client() or getattr(
        current_app, "redis_client", None
    )
    redis_ok = False

    if redis_client is not None:
        try:
            redis_client.ping()
            redis_ok = True
        except Exception:
            current_app.logger.exception(
                "Redis check failed in debug config probe"
            )

    env_name = current_app.config.get(
        "ENV_NAME", current_app.config.get("ENV", "unknown")
    )
    return (
        jsonify(
            {
                "status": "success",
                "message": "Configuration probe",
                "environment": env_name,
                "debug": bool(current_app.config.get("DEBUG", False)),
                "api_version": "1.0",
                "flask_app_name": current_app.name,
                "redis_available": redis_ok,
                "timestamp": _utc_timestamp(),
            }
        ),
        200,
    )


@debug_bp.route("/security_sentinel", methods=["GET", "POST"])
@login_required
@admin_required
def security_sentinel():
    """Evaluate Redis sliding-window velocity and anomaly risk scores."""
    r = get_redis_client()
    forwarded_for = request.headers.get(
        "X-Forwarded-For", request.remote_addr or "unknown"
    )
    client_ip = forwarded_for.split(",")[0].strip()

    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        event_type = str(payload.get("event_type", "probe")).strip()[:64]
        target_ip = str(payload.get("ip", client_ip)).strip()[:64]
        if r is not None:
            key = f"sec:velocity:{target_ip}:{event_type}"
            count = int(r.incr(key))
            if count == 1:
                r.expire(key, 300)
            risk_score = min(100, count * 15)
            action = (
                "block"
                if risk_score >= 75
                else ("challenge" if risk_score >= 45 else "allow")
            )
            return (
                jsonify(
                    {
                        "status": "recorded",
                        "ip": target_ip,
                        "event_type": event_type,
                        "window_count_5m": count,
                        "risk_score": risk_score,
                        "action": action,
                        "timestamp": _utc_timestamp(),
                    }
                ),
                200,
            )

    active_alerts = []
    if r is not None:
        for k in r.scan_iter(match="sec:velocity:*", count=50):
            key_str = k.decode() if isinstance(k, bytes) else str(k)
            val = int(r.get(k) or 0)
            if val >= 3:
                active_alerts.append(
                    {
                        "key": key_str,
                        "count_5m": val,
                        "risk_score": min(100, val * 15),
                    }
                )

    return (
        jsonify(
            {
                "status": "ok",
                "alerts": active_alerts,
                "timestamp": _utc_timestamp(),
            }
        ),
        200,
    )


@debug_bp.route("/self_repair")
@login_required
@admin_required
def self_repair():
    """Non-destructive stub for operator tooling."""
    return (
        jsonify(
            {
                "status": "stub",
                "endpoint": "debug.self_repair",
                "message": "Self-repair stub endpoint (no-op).",
                "timestamp": _utc_timestamp(),
            }
        ),
        501,
    )


@debug_bp.route("/cortex_map")
@login_required
@admin_required
def cortex_map():
    """Render the cortex map, or return a safe stub if unavailable."""
    try:
        return render_template("admin/cortex_map.html")
    except Exception:
        current_app.logger.exception("Could not render debug cortex map")
        return (
            jsonify(
                {
                    "status": "stub",
                    "endpoint": "debug.cortex_map",
                    "message": "Cortex map is unavailable.",
                    "timestamp": _utc_timestamp(),
                }
            ),
            501,
        )
