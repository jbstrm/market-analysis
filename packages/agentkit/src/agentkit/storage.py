"""Report storage behind a tiny interface.

REPORT_STORE_URL picks the backend by scheme:
    ./reports  or  file:///data/reports   -> local filesystem (no extra deps)
    az://reports                          -> Azure Blob   (pip install 'market-analysis-kit[azure]')
    s3://bucket/reports                   -> Amazon S3    (pip install 'market-analysis-kit[aws]')
    gs://bucket/reports                   -> GCS          (pip install 'market-analysis-kit[gcp]')

Cloud credentials come from the platform's default chain (managed identity on Azure,
IAM role on AWS, workload identity on GCP). Extra fsspec options can be passed as JSON
in REPORT_STORE_OPTIONS, e.g. {"account_name": "stagentsreports"}.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Protocol
from urllib.parse import urlparse


class ReportStore(Protocol):
    def save(self, key: str, data: bytes) -> str:
        """Persist `data` under `key`; return a locator (path or URL) for logs."""
        ...


class LocalReportStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def save(self, key: str, data: bytes) -> str:
        target = (self.root / key).resolve()
        if self.root.resolve() not in target.parents:
            raise ValueError(f"Refusing to write outside the store root: {key}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return str(target)


class FsspecReportStore:
    """Any fsspec-supported object store (az://, s3://, gs://, ...)."""

    def __init__(self, url: str, options: dict | None = None):
        import fsspec  # imported lazily so local runs need no cloud deps

        self.url = url.rstrip("/")
        self.fs, self.base = fsspec.core.url_to_fs(self.url, **(options or {}))

    def save(self, key: str, data: bytes) -> str:
        path = f"{self.base}/{key.lstrip('/')}"
        with self.fs.open(path, "wb") as fh:
            fh.write(data)
        return f"{self.url}/{key.lstrip('/')}"


def report_store_from_env() -> ReportStore:
    url = os.environ.get("REPORT_STORE_URL", "./reports")
    scheme = urlparse(url).scheme
    if scheme in ("", "file"):
        return LocalReportStore(urlparse(url).path if scheme == "file" else url)
    options = json.loads(os.environ.get("REPORT_STORE_OPTIONS", "{}"))
    if scheme in ("az", "abfs", "abfss"):
        options.setdefault("account_name", os.environ.get("AZURE_STORAGE_ACCOUNT_NAME"))
        if not any(k in options for k in ("credential", "account_key", "sas_token", "connection_string")):
            # Keyless: managed identity in Azure (AZURE_CLIENT_ID selects it), `az login` locally.
            from azure.identity import DefaultAzureCredential

            options["credential"] = DefaultAzureCredential()
            options["anon"] = False
    return FsspecReportStore(url, options)
