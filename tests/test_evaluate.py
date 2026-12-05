from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from mo_trading.config import CONFIG
from mo_trading.training.evaluate import (
    calcular_metricas_volatilidad,
    calcular_qlike,
    evaluar_contra_baseline,
    evaluar_holdout,
    walk_forward_evaluacion,
)


def _dataset_sintetico(
    n: int = 400, *, señal_fuerte: bool = True, semilla: int = 11
) -> tuple[pd.DataFrame, list[str]]:
    rng = np.random.default_rng(semilla)
    idx = pd.date_range("2024-01-01T00:00:00Z", periods=n, freq="1h", tz="UTC")
    vol_1w = rng.uniform(0.003, 0.012, n)
    vol_1m = vol_1w * rng.uniform(0.9, 1.1, n)
    # vol_1d más ruidosa que vol_1w para que Ridge la supere cuando señal_fuerte=True.
    vol_1d = np.clip(vol_1w + rng.normal(0.0, 0.003, n), 0.001, 0.05)
    vol_6h = np.clip(vol_1d + rng.normal(0.0, 0.002, n), 0.001, 0.05)
    vol_rel = rng.uniform(0.3, 2.5, n)

    if señal_fuerte:
        std_futura = np.clip(0.85 * vol_1w + 0.15 * vol_1m + rng.normal(0.0, 0.0004, n), 0.001, 0.1)
    else:
        # El baseline vol_1d coincide casi exactamente con std_futura (imposible de vencer).
        std_futura = np.clip(vol_1d + rng.normal(0.0, 1e-6, n), 0.001, 0.1)

    feats = ["vol_6h", "vol_1d", "vol_1w", "vol_1m", "vol_rel"]
    df = pd.DataFrame(
        {
            "std_futura": std_futura,
            "vol_6h": vol_6h,
            "vol_1d": vol_1d,
            "vol_1w": vol_1w,
            "vol_1m": vol_1m,
            "vol_rel": vol_rel,
        },
        index=idx,
    )
    return df, feats


def test_calcular_qlike_propiedades_exactas() -> None:
    """RF-2: QLIKE es 0 ante predicción exacta y coincide con la fórmula sobre varianzas."""
    y = np.array([0.004, 0.008, 0.012])
    assert calcular_qlike(y, y) == pytest.approx(0.0, abs=1e-15)

    # Caso exacto: y = 0.02, y_pred = 0.01 -> ratio de varianzas = 4 -> 4 - ln(4) - 1
    esperado = 4.0 - math.log(4.0) - 1.0
    assert calcular_qlike(np.array([0.02]), np.array([0.01])) == pytest.approx(esperado, rel=1e-12)
    assert calcular_qlike(y, y * 1.2) > 0.0


@pytest.mark.parametrize(
    ("y_true", "y_pred"),
    [
        (np.array([0.0, 0.01]), np.array([0.01, 0.01])),
        (np.array([-0.01, 0.01]), np.array([0.01, 0.01])),
        (np.array([0.01, 0.01]), np.array([0.0, 0.01])),
        (np.array([0.01, 0.01]), np.array([-0.005, 0.01])),
        (np.array([np.nan, 0.01]), np.array([0.01, 0.01])),
        (np.array([0.01, 0.01]), np.array([np.inf, 0.01])),
        (np.array([]), np.array([])),
        (np.array([0.01, 0.02]), np.array([0.01])),
    ],
)
def test_calcular_qlike_rechaza_valores_no_positivos_o_no_finitos(
    y_true: np.ndarray, y_pred: np.ndarray
) -> None:
    """RF-2: valores <= 0, NaN, inf o vacíos deben lanzar ValueError explícito."""
    with pytest.raises(ValueError):
        calcular_qlike(y_true, y_pred)


