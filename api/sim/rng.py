"""Deterministic randomness.

Every random draw is a pure function of (seed, *keys), so any slice of the
simulated world can be regenerated independently and identically.
"""

import hashlib

import numpy as np


def _key_to_int(seed: int, keys: tuple) -> int:
    raw = "|".join([str(seed), *map(str, keys)]).encode()
    return int.from_bytes(hashlib.blake2b(raw, digest_size=8).digest(), "little")


def rng(seed: int, *keys) -> np.random.Generator:
    """Return a Generator uniquely determined by seed and keys."""
    return np.random.default_rng(_key_to_int(seed, keys))
