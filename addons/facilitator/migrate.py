"""
Facilitator schema migrations:  python -m addons.facilitator.migrate

  * connects with FAC_DIRECT_URL (falls back to FAC_DATABASE_URL) - never the CRM's DATABASE_URL;
  * REFUSES to touch a database that looks like the CRM's (CRM tables such as leads / tenants /
    client_profiles exist, the database is called neondb, or it is the CRM's DATABASE_URL);
  * before the first migration (001) it drops the old Prisma-era Facilitator tables and enum types that
    the TypeScript app created in the facilitator database (throwaway data, clean start);
  * applies migrations/NNN_*.sql in order, each in its own transaction, recorded in fac_schema_migrations.
"""
import hashlib
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import urlsplit

from sqlalchemy import text
from sqlalchemy.pool import NullPool

from . import config
from .db import make_engine, normalize_url

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
LEDGER = "fac_schema_migrations"
_LOCK_KEY = 4_211_337_001  # pg_advisory_lock key for this migrator

# Tables that only the CRM has. Any of them present => this is (or might be) the CRM database.
CRM_MARKER_TABLES = ("leads", "tenants", "client_profiles", "tenant_features", "tenant_settings",
                     "sent_emails", "call_logs", "email_settings")
CRM_DATABASE_NAMES = ("neondb",)

# Created by the TypeScript app's Prisma migrations (apps/next/prisma/migrations) - dropped before 001.
LEGACY_TABLES = ("webhook_deliveries", "webhook_endpoints", "api_keys", "ai_summaries", "transcripts",
                 "meeting_recordings", "tasks", "action_items", "minutes_items", "meeting_notes",
                 "user_notification_prefs", "notification_logs", "meeting_participants", "meeting_companies",
                 "meetings", "contacts", "companies", "activity_logs", "refresh_tokens", "auth_tokens", "users",
                 "teams", "organization_settings", "organizations", "_prisma_migrations")
LEGACY_ENUMS = ("ActionItemStatus", "ActorType", "AuthTokenType", "ContentSource", "InviteStatus", "LocationType",
                "MeetingPlatform", "MeetingStatus", "MinutesItemType", "NotificationStatus", "NotificationType",
                "OrgStatus", "ParticipantKind", "ParticipantRole", "Priority", "RecordingSource", "RecordingStatus",
                "Role", "SummaryStatus", "TaskStatus", "TranscriptSource", "UserStatus", "WebhookDeliveryStatus")


class MigrationRefused(RuntimeError):
    pass


def migration_files() -> List[Path]:
    return sorted(p for p in MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql"))


def _same_database(a: Optional[str], b: Optional[str]) -> bool:
    if not a or not b:
        return False
    pa, pb = urlsplit(normalize_url(a)), urlsplit(normalize_url(b))
    return (pa.hostname, pa.port, pa.path.strip("/")) == (pb.hostname, pb.port, pb.path.strip("/"))


def check_not_crm(conn, url: Optional[str] = None) -> None:
    """Raise MigrationRefused unless the connected database is clearly not the CRM database."""
    crm_url = os.getenv("DATABASE_URL")
    if url and _same_database(url, crm_url):
        raise MigrationRefused("Refusing to migrate: the target is the CRM's DATABASE_URL")
    name = conn.execute(text("SELECT current_database()")).scalar()
    if name in CRM_DATABASE_NAMES:
        raise MigrationRefused(f"Refusing to migrate: database '{name}' is the CRM database")
    found = conn.execute(text(
        "SELECT table_schema || '.' || table_name FROM information_schema.tables "
        "WHERE table_name = ANY(:names) AND table_schema NOT IN ('pg_catalog','information_schema')"),
        {"names": list(CRM_MARKER_TABLES)}).scalars().all()
    if found:
        raise MigrationRefused("Refusing to migrate: CRM tables found in the target database ("
                               + ", ".join(sorted(found)) + ")")


def drop_legacy(conn) -> List[str]:
    """Drop the Prisma-era Facilitator tables/types that exist in the public schema. Returns what was dropped."""
    existing = set(conn.execute(text(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_name = ANY(:n)"),
        {"n": list(LEGACY_TABLES)}).scalars().all())
    dropped = []
    for table in LEGACY_TABLES:
        if table in existing:
            conn.exec_driver_sql(f'DROP TABLE IF EXISTS public."{table}" CASCADE')
            dropped.append(table)
    types = set(conn.execute(text(
        "SELECT t.typname FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace "
        "WHERE n.nspname = 'public' AND t.typtype = 'e' AND t.typname = ANY(:n)"),
        {"n": list(LEGACY_ENUMS)}).scalars().all())
    for enum in LEGACY_ENUMS:
        if enum in types:
            conn.exec_driver_sql(f'DROP TYPE IF EXISTS public."{enum}" CASCADE')
            dropped.append(f"type {enum}")
    return dropped


def run(url: Optional[str] = None, *, verbose: bool = True) -> Dict[str, List[str]]:
    url = url or config.direct_url()
    if not url:
        raise MigrationRefused("FAC_DIRECT_URL / FAC_DATABASE_URL is not set")
    say = print if verbose else (lambda *a, **k: None)
    engine = make_engine(url, poolclass=NullPool)
    result = {"applied": [], "skipped": [], "dropped": []}
    try:
        with engine.connect() as conn:
            check_not_crm(conn, url)
            conn.commit()
            conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": _LOCK_KEY})
            conn.commit()
            try:
                conn.exec_driver_sql(
                    f"CREATE TABLE IF NOT EXISTS {LEDGER} (version TEXT PRIMARY KEY, checksum TEXT NOT NULL, "
                    "applied_at TIMESTAMPTZ(3) NOT NULL DEFAULT now())")
                conn.commit()
                done = set(conn.execute(text(f"SELECT version FROM {LEDGER}")).scalars().all())
                conn.commit()
                for path in migration_files():
                    version = path.stem
                    if version in done:
                        result["skipped"].append(version)
                        continue
                    sql = path.read_text(encoding="utf-8")
                    with conn.begin():
                        check_not_crm(conn, url)  # re-check inside the transaction that writes
                        if version.startswith("001_"):
                            result["dropped"] = drop_legacy(conn)
                        conn.exec_driver_sql(sql)
                        conn.execute(text(f"INSERT INTO {LEDGER} (version, checksum) VALUES (:v, :c)"),
                                     {"v": version, "c": hashlib.sha256(sql.encode("utf-8")).hexdigest()})
                    result["applied"].append(version)
            finally:
                if conn.in_transaction():
                    conn.rollback()
                conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _LOCK_KEY})
                conn.commit()
    finally:
        engine.dispose()
    if result["dropped"]:
        say("[facilitator.migrate] dropped legacy objects: " + ", ".join(result["dropped"]))
    say("[facilitator.migrate] applied: " + (", ".join(result["applied"]) or "nothing (up to date)"))
    return result


def main(argv=None) -> int:
    import database  # noqa: F401  (loads the local .env the same way the CRM does)
    try:
        run()
    except MigrationRefused as e:
        print(f"[facilitator.migrate] {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
