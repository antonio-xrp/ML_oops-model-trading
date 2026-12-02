from __future__ import annotations

import pandas as pd


def construir_features_volatilidad(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Features estilo HAR-RV (corto, mediano, largo plazo) + volumen relativo.

    Requiere que df ya tenga la columna "retorno_log"
    (ver labeling.volatility_target.construir_target_volatilidad).
    """
    f = pd.DataFrame(index=df.index)
    retorno = df["retorno_log"]

    f["vol_6h"] = retorno.rolling(6).std()
    f["vol_1d"] = retorno.rolling(24).std()
    f["vol_1w"] = retorno.rolling(24 * 7).std()
    f["vol_1m"] = retorno.rolling(24 * 30).std()
    f["vol_rel"] = df["volume"] / df["volume"].rolling(20).mean()

    feats = list(f.columns)
    return f, feats
