from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.utils.validation import check_is_fitted

from mo_trading.config import CONFIG, TargetTransform, TrainingConfig

_TRANSFORMACIONES_VALIDAS: frozenset[str] = frozenset({"none", "log", "log_smearing"})


class ModeloVolatilidad(BaseEstimator, RegressorMixin):
    """Pipeline Ridge estandarizado con transformación opcional del target y positividad `> 0`."""

    def __init__(
        self,
        alpha: float = 1.0,
        target_transform: TargetTransform = "none",
        min_prediccion: float = 1.0e-6,
    ) -> None:
        self.alpha = alpha
        self.target_transform = target_transform
        self.min_prediccion = min_prediccion

    def fit(self, X: pd.DataFrame | np.ndarray, y: pd.Series | np.ndarray) -> ModeloVolatilidad:
        if self.alpha <= 0.0:
            raise ValueError(f"'alpha' debe ser > 0 (recibido: {self.alpha}).")
        if self.min_prediccion <= 0.0:
            raise ValueError(f"'min_prediccion' debe ser > 0 (recibido: {self.min_prediccion}).")
        if self.target_transform not in _TRANSFORMACIONES_VALIDAS:
            raise ValueError(
                f"'target_transform' inválido: {self.target_transform!r} "
                f"(válidos: {sorted(_TRANSFORMACIONES_VALIDAS)})."
            )

        y_arr = np.asarray(y, dtype=np.float64)
        if y_arr.size == 0 or not np.all(np.isfinite(y_arr)):
            raise ValueError("El target de entrenamiento debe ser no vacío y finito.")
        if self.target_transform != "none" and not np.all(y_arr > 0.0):
            raise ValueError("Las transformaciones logarítmicas requieren un target > 0.")

        pipeline: Pipeline = make_pipeline(StandardScaler(), Ridge(alpha=self.alpha))
        if self.target_transform == "none":
            pipeline.fit(X, y_arr)
            factor = 1.0
        else:
            z = np.log(y_arr)
            pipeline.fit(X, z)
            if self.target_transform == "log_smearing":
                residuos = z - np.asarray(pipeline.predict(X), dtype=np.float64)
                factor = float(np.mean(np.exp(residuos)))
            else:
                factor = 1.0

        self.pipeline_ = pipeline
        self.factor_correccion_ = factor
        return self

    def predict(self, X: pd.DataFrame | np.ndarray) -> np.ndarray:
        check_is_fitted(self, ["pipeline_", "factor_correccion_"])
        raw = np.asarray(self.pipeline_.predict(X), dtype=np.float64)
        if not np.all(np.isfinite(raw)):
            raise ValueError("La predicción lineal contiene valores no finitos.")

        if self.target_transform == "none":
            pred = np.maximum(raw, self.min_prediccion)
        else:
            with np.errstate(over="ignore"):
                pred = np.exp(raw) * self.factor_correccion_
            if not np.all(np.isfinite(pred)):
                raise ValueError("La retransformación exponencial produjo valores no finitos.")
            pred = np.maximum(pred, self.min_prediccion)

        return pred


def construir_pipeline(
    cfg_training: TrainingConfig | None = None,
    *,
    alpha: float | None = None,
    target_transform: TargetTransform | None = None,
    min_prediccion: float | None = None,
) -> ModeloVolatilidad:
    """Única fuente de verdad para construir el estimador de volatilidad desde configuración."""
    cfg = cfg_training if cfg_training is not None else CONFIG.training
    return ModeloVolatilidad(
        alpha=cfg.ridge_alpha if alpha is None else alpha,
        target_transform=cfg.target_transform if target_transform is None else target_transform,
        min_prediccion=cfg.min_prediccion if min_prediccion is None else min_prediccion,
    )
