"""Object storage for Facilitator recordings and exports (GCS and S3/RustFS).

Provider selection is controlled by ``FAC_STORAGE_BACKEND`` (``auto`` | ``gcs`` | ``rustfs``):
  * ``auto`` (default): selects GCS when ``FAC_GCS_BUCKET`` is set, else RustFS/S3 when ``FAC_S3_BUCKET`` is set.
  * ``gcs``: requires ``FAC_GCS_BUCKET``; never falls back to RustFS.
  * ``rustfs``: requires ``FAC_S3_BUCKET``; never falls back to GCS.

Cloud SDKs (``boto3``, ``google.cloud.storage``) are imported lazily so importing this module or the
Facilitator add-on never initializes storage clients or requires credentials at startup.
"""
from datetime import timedelta
from typing import Any, Dict, Optional, Protocol

from . import config

_s3_clients: Dict[tuple, Any] = {}
_gcs_clients: Dict[tuple, Any] = {}


class StorageNotConfigured(RuntimeError):
    pass


class StorageBackend(Protocol):
    def bucket(self) -> str: ...
    def ping(self) -> bool: ...
    def ensure_bucket(self) -> None: ...
    def presigned_put(self, key: str, content_type: str, expires: int = 600,
                      content_length: Optional[int] = None) -> str: ...
    def presigned_get(self, key: str, expires: int = 600, filename: Optional[str] = None) -> str: ...
    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None: ...
    def upload_file(self, key: str, path: str, content_type: str = "application/octet-stream") -> None: ...
    def download_to(self, key: str, path: str) -> None: ...
    def head(self, key: str) -> Optional[Dict[str, Any]]: ...
    def delete(self, key: str) -> None: ...


class S3StorageAdapter:
    """S3-compatible storage (RustFS locally) via boto3, configured from FAC_S3_*."""

    def bucket(self) -> str:
        name = config.s3_bucket()
        if not name:
            raise StorageNotConfigured("FAC_S3_BUCKET is not set")
        return name

    def _client(self, public: bool = False):
        import boto3
        from botocore.config import Config

        endpoint = config.s3_public_endpoint() if public else config.s3_endpoint()
        key = (endpoint, config.s3_region(), config.s3_access_key(), config.s3_secret_key(), public)
        if key not in _s3_clients:
            _s3_clients[key] = boto3.client(
                "s3", endpoint_url=endpoint or None, region_name=config.s3_region(),
                aws_access_key_id=config.s3_access_key(), aws_secret_access_key=config.s3_secret_key(),
                config=Config(signature_version="s3v4", s3={"addressing_style": "path"},
                              connect_timeout=5, read_timeout=60, retries={"max_attempts": 3}))
        return _s3_clients[key]

    def ensure_bucket(self) -> None:
        from botocore.exceptions import ClientError
        s3 = self._client()
        b = self.bucket()
        try:
            s3.head_bucket(Bucket=b)
        except ClientError:
            try:
                s3.create_bucket(Bucket=b)
            except Exception:
                pass
        try:
            s3.put_bucket_cors(
                Bucket=b,
                CORSConfiguration={
                    "CORSRules": [
                        {
                            "AllowedHeaders": ["*"],
                            "AllowedMethods": ["GET", "PUT", "POST", "HEAD", "DELETE"],
                            "AllowedOrigins": ["*"],
                            "ExposeHeaders": ["ETag"],
                            "MaxAgeSeconds": 3000,
                        }
                    ]
                },
            )
        except Exception:
            pass

    def ping(self) -> bool:
        self._client().head_bucket(Bucket=self.bucket())
        return True

    def presigned_put(self, key: str, content_type: str, expires: int = 600,
                      content_length: Optional[int] = None) -> str:
        try:
            self.ensure_bucket()
        except Exception:
            pass
        params: Dict[str, Any] = {"Bucket": self.bucket(), "Key": key, "ContentType": content_type}
        if content_length is not None:
            params["ContentLength"] = int(content_length)
        return self._client(public=True).generate_presigned_url("put_object", Params=params, ExpiresIn=expires)

    def presigned_get(self, key: str, expires: int = 600, filename: Optional[str] = None) -> str:
        params: Dict[str, Any] = {"Bucket": self.bucket(), "Key": key}
        if filename:
            params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
        return self._client(public=True).generate_presigned_url("get_object", Params=params, ExpiresIn=expires)

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        self._client().put_object(Bucket=self.bucket(), Key=key, Body=data, ContentType=content_type)

    def upload_file(self, key: str, path: str, content_type: str = "application/octet-stream") -> None:
        self._client().upload_file(path, self.bucket(), key, ExtraArgs={"ContentType": content_type})

    def download_to(self, key: str, path: str) -> None:
        self._client().download_file(self.bucket(), key, path)

    def head(self, key: str) -> Optional[Dict[str, Any]]:
        from botocore.exceptions import ClientError
        try:
            return self._client().head_object(Bucket=self.bucket(), Key=key)
        except ClientError:
            return None

    def delete(self, key: str) -> None:
        self._client().delete_object(Bucket=self.bucket(), Key=key)


