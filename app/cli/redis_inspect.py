# app/cli/redis_inspect.py



import logging

import os

from datetime import datetime, timezone



import click



from app.env_loader import load_env

from app.utils.redis_utils import get_redis_client



load_env()



logger = logging.getLogger(__name__)

SAFE_ENVS = {"development", "testing", "local"}





def _destructive_allowed(override: bool) -> bool:

    env = (os.getenv("ENV_NAME") or os.getenv("FLASK_ENV") or "").strip().lower()

    return override or env in SAFE_ENVS





def _require_redis():

    redis_conn = get_redis_client()

    if redis_conn is None:

        click.echo("Redis client unavailable.", err=True)

        raise SystemExit(1)

    return redis_conn





@click.command("view-lockouts")

def view_lockouts():

    """List current login failure keys and their TTLs."""

    redis_conn = _require_redis()

    keys = list(redis_conn.scan_iter("login_failures:*"))

    if not keys:

        click.echo("No active lockouts.")

        return

    for key in keys:

        ttl = redis_conn.ttl(key)

        value = redis_conn.get(key)

        click.echo(f"{key} -> {value} failures, {ttl} seconds remaining")





@click.command("purge-lockouts")

@click.option("--yes", is_flag=True, help="Skip interactive confirmation prompt.")

@click.option("--i-know-what-im-doing", is_flag=True, help="Required override to run outside development/testing/local.")

def purge_lockouts(yes: bool, i_know_what_im_doing: bool):

    """Delete all login failure tracking keys."""

    if not _destructive_allowed(i_know_what_im_doing):

        click.echo("Refusing to purge lockouts: ENV_NAME/FLASK_ENV is not a safe non-production environment.", err=True)

        raise SystemExit(1)



    redis_conn = _require_redis()

    keys = list(redis_conn.scan_iter("login_failures:*"))

    if not keys:

        click.echo("Nothing to delete.")

        return



    if not yes and not click.confirm(f"Delete {len(keys)} login_failures:* key(s)?", default=False):

        click.echo("Aborted.")

        return



    ts = datetime.now(timezone.utc).isoformat()

    logger.warning("AUDIT purge-lockouts: deleting %d login_failures:* key(s) at %s (override=%s)", len(keys), ts, i_know_what_im_doing)

    for key in keys:

        redis_conn.delete(key)

    click.echo(f"Deleted {len(keys)} lockout keys.")





@click.command("report-ttl")

def report_ttl():

    """Print all Redis keys and their TTLs."""

    redis_conn = _require_redis()

    keys = list(redis_conn.scan_iter("*"))

    if not keys:

        click.echo("No Redis keys found.")

        return

    for key in keys:

        ttl = redis_conn.ttl(key)

        click.echo(f"{key} -> TTL: {ttl if ttl >= 0 else 'inf'}")





def init_app(app):

    app.cli.add_command(view_lockouts)

    app.cli.add_command(purge_lockouts)

    app.cli.add_command(report_ttl)

