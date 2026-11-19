from __future__ import annotations

import numpy as np
import pandas as pd

from mo_trading.features.volatility import construir_features_volatilidad
from mo_trading.labeling.volatility_target import construir_target_volatilidad


#Generamos datos ficticios (Mocking)
def _generar_df_ficticio(n: int = 1000, seed: int = 0) -> pd.DataFrame:
    """OHLCV sintético, suficiente para calcular todas las features (incluye vol_1m)."""
    
    #Genera datos aleatorios
    rng = np.random.default_rng(seed)
    close = 50_000 * np.exp(np.cumsum(rng.normal(0, 0.004, n)))
    fechas = pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC")

    df = pd.DataFrame({"close": close, "volume": rng.uniform(100, 1000, n)}, index=fechas)
    df["open"] = df["close"].shift(1).fillna(df["close"].iloc[0])
    df["high"] = df[["open", "close"]].max(axis=1) * 1.001
    df["low"] = df[["open", "close"]].min(axis=1) * 0.999
    return df


def test_features_no_usan_datos_futuros():
    """Una feature calculada en la fila `corte` no debe cambiar al agregar filas futuras.

    Si cambiara, significaría que el cálculo de la feature en ese punto depende
    de información que, en producción real, todavía no existiría (look-ahead bias).
    """
    df_completo = _generar_df_ficticio(n=1000)
    df_completo = construir_target_volatilidad(df_completo, horizonte=24)

    corte = 800  # un punto intermedio, bien alejado del inicio y del final

    # Versión A: calculamos features viendo TODO el dataframe (incluye "futuro")
    f_completo, feats = construir_features_volatilidad(df_completo)
    fila_con_futuro = f_completo.iloc[corte] # Extraemos la fila 800

    # Versión B: calculamos features viendo SOLO datos hasta `corte` (como en producción real)
    df_hasta_corte = df_completo.iloc[: corte + 1] # 800 filas
    f_hasta_corte, _ = construir_features_volatilidad(df_hasta_corte)
    fila_sin_futuro = f_hasta_corte.iloc[-1]

    for feat in feats:
        valor_con_futuro = fila_con_futuro[feat]
        valor_sin_futuro = fila_sin_futuro[feat]

        # Si alguno es NaN, ambos deben serlo (p.ej. al inicio de la serie, por falta de historia)
        if pd.isna(valor_con_futuro) or pd.isna(valor_sin_futuro):
            assert pd.isna(valor_con_futuro) and pd.isna(valor_sin_futuro), (
                f"Feature '{feat}': inconsistencia de NaN entre ambas versiones"
            )
            continue

        assert np.isclose(valor_con_futuro, valor_sin_futuro, rtol=1e-10), (
            f"Feature '{feat}' cambia al agregar datos futuros — posible look-ahead bias. "
            f"Con futuro: {valor_con_futuro}, sin futuro: {valor_sin_futuro}"
        )


def test_target_mira_hacia_adelante_correctamente():
    """std_futura en la fila t debe depender de retornos ESTRICTAMENTE posteriores a t,
    nunca del retorno de la propia fila t.
    """
    df = _generar_df_ficticio(n=200)
    df = construir_target_volatilidad(df, horizonte=24)

    i = 50  # una fila cualquiera con suficiente historia hacia adelante
    esperado = df["retorno_log"].iloc[i + 1 : i + 1 + 24].std()
    obtenido = df["std_futura"].iloc[i]

    assert np.isclose(esperado, obtenido, rtol=1e-10), (
        f"std_futura en la fila {i} no coincide con el cálculo manual hacia adelante. "
        f"Esperado: {esperado}, obtenido: {obtenido}"
    )


def test_features_tienen_nan_solo_al_inicio():
    """Después del warm-up necesario (720 velas para vol_1m), no deberían quedar NaN."""
    df = _generar_df_ficticio(n=1000)
    df = construir_target_volatilidad(df, horizonte=24)
    f, feats = construir_features_volatilidad(df)

    # Las primeras 24*30 = 720 filas pueden tener NaN por falta de historia (vol_1m)
    cola = f.iloc[720:]
    assert cola[feats].notna().all().all(), "Hay NaN inesperados después del periodo de warm-up"