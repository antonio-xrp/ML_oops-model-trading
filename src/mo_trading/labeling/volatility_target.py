from __future__ import annotations

import numpy as np
import pandas as pd


def construir_target_volatilidad(df: pd.DataFrame, horizonte: int = 24) -> pd.DataFrame:
    """Target: volatilidad realizada (std de log-retornos) de las próximas `horizonte` velas.

    Args:
        df: DataFrame con columna "close", index temporal.
        horizonte: número de velas hacia adelante para medir la volatilidad futura.

    Returns:
        Copia de df con columnas "retorno_log" y "std_futura".
    """
    df = df.copy()
    df["retorno_log"] = np.log(df["close"]).diff()
    df["std_futura"] = (
        df["retorno_log"].shift(-1).rolling(horizonte).std().shift(-(horizonte - 1))
    )
    return df
