from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC

import numpy as np
import pandas as pd
from sklearn.model_selection import TimeSeriesSplit

from mo_trading.config import CONFIG


def _validar_indice_temporal(df: pd.DataFrame) -> None:
    if df.empty:
        raise ValueError("El conjunto de datos no puede estar vacío.")
    if not isinstance(df.index, pd.DatetimeIndex):
        raise ValueError("El conjunto de datos debe tener un DatetimeIndex en UTC.")
    tz = df.index.tz
    if tz is None or not (tz == UTC or str(tz) in {"UTC", "Etc/UTC", "UTC+00:00"}):
        raise ValueError(f"El índice debe estar explícitamente en UTC (recibido: {tz}).")
    if df.index.isna().any():
        raise ValueError("El índice temporal contiene marcas nulas (NaT).")
    if df.index.has_duplicates:
        raise ValueError("El índice temporal contiene marcas duplicadas.")
    if not df.index.is_monotonic_increasing:
        raise ValueError("El índice temporal debe estar ordenado cronológicamente.")


def _validar_gap(gap_horas: int, horizonte_horas: int, nombre: str) -> None:
    if horizonte_horas < 1:
        raise ValueError(f"'horizonte_horas' debe ser >= 1 (recibido: {horizonte_horas}).")
    if gap_horas < horizonte_horas:
        raise ValueError(
            f"'{nombre}' ({gap_horas}h) debe ser >= 'horizonte_horas' ({horizonte_horas}h) "
            "para evitar solapamiento del horizonte futuro."
        )


def hold_out_split(
    data: pd.DataFrame,
    frac_holdout: float,
    gap_horas: int | None = None,
    *,
    horizonte_horas: int | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split cronológico con purga temporal `>= horizonte_horas`, preservando `DatetimeIndex`."""
    _validar_indice_temporal(data)
    if not (0.0 < frac_holdout < 1.0):
        raise ValueError(f"'frac_holdout' debe estar en (0, 1) (recibido: {frac_holdout}).")

    gap = CONFIG.training.gap_holdout if gap_horas is None else gap_horas
    horizonte = CONFIG.target.horizonte_horas if horizonte_horas is None else horizonte_horas
    _validar_gap(gap, horizonte, "gap_holdout")

    corte = int(len(data) * (1.0 - frac_holdout))
    if corte <= 0 or corte >= len(data):
        raise ValueError(
            f"Observaciones insuficientes ({len(data)}) para frac_holdout={frac_holdout}."
        )

    holdout = data.iloc[corte:].copy()
    # Purga por marca temporal real: toda fila en dev cumple t_dev + gap <= t_inicio_holdout.
    t_limite_dev = holdout.index[0] - pd.Timedelta(hours=gap)
    dev_bruto = data.iloc[:corte]
    dev = dev_bruto.loc[dev_bruto.index <= t_limite_dev].copy()

    if dev.empty or holdout.empty:
        raise ValueError(
            "Observaciones insuficientes tras aplicar la purga temporal en hold-out "
            f"(dev={len(dev)}, holdout={len(holdout)}, gap_horas={gap})."
        )
    return dev, holdout


def walk_forward_splits(
    X: pd.DataFrame,
    n_splits: int,
    gap_horas: int,
    *,
    horizonte_horas: int | None = None,
) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Genera `(train_idx, test_idx)` expansivos con purga por marca temporal real."""
    _validar_indice_temporal(X)
    if n_splits < 2:
        raise ValueError(f"'n_splits' debe ser >= 2 (recibido: {n_splits}).")

    horizonte = CONFIG.target.horizonte_horas if horizonte_horas is None else horizonte_horas
    _validar_gap(gap_horas, horizonte, "gap_walkforward")

    if len(X) <= n_splits:
        raise ValueError(
            f"Observaciones insuficientes ({len(X)}) para n_splits={n_splits} en walk-forward."
        )

    tscv = TimeSeriesSplit(n_splits=n_splits)
    folds: list[tuple[np.ndarray, np.ndarray]] = []
    for ventana, (tr_raw, te) in enumerate(tscv.split(X), start=1):
        t_limite_tr = X.index[te[0]] - pd.Timedelta(hours=gap_horas)
        tr = tr_raw[X.index[tr_raw] <= t_limite_tr]
        if len(tr) == 0 or len(te) == 0:
            raise ValueError(
                f"Ventana walk-forward {ventana} sin observaciones suficientes tras purga "
                f"de {gap_horas}h (train={len(tr)}, test={len(te)})."
            )
        folds.append((tr, te))

    yield from folds