class GcsStorageAdapter:
    """Google Cloud Storage adapter via google-cloud-storage, configured from FAC_GCS_*.

    Uses Application Default Credentials (ADC) or an explicit credentials JSON file
    (``FAC_GCS_CREDENTIALS_FILE``, supporting both service-account keys and keyless ADC
    files via ``google.auth.load_credentials_from_file``). For keyless credentials
    (Cloud Run metadata ADC or local ADC), V4 signed URLs use IAM ``signBlob`` via
    ``service_account_email`` and an OAuth2 ``access_token``.
    """

    def bucket(self) -> str:
        name = config.gcs_bucket()
        if not name:
            raise StorageNotConfigured("FAC_GCS_BUCKET is not set")
        return name

    def _client(self):
        from google.cloud import storage as gcs

        project = config.gcs_project()
        cred_file = config.gcs_credentials_file()
        key = (project, cred_file)
        if key not in _gcs_clients:
            if cred_file:
                import google.auth
                creds, file_project = google.auth.load_credentials_from_file(cred_file)
                _gcs_clients[key] = gcs.Client(project=project or file_project, credentials=creds)
            else:
                _gcs_clients[key] = gcs.Client(project=project)
        return _gcs_clients[key]

    def _signing_kwargs(self, gcs_client) -> Dict[str, Any]:
        """Return extra kwargs for V4 ``generate_signed_url``.

        Credentials with a local private key (``signer``) sign locally. Keyless credentials
        (such as Cloud Run metadata ADC) require ``service_account_email`` and ``access_token``
        to sign via the IAM Credentials ``signBlob`` API.
        """
        creds = getattr(gcs_client, "_credentials", None)
        if creds is not None and hasattr(creds, "signer"):
            return {}

        from google.auth.transport import requests as auth_requests

        if creds is not None and (not getattr(creds, "valid", False) or not getattr(creds, "token", None)):
            creds.refresh(auth_requests.Request())

        sa_email = config.gcs_signing_service_account() or getattr(creds, "service_account_email", None)
        token = getattr(creds, "token", None) if creds is not None else None
        if not sa_email or sa_email == "default" or not token:
            raise StorageNotConfigured(
                "GCS V4 signed URLs require a service account key (FAC_GCS_CREDENTIALS_FILE) "
                "or a signing service account (FAC_GCS_SIGNING_SERVICE_ACCOUNT) with IAM signBlob access"
            )
        return {"service_account_email": sa_email, "access_token": token}

    def ensure_bucket(self) -> None:
        # GCS bucket provisioning and CORS are managed by infrastructure, never at runtime.
        return None

    def ping(self) -> bool:
        gcs_client = self._client()
        if not gcs_client.bucket(self.bucket()).exists():
            raise RuntimeError(f"GCS bucket {self.bucket()!r} does not exist or is unreachable")
        return True

    def presigned_put(self, key: str, content_type: str, expires: int = 600,
                      content_length: Optional[int] = None) -> str:
        gcs_client = self._client()
        blob = gcs_client.bucket(self.bucket()).blob(key)
        signing = self._signing_kwargs(gcs_client)
        return blob.generate_signed_url(
            version="v4",
            expiration=timedelta(seconds=int(expires)),
            method="PUT",
            content_type=content_type,
            **signing,
        )

    def presigned_get(self, key: str, expires: int = 600, filename: Optional[str] = None) -> str:
        gcs_client = self._client()
        blob = gcs_client.bucket(self.bucket()).blob(key)
        signing = self._signing_kwargs(gcs_client)
        kwargs: Dict[str, Any] = {
            "version": "v4",
            "expiration": timedelta(seconds=int(expires)),
            "method": "GET",
            **signing,
        }
        if filename:
            kwargs["response_disposition"] = f'attachment; filename="{filename}"'
        return blob.generate_signed_url(**kwargs)

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        blob = self._client().bucket(self.bucket()).blob(key)
        blob.upload_from_string(data, content_type=content_type)

    def upload_file(self, key: str, path: str, content_type: str = "application/octet-stream") -> None:
        blob = self._client().bucket(self.bucket()).blob(key)
        blob.upload_from_filename(path, content_type=content_type)

    def download_to(self, key: str, path: str) -> None:
        blob = self._client().bucket(self.bucket()).blob(key)
        blob.download_to_filename(path)

    def head(self, key: str) -> Optional[Dict[str, Any]]:
        blob = self._client().bucket(self.bucket()).get_blob(key)
        if blob is None:
            return None
        return {
            "ContentLength": int(blob.size or 0),
            "ContentType": blob.content_type,
            "ETag": blob.etag,
        }

    def delete(self, key: str) -> None:
        from google.api_core.exceptions import NotFound
        try:
            self._client().bucket(self.bucket()).blob(key).delete()
        except NotFound:
            pass


