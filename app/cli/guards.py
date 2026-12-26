# app/cli/guards.py
import os
import click
from flask import current_app


def require_non_production() -> None:
    env = (
        current_app.config.get("ENV_NAME")
        or os.environ.get("ENV_NAME")
        or os.environ.get("FLASK_ENV")
        or ""
    ).lower()
    if env not in {"testing", "test", "development", "dev"}:
        raise click.ClickException(
            f"Refusing to run destructive command in environment: {env!r}"
        )