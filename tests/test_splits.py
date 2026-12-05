from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from mo_trading.training.splits import hold_out_split, walk_forward_splits


def _serie_horaria(n: int, inicio: str = "2024-01-01T00:00:00Z") -> pd.DataFrame:
    idx = pd.date_range(inicio, periods=n, freq="1h", tz="UTC")
    return pd.DataFrame(
        {"std_futura": np.linspace(0.002, 0.008, n), "vol_1d": np.linspace(0.002, 0.008, n)},
        index=idx,
    )


def test_hold_out_split_purga_temporal_y_preserva_indice_utc() -> None:
    """RF-1: preserva DatetimeIndex UTC, no muta y purga toda fila cuyo horizonte se solape."""
    df = _serie_horaria(200)
    copia = df.copy()

    dev, holdout = hold_out_split(df, frac_holdout=0.2, gap_horas=24, horizonte_horas=24)

    pd.testing.assert_frame_equal(df, copia)
    assert isinstance(dev.index, pd.DatetimeIndex)
    assert isinstance(holdout.index, pd.DatetimeIndex)
    assert str(dev.index.tz) == "UTC"
    assert str(holdout.index.tz) == "UTC"
    assert len(holdout) == 40
    # Corte=160 -> holdout inicia en hora 160 -> dev termina en hora 136 (137 filas, 23 purgadas).
    assert len(dev) == 137
    assert dev.index[-1] + pd.Timedelta(hours=24) <= holdout.index[0]
    assert dev.index.is_monotonic_increasing
    assert holdout.index.is_monotonic_increasing


def test_hold_out_split_con_hueco_en_frontera_evita_solapamiento_y_sobrepurga() -> None:
    """Caso límite: si ya existe un hueco de 10h en la frontera, purga por tiempo real."""
    idx_izq = pd.date_range("2024-01-01T00:00:00Z", periods=80, freq="1h", tz="UTC")
    # Hueco de 10 horas antes del bloque derecho (última marca izq = 07:00 del día 4).
    idx_der = pd.date_range(idx_izq[-1] + pd.Timedelta(hours=10), periods=20, freq="1h", tz="UTC")
    idx = idx_izq.append(idx_der)
    df = pd.DataFrame({"std_futura": np.full(len(idx), 0.005)}, index=idx)

    dev, holdout = hold_out_split(df, frac_holdout=0.2, gap_horas=24, horizonte_horas=24)

    assert holdout.index[0] == idx_der[0]
    assert dev.index[-1] + pd.Timedelta(hours=24) <= holdout.index[0]
    # La separación ya incluía 10h; solo faltaban 14h extra -> 80 - 14 = 66 filas en dev.
    assert len(dev) == 66


def test_hold_out_split_rechaza_gap_menor_al_horizonte() -> None:
    """RF-1: gap_holdout < horizonte_horas debe rechazarse explícitamente."""
    df = _serie_horaria(100)
    with pytest.raises(ValueError, match="gap_holdout"):
        hold_out_split(df, frac_holdout=0.2, gap_horas=23, horizonte_horas=24)


def test_hold_out_split_rechaza_datos_insuficientes_tras_purga() -> None:
    """RF-1: si la purga vacía `dev`, debe lanzar ValueError explícito."""
    df = _serie_horaria(25)
    with pytest.raises(ValueError, match="Observaciones insuficientes"):
        hold_out_split(df, frac_holdout=0.2, gap_horas=24, horizonte_horas=24)


@pytest.mark.parametrize(
    "df_invalido",
    [
        pd.DataFrame({"std_futura": []}, index=pd.DatetimeIndex([], tz="UTC")),
        pd.DataFrame({"std_futura": [0.01, 0.02]}),  # RangeIndex
        pd.DataFrame(
            {"std_futura": [0.01, 0.02]},
            index=pd.date_range("2024-01-01", periods=2, freq="1h"),  # naive
        ),
        pd.DataFrame(
            {"std_futura": [0.01, 0.02]},
            index=pd.DatetimeIndex(["2024-01-01T01:00Z", "2024-01-01T00:00Z"]),  # desordenado
        ),
        pd.DataFrame(
            {"std_futura": [0.01, 0.02]},
            index=pd.DatetimeIndex(["2024-01-01T00:00Z", "2024-01-01T00:00Z"]),  # duplicado
        ),
    ],
)
def test_hold_out_split_rechaza_indices_invalidos(df_invalido: pd.DataFrame) -> None:
    with pytest.raises(ValueError):
        hold_out_split(df_invalido, frac_holdout=0.2, gap_horas=2, horizonte_horas=2)


def test_walk_forward_splits_expansivos_con_purga_temporal_exacta() -> None:
    """RF-1: ventanas expansivas cumplen t_train_max + gap <= t_test_min en cada fold."""
    df = _serie_horaria(300)
    folds = list(walk_forward_splits(df, n_splits=5, gap_horas=24, horizonte_horas=24))

    assert len(folds) == 5
    tamanos_train: list[int] = []
    for tr, te in folds:
        assert len(tr) > 0 and len(te) > 0
        assert df.index[tr[-1]] + pd.Timedelta(hours=24) <= df.index[te[0]]
        tamanos_train.append(len(tr))
    assert tamanos_train == sorted(tamanos_train)
    assert tamanos_train[-1] > tamanos_train[0]


def test_walk_forward_splits_maneja_hueco_en_frontera_sin_fuga() -> None:
    """Caso límite: con huecos internos en la serie, mantiene separación >= gap_horas."""
    idx_a = pd.date_range("2024-01-01T00:00:00Z", periods=100, freq="1h", tz="UTC")
    idx_b = pd.date_range(idx_a[-1] + pd.Timedelta(hours=36), periods=200, freq="1h", tz="UTC")
    df = pd.DataFrame({"vol_1d": np.full(300, 0.005)}, index=idx_a.append(idx_b))

    folds = list(walk_forward_splits(df, n_splits=4, gap_horas=24, horizonte_horas=24))
    assert len(folds) == 4
    for tr, te in folds:
        assert df.index[tr[-1]] + pd.Timedelta(hours=24) <= df.index[te[0]]


def test_walk_forward_splits_rechaza_gap_menor_al_horizonte_o_insuficiente() -> None:
    """RF-1: rechaza gap < horizonte, n_splits < 2 o serie demasiado corta tras purga."""
    df = _serie_horaria(120)
    with pytest.raises(ValueError, match="gap_walkforward"):
        list(walk_forward_splits(df, n_splits=3, gap_horas=12, horizonte_horas=24))
    with pytest.raises(ValueError, match="n_splits"):
        list(walk_forward_splits(df, n_splits=1, gap_horas=24, horizonte_horas=24))
    with pytest.raises(ValueError, match="sin observaciones suficientes"):
        list(walk_forward_splits(_serie_horaria(60), n_splits=5, gap_horas=24, horizonte_horas=24))
