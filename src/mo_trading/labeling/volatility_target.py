from __future__ import annotations

import pandas as pd

from mo_trading.config import CONFIG
from mo_trading.features.volatility import _retornos_log_en_malla, validar_serie_horaria


def construir_target_volatilidad(
    df: pd.DataFrame,
    horizonte: int | None = None,
) -> pd.DataFrame:
    """Target: volatilidad realizada (std muestral de log-retornos horarios) en `(t, t + H]`.

    Reutiliza los retornos horarios en malla de `features.volatility` y exige cobertura
    estricta del 100% dentro del horizonte futuro (sin mutar el DataFrame de entrada).
    """
    h = CONFIG.target.horizonte_horas if horizonte is None else horizonte
    if isinstance(h, bool) or not isinstance(h, int) or h < 2:
        raise ValueError(f"'horizonte' debe ser un entero >= 2 (recibido: {h!r}).")

    validar_serie_horaria(df, ("close",))
    _, ret_malla = _retornos_log_en_malla(df)
    std_futura_malla = (
        ret_malla.shift(-1).rolling(window=h, min_periods=h).std(ddof=1).shift(-(h - 1))
    )

    resultado = df.copy()
    resultado["retorno_log"] = ret_malla.reindex(df.index)
    resultado["std_futura"] = std_futura_malla.reindex(df.index)
    return resultado
