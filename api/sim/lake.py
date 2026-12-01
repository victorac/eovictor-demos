"""The demos data lake: Parquet tables in a local folder or on S3.

Configured with LAKE_URL, e.g. `file:///tmp/lake` or `s3://bucket/demos/`.

    retail/_manifest.json                         seed, last generated day
    retail/dims/{regions,stores,skus,transitions}.parquet
    retail/sales_daily/date=YYYY-MM-DD/part-0.parquet
    retail/sales_monthly/month=YYYY-MM/part-0.parquet   complete months only
    retail/inventory/month=YYYY-MM/part-0.parquet       start-of-month stock
"""

import json
import os
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from pyarrow import fs

LAKE_URL = os.environ.get("LAKE_URL", f"file://{Path(__file__).resolve().parents[1] / '.lake'}")


class Lake:
    def __init__(self, url: str = LAKE_URL):
        if url.startswith("file://"):
            Path(url[7:]).mkdir(parents=True, exist_ok=True)
        self.fs, root = fs.FileSystem.from_uri(url)
        self.root = root.rstrip("/")
        self.url = url
        self.local = isinstance(self.fs, fs.LocalFileSystem)

    def _p(self, key: str) -> str:
        return f"{self.root}/{key}"

    def _mkdirs(self, path: str) -> None:
        # Object stores have no folders (and create_dir on S3 needs HeadBucket,
        # which a prefix-scoped role can't do).
        if self.local:
            self.fs.create_dir(path.rsplit("/", 1)[0], recursive=True)

    def write_parquet(self, key: str, df: pd.DataFrame) -> None:
        table = pa.Table.from_pandas(df, preserve_index=False)
        path = self._p(key)
        self._mkdirs(path)
        pq.write_table(table, path, filesystem=self.fs, compression="zstd")

    def read_parquet(self, key: str) -> pd.DataFrame:
        return pq.read_table(self._p(key), filesystem=self.fs).to_pandas()

    def write_json(self, key: str, obj) -> None:
        path = self._p(key)
        self._mkdirs(path)
        with self.fs.open_output_stream(path) as f:
            f.write(json.dumps(obj).encode())

    def read_json(self, key: str):
        try:
            with self.fs.open_input_stream(self._p(key)) as f:
                return json.loads(f.read())
        except FileNotFoundError:
            return None

    def list(self, prefix: str = "") -> dict[str, int]:
        """Relative path -> size for every file under prefix."""
        sel = fs.FileSelector(self._p(prefix).rstrip("/"), recursive=True, allow_not_found=True)
        n = len(self.root) + 1
        return {i.path[n:]: i.size for i in self.fs.get_file_info(sel) if i.type == fs.FileType.File}

    def download(self, key: str, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".tmp")
        fs.copy_files(self._p(key), str(tmp), source_filesystem=self.fs, destination_filesystem=fs.LocalFileSystem())
        tmp.replace(dest)
