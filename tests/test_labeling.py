from __future__ import annotations

import numpy as np
import pandas as pd

from mo_trading.labeling.volatility_target import construir_target_volatilidad


def _generar_df_ficticio(n: int = 200, seed: int = 0) -> pd.DataFrame:
    """OHLCV sintético mínimo para validar construcción del target."""
    rng = np.random.default_rng(seed)
    close = 50_000 * np.exp(np.cumsum(rng.normal(0, 0.004, n)))
    fechas = pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC")
    return pd.DataFrame({"close": close}, index=fechas)


def test_target_mira_hacia_adelante_correctamente() -> None:
    """std_futura en la fila t debe depender de retornos ESTRICTAMENTE posteriores a t,
    nunca del retorno de la propia fila t.
    """
    df = _generar_df_ficticio(n=200)
    df = construir_target_volatilidad(df, horizonte=24)

    i = 50
    esperado = df["retorno_log"].iloc[i + 1 : i + 1 + 24].std()
    obtenido = df["std_futura"].iloc[i]

    assert np.isclose(esperado, obtenido, rtol=1e-10), (
        f"std_futura en la fila {i} no coincide con el cálculo manual hacia adelante. "
        f"Esperado: {esperado}, obtenido: {obtenido}"
    )
