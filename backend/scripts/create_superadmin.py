#!/usr/bin/env python3
"""Create or reset the single platform superadmin (interactive)."""

from __future__ import annotations

import asyncio
import getpass
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Env vars must exist before backend.libs.common.config is imported.
from dotenv import load_dotenv

APP_ENV = os.getenv("APP_ENVIRONMENT", "development")
env_file = REPO_ROOT / f".env.{APP_ENV}"
if not env_file.exists():
    env_file = REPO_ROOT / "backend" / f"env.{APP_ENV}"
if not env_file.exists():
    raise SystemExit(f"No .env.{APP_ENV} at {REPO_ROOT} and no backend/env.{APP_ENV}.")
load_dotenv(env_file, override=False)
os.environ.setdefault("APP_ENVIRONMENT", APP_ENV)

import psycopg
from psycopg.rows import dict_row

SQL = """
INSERT INTO users (tenant_id, email, password_hash, name, role, status)
VALUES (NULL, %s, %s, %s, CAST(%s AS userrole), %s)
ON CONFLICT (email) DO UPDATE
   SET password_hash = EXCLUDED.password_hash,
       name = COALESCE(EXCLUDED.name, users.name),
       role = EXCLUDED.role,
       tenant_id = NULL,
       status = EXCLUDED.status,
       updated_at = now()
RETURNING id, email, role, status
"""


def prompt_email() -> str:
    from backend.libs.common.utils import DataValidator

    raw = input("Superadmin email: ").strip()
    check = DataValidator.validate_email_address(raw)
    if not check.is_valid:
        raise SystemExit(f"Invalid email: {', '.join(check.errors)}")
    return raw.lower()


def prompt_password() -> str:
    from backend.libs.common.utils import DataValidator

    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Confirm password: "):
        raise SystemExit("Passwords do not match.")
    strength = DataValidator.validate_password_strength(password)
    if not strength.is_valid:
        raise SystemExit(f"Weak password: {', '.join(strength.errors)}")
    return password


async def create(email: str, password: str, name: str | None) -> None:
    from backend.libs.common.config import get_config
    from backend.libs.common.utils import SecurityUtils
    from backend.libs.contracts.models.user import UserRole, UserStatus

    url = get_config().database.get_connection_url()
    async with await psycopg.AsyncConnection.connect(url, row_factory=dict_row) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                SQL,
                (
                    email,
                    SecurityUtils.hash_password(password),
                    name,
                    UserRole.SUPERADMIN.value,
                    UserStatus.ACTIVE.value,
                ),
            )
            row = await cur.fetchone()
    print(
        f"[OK] Superadmin ready: {row['email']} "
        f"(id={row['id']}, role={row['role']}, status={row['status']})"
    )


def main() -> int:
    email = prompt_email()
    password = prompt_password()
    name = input("Display name (optional): ").strip() or None

    # psycopg async refuses the default Proactor loop on Windows.
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    try:
        asyncio.run(create(email, password, name))
    except psycopg.errors.UniqueViolation:
        print(
            "[FAIL] A superadmin already exists under a different email. Only one is "
            "allowed (uq_users_single_superadmin) — reset that account instead.",
            file=sys.stderr,
        )
        return 1
    except psycopg.errors.UndefinedTable:
        print(
            "[FAIL] The users table is missing. Run .\\backend\\scripts\\run_migration.ps1 first.",
            file=sys.stderr,
        )
        return 1
    except psycopg.Error as exc:
        print(f"[FAIL] Database error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())