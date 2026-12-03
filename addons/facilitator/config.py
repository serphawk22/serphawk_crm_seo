"""
Facilitator settings, read from FAC_* environment variables.

The CRM loads its local .env when ``database`` is imported (modules/runtime_env.py), so by the time any
of these getters run the FAC_* values are in os.environ. Values are read on every call (not cached at
import) so tests can point the add-on at their own database / mailer / AI fake by setting env vars.
Nothing here ever prints a value.
"""
import os
from typing import Optional

_TRUE = {"1", "true", "yes", "on"}


def _str(name: str, default: Optional[str] = None) -> Optional[str]:
    value = os.getenv(name)
    if value is None:
        return default
    value = value.strip().strip('"').strip("'")
    return value if value != "" else default


def _bool(name: str, default: bool = False) -> bool:
    value = _str(name)
    return default if value is None else value.lower() in _TRUE


def _int(name: str, default: int) -> int:
    try:
        return int(_str(name, str(default)))
    except (TypeError, ValueError):
        return default


# ── database ──
def database_url() -> Optional[str]:
    """Runtime connection to the separate `facilitator` database (never the CRM's neondb)."""
    return _str("FAC_DATABASE_URL")


def direct_url() -> Optional[str]:
    """Owner/direct connection used by migrations; falls back to FAC_DATABASE_URL."""
    return _str("FAC_DIRECT_URL") or database_url()


# ── feature / worker ──
def default_on() -> bool:
    return _bool("FACILITATOR_DEFAULT_ON", False)


def worker_in_process() -> bool:
    return _bool("FAC_WORKER_IN_PROCESS", False)


def worker_poll_seconds() -> float:
    return max(0.2, _int("FAC_WORKER_POLL_MS", 1000) / 1000.0)


def schedulers_enabled() -> bool:
    return _bool("FAC_SCHEDULERS_ENABLED", True)


# ── email ──
def email_mode() -> str:
    """dev (SMTP to Mailpit, default) | fake (in-memory, tests) | live (the CRM's own mailer)."""
    mode = (_str("FAC_EMAIL_MODE", "dev") or "dev").lower()
    return mode if mode in {"dev", "fake", "live"} else "dev"


def smtp_host() -> str:
    return _str("FAC_SMTP_HOST", "localhost")


def smtp_port() -> int:
    return _int("FAC_SMTP_PORT", 1025)


def mail_from() -> str:
    return _str("FAC_MAIL_FROM", "Facilitator <no-reply@facilitator.local>")


def allow_server_fallback_for_external() -> bool:
    """Whether external participants (clients/guests) may receive mail from the server mailbox
    when no tenant/user SMTP is configured. Default: False (strict isolation)."""
    return _bool("FAC_ALLOW_SERVER_FALLBACK_FOR_EXTERNAL", False)


# ── storage (auto | gcs | rustfs) ──
def storage_backend() -> str:
    """Selected storage backend: 'auto' (default), 'gcs', or 'rustfs'."""
    return (_str("FAC_STORAGE_BACKEND", "auto") or "auto").lower()


def gcs_bucket() -> Optional[str]:
    return _str("FAC_GCS_BUCKET")


def gcs_project() -> Optional[str]:
    return _str("FAC_GCS_PROJECT")


def gcs_credentials_file() -> Optional[str]:
    return _str("FAC_GCS_CREDENTIALS_FILE")


def gcs_signing_service_account() -> Optional[str]:
    return _str("FAC_GCS_SIGNING_SERVICE_ACCOUNT")


def s3_endpoint() -> Optional[str]:
    ep = _str("FAC_S3_ENDPOINT")
    if ep and "host.docker.internal" in ep and not os.path.exists("/.dockerenv"):
        return ep.replace("host.docker.internal", "127.0.0.1")
    return ep


def s3_public_endpoint() -> Optional[str]:
    return _str("FAC_S3_PUBLIC_ENDPOINT") or s3_endpoint()


def s3_region() -> str:
    return _str("FAC_S3_REGION", "us-east-1")


def s3_bucket() -> Optional[str]:
    return _str("FAC_S3_BUCKET")


def s3_access_key() -> Optional[str]:
    return _str("FAC_S3_ACCESS_KEY")


def s3_secret_key() -> Optional[str]:
    return _str("FAC_S3_SECRET_KEY")


# ── AI ──
def ai_fake() -> bool:
    return _bool("FAC_AI_FAKE", False)


def openai_api_key() -> Optional[str]:
    return _str("FAC_OPENAI_API_KEY") or _str("OPENAI_API_KEY")


def openai_summary_model() -> Optional[str]:
    return _str("FAC_OPENAI_SUMMARY_MODEL")


def openai_transcribe_model() -> str:
    return _str("FAC_OPENAI_TRANSCRIBE_MODEL", "gpt-transcribe")


def ai_rate_limit_per_min() -> int:
    return max(1, _int("FAC_AI_RATE_LIMIT_PER_MIN", 10))


# ── misc ──
def app_public_url() -> str:
    return (_str("FAC_APP_PUBLIC_URL", "http://localhost:3001") or "").rstrip("/")


def crm_source() -> str:
    """Prefix for organization slugs shown to the frontend (e.g. serphawk-3)."""
    return _str("FAC_CRM_SOURCE", "serphawk")


def default_company_name() -> str:
    return _str("FAC_DEFAULT_COMPANY_NAME", "SERP Hawk")


# ── Recall.ai (optional meeting bot) ──
def recall_enabled() -> bool:
    return _bool("FAC_RECALL_ENABLED", False)


def recall_api_key() -> Optional[str]:
    return _str("FAC_RECALL_API_KEY")


def recall_region() -> Optional[str]:
    return _str("FAC_RECALL_REGION")


def recall_webhook_secret() -> Optional[str]:
    return _str("FAC_RECALL_WEBHOOK_SECRET")
