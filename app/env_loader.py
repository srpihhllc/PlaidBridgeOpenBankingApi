# app/env_loader.py

from __future__ import annotations



import os

from pathlib import Path



from dotenv import load_dotenv



_ROOT = Path(__file__).resolve().parent.parent

_DEV_NAMES = {"development", "dev"}

_TEST_NAMES = {"testing", "test"}





def load_env(override: bool = False) -> Path | None:

    name = (

        os.environ.get("ENV_NAME") or os.environ.get("FLASK_ENV") or ""

    ).strip().lower()



    if name in _TEST_NAMES:

        path = _ROOT / ".env.testing"

        if not path.is_file():

            return None

        load_dotenv(path, override=override)

        return path



    filename = ".env.development" if name in _DEV_NAMES else ".env"

    path = _ROOT / filename

    if not path.is_file():

        if name in _DEV_NAMES:

            raise FileNotFoundError(f"{filename} not found at {path}")

        return None

    load_dotenv(path, override=override)

    return path

