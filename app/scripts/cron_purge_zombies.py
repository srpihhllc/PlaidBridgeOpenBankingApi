# /home/srpihhllc/PlaidBridgeOpenBankingApi/app/scripts/cron_purge_zombies.py



import argparse

import os

import sys

from datetime import datetime, timezone

from pathlib import Path



project_root = str(Path(__file__).resolve().parents[2])

if project_root not in sys.path:

    sys.path.insert(0, project_root)



SAFE_ENVS = {"development", "testing", "local"}

ZOMBIE_PREFIXES = ("mfa:", "rate:", "session:")





def _destructive_allowed(override: bool) -> bool:

    env = (os.getenv("ENV_NAME") or os.getenv("FLASK_ENV") or "").strip().lower()

    return override or env in SAFE_ENVS





def nightly_purge(dry_run: bool = False, allow_prod: bool = False) -> int:

    from app.env_loader import load_env

    load_env()



    purge_confirmed = os.getenv("ZOMBIE_PURGE_CONFIRM") == "1" and not dry_run

    override = allow_prod or os.getenv("ALLOW_PROD_ZOMBIE_PURGE") == "1"



    if purge_confirmed and not _destructive_allowed(override):

        print(f"[{datetime.now(timezone.utc).isoformat()}] Refusing to purge zombie keys: ENV_NAME/FLASK_ENV is not safe.", file=sys.stderr)

        return 1



    from app import create_app

    from app.utils.redis_utils import get_redis_client



    app = create_app()

    with app.app_context():

        redis_client = get_redis_client()

        if redis_client is None:

            print(f"[{datetime.now(timezone.utc).isoformat()}] Warning: Redis client unavailable; skipping zombie purge.")

            return 1



        matched_keys = []

        for raw_key in redis_client.scan_iter("*"):

            key_str = raw_key.decode("utf-8") if isinstance(raw_key, bytes) else str(raw_key)

            if key_str.startswith(ZOMBIE_PREFIXES) and redis_client.ttl(raw_key) == -1:

                matched_keys.append(raw_key)



        ts = datetime.now(timezone.utc).isoformat()

        if not purge_confirmed:

            print(f"[{ts}] Dry run: {len(matched_keys)} zombie key(s) matched (set ZOMBIE_PURGE_CONFIRM=1 to delete).")

            return 0



        print(f"[{ts}] AUDIT cron_purge_zombies: deleting {len(matched_keys)} zombie key(s) with prefixes {ZOMBIE_PREFIXES} (override={override}).")

        purged_count = 0

        for raw_key in matched_keys:

            redis_client.delete(raw_key)

            purged_count += 1



        print(f"[{datetime.now(timezone.utc).isoformat()}] Success: Purged {purged_count} zombie keys.")

        return 0





def main() -> int:

    parser = argparse.ArgumentParser(description="Purge zombie Redis keys with no TTL.")

    parser.add_argument("--dry-run", action="store_true", help="Count matching zombie keys without deleting them.")

    parser.add_argument("--i-know-what-im-doing", action="store_true", help="Required override outside development/testing/local.")

    args = parser.parse_args()

    return nightly_purge(dry_run=args.dry_run, allow_prod=args.i_know_what_im_doing)





if __name__ == "__main__":

    try:

        sys.exit(main())

    except Exception as e:

        print(f"[{datetime.now(timezone.utc).isoformat()}] Error during nightly purge: {e}", file=sys.stderr)

        sys.exit(1)

