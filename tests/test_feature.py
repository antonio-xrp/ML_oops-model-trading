from __future__ import annotations

import numpy as np
import pandas as pd

from mo_trading.features.volatility import construir_features_volatilidad
from mo_trading.labeling.volatility_target import construir_target_volatilidad


def _generar_df_ficticio(n: int = 1000, seed: int = 0) -> pd.DataFrame:
    """OHLCV sintético suficiente para calcular todas las features (incluye vol_1m)."""
    rng = np.random.default_rng(seed)
    close = 50_000 * np.exp(np.cumsum(rng.normal(0, 0.004, n)))
    fechas = pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC")

    df = pd.DataFrame({"close": close, "volume": rng.uniform(100, 1000, n)}, index=fechas)
    df["open"] = df["close"].shift(1).fillna(df["close"].iloc[0])
    df["high"] = df[["open", "close"]].max(axis=1) * 1.001
    df["low"] = df[["open", "close"]].min(axis=1) * 0.999
    return df


def test_features_no_usan_datos_futuros() -> None:
    """Una feature calculada en la fila `corte` no debe cambiar al agregar filas futuras.

    Si cambiara, significaría que el cálculo de la feature en ese punto depende
    de información que, en producción real, todavía no existiría (look-ahead bias).
    """
    df_completo = _generar_df_ficticio(n=1000)
    df_completo = construir_target_volatilidad(df_completo, horizonte=24)

    corte = 800

    f_completo, feats = construir_features_volatilidad(df_completo)
    fila_con_futuro = f_completo.iloc[corte]

    df_hasta_corte = df_completo.iloc[: corte + 1]
    f_hasta_corte, _ = construir_features_volatilidad(df_hasta_corte)
    fila_sin_futuro = f_hasta_corte.iloc[-1]

    for feat in feats:
        valor_con_futuro = fila_con_futuro[feat]
        valor_sin_futuro = fila_sin_futuro[feat]

        if pd.isna(valor_con_futuro) or pd.isna(valor_sin_futuro):
            assert pd.isna(valor_con_futuro) and pd.isna(valor_sin_futuro), (
                f"Feature '{feat}': inconsistencia de NaN entre ambas versiones"
            )
            continue

        assert np.isclose(valor_con_futuro, valor_sin_futuro, rtol=1e-10), (
            f"Feature '{feat}' cambia al agregar datos futuros — posible look-ahead bias. "
            f"Con futuro: {valor_con_futuro}, sin futuro: {valor_sin_futuro}"
        )


def test_features_tienen_nan_solo_al_inicio() -> None:
    """Después del warm-up necesario (720 velas para vol_1m), no deberían quedar NaN."""
    df = _generar_df_ficticio(n=1000)
    df = construir_target_volatilidad(df, horizonte=24)
    f, feats = construir_features_volatilidad(df)

    cola = f.iloc[720:]
    assert cola[feats].notna().all().all(), "Hay NaN inesperados después del periodo de warm-up"
