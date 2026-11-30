"""Client for the simulation API.

The ML service treats the simulator like a client's data platform: it only
sees what the public API returns.
"""

import os

import httpx
import pandas as pd

SIM_API_URL = os.environ.get("SIM_API_URL", "http://localhost:8000")


class SimClient:
    def __init__(self, base_url: str = SIM_API_URL, seed: int = 42, as_of: str | None = None, client: httpx.Client | None = None):
        self.params = {"seed": seed} | ({"as_of": as_of} if as_of else {})
        self.http = client or httpx.Client(base_url=base_url, timeout=120)

    def _get(self, path: str, **params):
        r = self.http.get(path, params=self.params | params)
        r.raise_for_status()
        return r.json()

    def meta(self) -> dict:
        m = self._get("/retail/meta")
        m["stores"] = pd.DataFrame(m["stores"])
        m["skus"] = pd.DataFrame(m["skus"])
        return m

    def transitions(self) -> pd.DataFrame:
        return pd.DataFrame(self._get("/retail/sku-transitions"), columns=["from_sku", "to_sku", "effective", "transfer_ratio"])

    def store_sku_sales(self, store_ids: list[str]) -> pd.DataFrame:
        """Monthly units for every (store, SKU), extracted store by store."""
        frames = [pd.DataFrame(self._get("/retail/sales", level="store_sku", store_id=s)) for s in store_ids]
        return pd.concat(frames, ignore_index=True)
