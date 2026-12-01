"""Read the demos data lake (written by the simulator's daily generator job).

Configured with LAKE_URL, e.g. `s3://bucket/demos/` or `file:///path/to/lake`.
The ML side treats the lake like a client's data platform: it only reads the
published tables, never the simulator's latent parameters.
"""

import json
import os

import pandas as pd
import pyarrow as pa
import pyarrow.dataset as ds
from pyarrow import fs

LAKE_URL = os.environ.get("LAKE_URL", "file://../api/.lake")


class LakeReader:
    def __init__(self, url: str = LAKE_URL, as_of: str | None = None):
        if url.startswith("file://") and not url.startswith("file:///"):
            url = "file://" + os.path.abspath(url[7:])
        self.fs, root = fs.FileSystem.from_uri(url)
        self.root = root.rstrip("/") + "/retail"
        with self.fs.open_input_stream(f"{self.root}/_manifest.json") as f:
            self.manifest = json.loads(f.read())
        self.current = as_of or self.manifest["current_month"]
        if self.current > self.manifest["current_month"]:
            raise ValueError(f"as_of {as_of} is after the lake's current month {self.manifest['current_month']}")

    def _dim(self, name: str) -> pd.DataFrame:
        return ds.dataset(f"{self.root}/dims/{name}.parquet", filesystem=self.fs).to_table().to_pandas()

    def meta(self) -> dict:
        skus = self._dim("skus")
        return {
            "current_month": self.current,
            "stores": self._dim("stores"),
            "skus": skus[skus["launch"] <= self.current].reset_index(drop=True),
        }

    def transitions(self) -> pd.DataFrame:
        t = self._dim("transitions")
        return t[t["effective"] <= self.current].reset_index(drop=True)

    def inventory(self) -> pd.DataFrame:
        """Stock per store x SKU at the start of the current month."""
        path = f"{self.root}/inventory/month={self.current}"
        return ds.dataset(path, filesystem=self.fs, format="parquet").to_table().to_pandas()

    def store_sku_sales(self) -> pd.DataFrame:
        """Monthly units per (store, SKU) for every complete month before the current one."""
        part = ds.partitioning(flavor="hive", schema=pa.schema([("month", pa.string())]))
        d = ds.dataset(f"{self.root}/sales_monthly", filesystem=self.fs, format="parquet", partitioning=part)
        t = d.to_table(columns=["month", "store_id", "sku_id", "units", "revenue"], filter=ds.field("month") < self.current)
        return t.to_pandas().sort_values(["month", "store_id", "sku_id"], ignore_index=True)