def test_calcular_metricas_y_baseline_retornan_cuatro_metricas() -> None:
    y = np.array([0.004, 0.006, 0.008, 0.010])
    pred = np.array([0.0042, 0.0058, 0.0081, 0.0099])
    base = np.array([0.006, 0.004, 0.010, 0.006])

    m = calcular_metricas_volatilidad(y, pred)
    assert set(m.keys()) == {"MAE", "RMSE", "QLIKE", "R2"}

    comp = evaluar_contra_baseline(y, pred, base)
    assert set(comp.keys()) == {
        "MAE",
        "RMSE",
        "QLIKE",
        "R2",
        "MAE_baseline",
        "RMSE_baseline",
        "QLIKE_baseline",
        "R2_baseline",
    }
    assert comp["MAE"] < comp["MAE_baseline"]
    assert comp["QLIKE"] < comp["QLIKE_baseline"]


def test_walk_forward_evaluacion_aprueba_y_rechaza_segun_puerta() -> None:
    """RF-3: evalúa 4 métricas por ventana y aprueba según `min_ventanas_positivas_frac`."""
    cfg_tr = CONFIG.training.model_copy(
        update={
            "n_splits_walkforward": 3,
            "gap_walkforward": 24,
            "min_ventanas_positivas_frac": 0.6,
        }
    )
    df_ok, feats = _dataset_sintetico(400, señal_fuerte=True)
    rep_ok = walk_forward_evaluacion(df_ok, feats, cfg_tr, horizonte_horas=24)

    assert rep_ok["aprobado"] is True
    assert rep_ok["frac_ventanas_ganadas"] == pytest.approx(1.0)
    assert len(rep_ok["detalle"]) == 3
    for col in ("MAE", "RMSE", "QLIKE", "R2", "MAE_baseline", "RMSE_baseline", "QLIKE_baseline"):
        assert col in rep_ok["detalle"].columns
        assert col in rep_ok["resumen"]

    df_malo, _ = _dataset_sintetico(400, señal_fuerte=False)
    rep_malo = walk_forward_evaluacion(df_malo, feats, cfg_tr, horizonte_horas=24)
    assert rep_malo["aprobado"] is False
    assert rep_malo["frac_ventanas_ganadas"] < cfg_tr.min_ventanas_positivas_frac


def test_evaluar_holdout_exige_vencer_en_mae_y_qlike_simultaneamente(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RF-3: hold-out exige MAE < MAE_baseline Y QLIKE < QLIKE_baseline."""
    df_ok, feats = _dataset_sintetico(400, señal_fuerte=True)
    dev = df_ok.iloc[:300]
    holdout = df_ok.iloc[324:]

    rep_ok = evaluar_holdout(dev, holdout, feats, CONFIG.training)
    assert rep_ok["aprobado"] is True
    assert rep_ok["metricas"]["MAE"] < rep_ok["metricas"]["MAE_baseline"]
    assert rep_ok["metricas"]["QLIKE"] < rep_ok["metricas"]["QLIKE_baseline"]

    # Simula un modelo que vence en MAE pero pierde en QLIKE -> debe rechazarse.
    monkeypatch.setattr(
        "mo_trading.training.evaluate.evaluar_contra_baseline",
        lambda *_args, **_kwargs: {
            "MAE": 0.0018,
            "MAE_baseline": 0.0022,
            "RMSE": 0.0028,
            "RMSE_baseline": 0.0031,
            "QLIKE": 0.90,
            "QLIKE_baseline": 0.80,
            "R2": 0.25,
            "R2_baseline": -0.05,
        },
    )
    rep_falla_qlike = evaluar_holdout(dev, holdout, feats, CONFIG.training)
    assert rep_falla_qlike["aprobado"] is False

    # Simula un modelo que vence en QLIKE pero pierde en MAE -> debe rechazarse.
    monkeypatch.setattr(
        "mo_trading.training.evaluate.evaluar_contra_baseline",
        lambda *_args, **_kwargs: {
            "MAE": 0.0025,
            "MAE_baseline": 0.0022,
            "RMSE": 0.0028,
            "RMSE_baseline": 0.0031,
            "QLIKE": 0.45,
            "QLIKE_baseline": 0.80,
            "R2": 0.25,
            "R2_baseline": -0.05,
        },
    )
    rep_falla_mae = evaluar_holdout(dev, holdout, feats, CONFIG.training)
    assert rep_falla_mae["aprobado"] is False
