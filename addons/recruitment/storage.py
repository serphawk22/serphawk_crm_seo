"""Private document storage for recruitment and the future HRMS module."""
import os
from pathlib import Path

from fastapi import HTTPException

from modules.runtime_env import is_deployment


class PrivateFiles:
    def __init__(self):
        self.local = os.getenv("RECRUITMENT_LOCAL_FILES") if not is_deployment() else None
        self.bucket = None
        if not self.local:
            bucket_name = os.getenv("RECRUITMENT_GCS_BUCKET")
            if not bucket_name:
                raise HTTPException(503, "Private recruitment storage is not configured")
            from google.cloud import storage
            self.bucket = storage.Client().bucket(bucket_name)

    def path(self, key):
        base = Path(self.local).resolve()
        path = (base / key).resolve()
        if not path.is_relative_to(base):
            raise ValueError("Invalid storage key")
        return path

    def put(self, key, contents, content_type):
        if self.local:
            path = self.path(key)
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with path.open("xb") as handle:
                handle.write(contents)
        else:
            self.bucket.blob(key).upload_from_string(contents, content_type=content_type, if_generation_match=0, timeout=15, retry=None)

    def get(self, key):
        if self.local:
            return self.path(key).read_bytes()
        return self.bucket.blob(key).download_as_bytes(timeout=15, retry=None)

    def delete(self, key):
        if self.local:
            self.path(key).unlink(missing_ok=True)
        else:
            from google.api_core.exceptions import NotFound
            try:
                self.bucket.blob(key).delete(timeout=15, retry=None)
            except NotFound:
                pass
