"""Brazilian retail calendar: monthly seasonality per category.

Index 0 = January. Values are multiplicative and roughly mean 1.0.
"""

import numpy as np

# Shared retail rhythm: weak Jan-Mar, Mother's Day bump in May, Black Friday in
# Nov, Christmas + 13th salary in Dec.
_BASE = np.array([0.85, 0.82, 0.92, 0.93, 1.05, 0.95, 0.97, 0.98, 0.95, 1.02, 1.15, 1.42])

# Category-specific overlays on top of the base rhythm.
_OVERLAYS: dict[str, np.ndarray] = {
    # Summer + Carnival (Feb) drive drinks; winter (Jun-Aug) is slower.
    "Beverages": np.array([1.25, 1.30, 1.10, 0.95, 0.88, 0.80, 0.82, 0.85, 0.95, 1.00, 1.08, 1.15]),
    "Snacks": np.array([1.05, 1.10, 1.00, 0.98, 0.97, 1.05, 1.02, 0.98, 0.97, 1.00, 0.98, 1.00]),
    # Mother's Day (May) is the second biggest gifting date in Brazil.
    "Personal Care": np.array([0.95, 0.95, 0.98, 1.00, 1.35, 0.98, 0.95, 1.00, 0.95, 0.95, 1.00, 1.05]),
    "Household": np.array([1.00, 0.98, 1.02, 1.00, 1.00, 1.00, 1.02, 1.00, 1.00, 1.00, 0.98, 0.95]),
    # Children's Day (12 Oct) and Christmas.
    "Toys": np.array([0.75, 0.70, 0.80, 0.85, 0.90, 0.85, 0.95, 0.90, 0.95, 1.65, 1.10, 1.45]),
    # Black Friday is disproportionately electronics.
    "Electronics Accessories": np.array([0.95, 0.90, 0.95, 0.95, 1.00, 0.95, 0.95, 1.00, 0.95, 1.00, 1.45, 1.10]),
    # Back to school: the school year starts in February.
    "Stationery": np.array([1.70, 1.80, 1.05, 0.85, 0.85, 0.80, 1.10, 0.95, 0.85, 0.85, 0.85, 0.75]),
}

CATEGORIES: list[str] = list(_OVERLAYS)


def seasonality(category: str) -> np.ndarray:
    """12-month multiplicative profile for a category."""
    s = _BASE * _OVERLAYS[category]
    return s / s.mean()
