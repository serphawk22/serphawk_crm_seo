"""Read GCP-created client documents through the authenticated Railway fallback."""

import logging
import os
import re
from functools import lru_cache

from fastapi import HTTPException
from google.api_core.exceptions import GoogleAPIError, NotFound
from google.auth.exceptions import GoogleAuthError
from google.cloud import storage

_PRIVATE_REF = re.compile(r"/static/uploads/([0-9a-f]{32}_[\w.-]{1,120})")
_MAX_BYTES = 10 * 1024 * 1024
_log = logging.getLogger(__name__)


def managed_name(reference: str) -> str | None:
    match = _PRIVATE_REF.fullmatch(reference or "")
    return match[1] if match else None


@lru_cache(maxsize=1)
def _storage_client() -> storage.Client:
    return storage.Client()


def read_document(tenant_id: int, client_id: int, name: str, expected_size: int | None) -> bytes:
    bucket = os.getenv("CRM_PRIVATE_FILES_GCS_BUCKET", "").strip()
    if not bucket:
        raise HTTPException(503, "Private document storage is unavailable")
    if expected_size is None or not 0 <= expected_size <= _MAX_BYTES:
        raise HTTPException(404, "File not found")
    key = f"tenants/{tenant_id}/clients/{client_id}/{name}"
    try:
        blob = _storage_client().bucket(bucket).blob(key)
        blob.reload(timeout=8, retry=None)
        if blob.size != expected_size or blob.content_encoding not in (None, "identity"):
            raise HTTPException(404, "File not found")
        contents = blob.download_as_bytes(if_generation_match=blob.generation, raw_download=True,
                                          timeout=12, retry=None)
    except NotFound:
        raise HTTPException(404, "File not found") from None
    except (GoogleAPIError, GoogleAuthError, OSError) as error:
        _log.warning("Private document read failed (%s)", type(error).__name__)
        raise HTTPException(503, "Private document storage is unavailable") from None
    if len(contents) != expected_size:
        raise HTTPException(503, "Private document storage did not return the expected file")
    return contents
