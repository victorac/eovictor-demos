"""Result storage: a local folder in development, S3 in production.

Configured with STORAGE_URL, e.g. `file://./.results` or `s3://bucket/prefix`.
"""

import json
import os
from pathlib import Path
from typing import Protocol
from urllib.parse import urlparse

STORAGE_URL = os.environ.get("STORAGE_URL", f"file://{Path(__file__).resolve().parents[1] / '.results'}")


class Storage(Protocol):
    def put_json(self, key: str, obj) -> None: ...
    def get_json(self, key: str): ...  # returns None if missing


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root)

    def put_json(self, key: str, obj) -> None:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(obj))
        tmp.replace(path)

    def get_json(self, key: str):
        path = self.root / key
        return json.loads(path.read_text()) if path.exists() else None


class S3Storage:
    def __init__(self, bucket: str, prefix: str = ""):
        import boto3

        self.s3 = boto3.client("s3")
        self.bucket, self.prefix = bucket, prefix.strip("/")

    def _key(self, key: str) -> str:
        return f"{self.prefix}/{key}" if self.prefix else key

    def put_json(self, key: str, obj) -> None:
        self.s3.put_object(Bucket=self.bucket, Key=self._key(key), Body=json.dumps(obj).encode(), ContentType="application/json")

    def get_json(self, key: str):
        try:
            body = self.s3.get_object(Bucket=self.bucket, Key=self._key(key))["Body"].read()
        except self.s3.exceptions.NoSuchKey:
            return None
        return json.loads(body)


def get_storage(url: str = STORAGE_URL) -> Storage:
    u = urlparse(url)
    if u.scheme == "s3":
        return S3Storage(u.netloc, u.path)
    if u.scheme == "file":
        return LocalStorage(u.netloc + u.path)
    raise ValueError(f"Unsupported STORAGE_URL: {url}")
