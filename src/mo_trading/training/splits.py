from __future__ import annotations

import pandas as pd
from sklearn.model_selection import TimeSeriesSplit


def hold_out_split(
    data: pd.DataFrame, frac_holdout: float
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split temporal: el último `frac_holdout` de filas queda apartado, sin shuffle."""

    corte = int(len(data) * (1 - frac_holdout))
    
    dev = data.iloc[:corte].reset_index(drop=True)
    holdout = data.iloc[corte:].reset_index(drop=True)
    return dev, holdout


def walk_forward_splits(X: pd.DataFrame, n_splits: int, gap: int):
    """Generador de (train_idx, test_idx) temporales, vía TimeSeriesSplit."""
    tscv = TimeSeriesSplit(n_splits=n_splits, gap=gap)
    yield from tscv.split(X)

