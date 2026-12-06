from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error

from mo_trading.config import CONFIG, TrainingConfig
from mo_trading.training.baselines import baseline_naive
from mo_trading.training.model import construir_pipeline
from mo_trading.training.splits import walk_forward_splits

METRICAS_EVALUACION: tuple[str, ...] = ("MAE", "RMSE", "QLIKE", "R2")


def _validar_vectores_positivos(
    y_true: pd.Series | np.ndarray, y_pred: pd.Series | np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    y_t = np.asarray(y_true, dtype=np.float64)
    y_p = np.asarray(y_pred, dtype=np.float64)
    if y_t.ndim != 1 or y_p.ndim != 1 or y_t.shape != y_p.shape:
        raise ValueError(
            f"y_true y y_pred deben ser vectores 1D de igual longitud "
            f"(recibidos: {y_t.shape} y {y_p.shape})."
        )
    if y_t.size == 0:
        raise ValueError("No se pueden calcular métricas sobre vectores vacíos.")
    if not np.all(np.isfinite(y_t)) or not np.all(np.isfinite(y_p)):
        raise ValueError("y_true y y_pred no pueden contener valores NaN ni infinitos.")
    if not np.all(y_t > 0.0):
        raise ValueError("y_true debe ser estrictamente positivo (> 0) para evaluar QLIKE.")
    if not np.all(y_p > 0.0):
        raise ValueError("y_pred debe ser estrictamente positivo (> 0) para evaluar QLIKE.")
    return y_t, y_p


def calcular_qlike(y_true: pd.Series | np.ndarray, y_pred: pd.Series | np.ndarray) -> float:
    """QLIKE sobre varianzas: media de `y² / ŷ² - ln(y² / ŷ²) - 1` (estrictamente >= 0)."""
    y_t, y_p = _validar_vectores_positivos(y_true, y_pred)
    ratio = (y_t**2) / (y_p**2)
    return float(np.mean(ratio - np.log(ratio) - 1.0))


def calcular_metricas_volatilidad(
    y_true: pd.Series | np.ndarray, y_pred: pd.Series | np.ndarray
) -> dict[str, float]:
    """Calcula MAE, RMSE, QLIKE y R² validando positividad y finitud."""
    y_t, y_p = _validar_vectores_positivos(y_true, y_pred)
    ratio = (y_t**2) / (y_p**2)
    return {
        "MAE": float(mean_absolute_error(y_t, y_p)),
        "RMSE": float(root_mean_squared_error(y_t, y_p)),
        "QLIKE": float(np.mean(ratio - np.log(ratio) - 1.0)),
        "R2": float(r2_score(y_t, y_p)),
    }


def evaluar_contra_baseline(
    y_true: pd.Series | np.ndarray,
    y_pred: pd.Series | np.ndarray,
    baseline_pred: pd.Series | np.ndarray,
) -> dict[str, float]:
    """Calcula las cuatro métricas para el modelo y para el baseline `vol_1d`."""
    metricas_modelo = calcular_metricas_volatilidad(y_true, y_pred)
    metricas_base = calcular_metricas_volatilidad(y_true, baseline_pred)
    return {
        **metricas_modelo,
        **{f"{clave}_baseline": valor for clave, valor in metricas_base.items()},
    }


def walk_forward_evaluacion(
    dev: pd.DataFrame,
    feats: list[str],
    cfg_training: TrainingConfig | None = None,
    *,
    horizonte_horas: int | None = None,
) -> dict[str, Any]:
    """Corre walk-forward con purga, compara contra `vol_1d` y evalúa la puerta en `dev`."""
    cfg_tr = cfg_training if cfg_training is not None else CONFIG.training
    horizonte = CONFIG.target.horizonte_horas if horizonte_horas is None else horizonte_horas

    X, y = dev[feats], dev["std_futura"]
    baseline_full = baseline_naive(dev)
    resultados: list[dict[str, float | int]] = []

    for k, (train_idx, test_idx) in enumerate(
        walk_forward_splits(
            X,
            cfg_tr.n_splits_walkforward,
            cfg_tr.gap_walkforward,
            horizonte_horas=horizonte,
        ),
        start=1,
    ):
        modelo = construir_pipeline(cfg_tr)
        modelo.fit(X.iloc[train_idx], y.iloc[train_idx])
        pred = modelo.predict(X.iloc[test_idx])

        metricas = evaluar_contra_baseline(
            y.iloc[test_idx],
            pred,
            baseline_full.iloc[test_idx],
        )
        resultados.append({"ventana": k, **metricas})

    df_res = pd.DataFrame(resultados)
    frac_ganadas = float((df_res["MAE"] < df_res["MAE_baseline"]).mean())
    aprobado = bool(frac_ganadas >= cfg_tr.min_ventanas_positivas_frac)
    cols_metricas = [c for c in df_res.columns if c != "ventana"]
    resumen = {col: float(df_res[col].mean()) for col in cols_metricas}

    return {
        "detalle": df_res,
        "resumen": resumen,
        "frac_ventanas_ganadas": frac_ganadas,
        "aprobado": aprobado,
    }


def evaluar_holdout(
    dev: pd.DataFrame,
    holdout: pd.DataFrame,
    feats: list[str],
    cfg_training: TrainingConfig | None = None,
) -> dict[str, Any]:
    """Entrena únicamente sobre `dev`, evalúa en `hold-out` y exige vencer en MAE y QLIKE."""
    cfg_tr = cfg_training if cfg_training is not None else CONFIG.training

    modelo_dev = construir_pipeline(cfg_tr)
    modelo_dev.fit(dev[feats], dev["std_futura"])
    pred_holdout = modelo_dev.predict(holdout[feats])

    metricas = evaluar_contra_baseline(
        holdout["std_futura"],
        pred_holdout,
        baseline_naive(holdout),
    )
    aprobado = bool(
        metricas["MAE"] < metricas["MAE_baseline"]
        and metricas["QLIKE"] < metricas["QLIKE_baseline"]
    )
    return {
        "metricas": metricas,
        "aprobado": aprobado,
        "modelo": modelo_dev,
    }
