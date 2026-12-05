from __future__ import annotations

import numpy as np
import pandas as pd


def baseline_naive(dev: pd.DataFrame, columna_referencia: str = "vol_1d") -> pd.Series:
    """Baseline de persistencia: la volatilidad futura será igual a la actual."""
    return dev[columna_referencia]


def baseline_media(y: pd.Series) -> np.ndarray:
    """Baseline constante: la volatilidad futura será el promedio histórico."""
    return np.full(len(y), float(y.mean()), dtype=np.float64)
