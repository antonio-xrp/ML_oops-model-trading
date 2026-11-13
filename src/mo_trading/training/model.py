from __future__ import annotations

from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler

from mo_trading.config import CONFIG


def construir_pipeline(alpha: float | None = None) -> Pipeline:
    """Única fuente de verdad para la arquitectura del modelo.

    Usada tanto en walk-forward como en el entrenamiento final,
    para garantizar que ambos usan exactamente el mismo pipeline.
    """
    alpha_final = alpha if alpha is not None else CONFIG.training.ridge_alpha
    return make_pipeline(StandardScaler(), Ridge(alpha=alpha_final))