_S3_ADAPTER = S3StorageAdapter()
_GCS_ADAPTER = GcsStorageAdapter()


def select_backend_name() -> str:
    """Resolve active storage backend ('gcs' or 'rustfs') from FAC_STORAGE_BACKEND."""
    mode = config.storage_backend()
    if mode == "gcs":
        if not config.gcs_bucket():
            raise StorageNotConfigured("FAC_STORAGE_BACKEND=gcs requires FAC_GCS_BUCKET to be set")
        return "gcs"
    if mode == "rustfs":
        if not config.s3_bucket():
            raise StorageNotConfigured("FAC_STORAGE_BACKEND=rustfs requires FAC_S3_BUCKET to be set")
        return "rustfs"
    if mode == "auto":
        if config.gcs_bucket():
            return "gcs"
        if config.s3_bucket():
            return "rustfs"
        raise StorageNotConfigured(
            "Object storage is not configured (set FAC_GCS_BUCKET for GCS or FAC_S3_BUCKET for RustFS)"
        )
    raise StorageNotConfigured(
        f"Invalid FAC_STORAGE_BACKEND={mode!r}; expected 'auto', 'gcs', or 'rustfs'"
    )


VALID_BACKENDS = ("gcs", "rustfs")


def optional_backend_name() -> Optional[str]:
    """Return active backend name if configured, else None (lets unmocked storage calls raise StorageNotConfigured)."""
    try:
        return select_backend_name()
    except StorageNotConfigured:
        return None


def get_backend(backend: Optional[str] = None) -> StorageBackend:
    if backend is not None:
        if backend not in VALID_BACKENDS:
            raise StorageNotConfigured(f"Invalid storage_backend={backend!r}; expected 'gcs' or 'rustfs'")
        adapter = _GCS_ADAPTER if backend == "gcs" else _S3_ADAPTER
        adapter.bucket()
        return adapter
    return _GCS_ADAPTER if select_backend_name() == "gcs" else _S3_ADAPTER


def bucket(backend: Optional[str] = None) -> str:
    return get_backend(backend).bucket()


def ensure_bucket(backend: Optional[str] = None) -> None:
    get_backend(backend).ensure_bucket()


def ping(backend: Optional[str] = None) -> bool:
    return get_backend(backend).ping()


def presigned_put(key: str, content_type: str, expires: int = 600,
                  content_length: Optional[int] = None, backend: Optional[str] = None) -> str:
    return get_backend(backend).presigned_put(key, content_type, expires=expires, content_length=content_length)


def presigned_get(key: str, expires: int = 600, filename: Optional[str] = None,
                  backend: Optional[str] = None) -> str:
    return get_backend(backend).presigned_get(key, expires=expires, filename=filename)


def put_bytes(key: str, data: bytes, content_type: str = "application/octet-stream",
              backend: Optional[str] = None) -> None:
    get_backend(backend).put_bytes(key, data, content_type=content_type)


def upload_file(key: str, path: str, content_type: str = "application/octet-stream",
                backend: Optional[str] = None) -> None:
    get_backend(backend).upload_file(key, path, content_type=content_type)


def download_to(key: str, path: str, backend: Optional[str] = None) -> None:
    get_backend(backend).download_to(key, path)


def head(key: str, backend: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return get_backend(backend).head(key)


def delete(key: str, backend: Optional[str] = None) -> None:
    get_backend(backend).delete(key)
