from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from mo_trading.features.volatility import calcular_retornos_log_horarios
from mo_trading.labeling.volatility_target import construir_target_volatilidad


def _generar_df_ficticio(n: int = 200, seed: int = 0) -> pd.DataFrame:
    """Serie mínima con `close` e índice horario UTC para validar el target."""
    rng = np.random.default_rng(seed)
    close = 50_000 * np.exp(np.cumsum(rng.normal(0, 0.004, n)))
    fechas = pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC")
    return pd.DataFrame({"close": close}, index=fechas)


def _eliminar_rango_horas(df: pd.DataFrame, inicio_pos: int, horas_faltantes: int) -> pd.DataFrame:
    return pd.concat([df.iloc[:inicio_pos], df.iloc[inicio_pos + horas_faltantes :]])


def test_target_mira_hacia_adelante_correctamente_y_no_muta() -> None:
    """RF-6 / RF-2: std_futura en t usa exactamente (t, t+24], sin incluir t ni mutar entrada."""
    df = _generar_df_ficticio(n=200)
    copia = df.copy(deep=True)
    res = construir_target_volatilidad(df, horizonte=24)

    pd.testing.assert_frame_equal(df, copia)
    i = 50
    esperado = res["retorno_log"].iloc[i + 1 : i + 1 + 24].std(ddof=1)
    assert np.isclose(esperado, res["std_futura"].iloc[i], rtol=1e-12, atol=1e-15)

    # Fin de serie: últimas 24 filas son NaN y la fila -25 es la última válida.
    assert res["std_futura"].iloc[-24:].isna().all()
    assert pd.notna(res["std_futura"].iloc[-25])


def test_target_comparte_retornos_con_features_y_preserva_unidad_us() -> None:
    """RF-3: retorno_log en target coincide exactamente con calcular_retornos_log_horarios."""
    df = _eliminar_rango_horas(_generar_df_ficticio(n=100), inicio_pos=40, horas_faltantes=3)
    df.index = df.index.as_unit("us")

    res = construir_target_volatilidad(df, horizonte=24)
    ret_compartido = calcular_retornos_log_horarios(df)

    assert res.index.equals(df.index)
    assert res.index.dtype == df.index.dtype
    pd.testing.assert_series_equal(res["retorno_log"], ret_compartido)


def test_target_estricto_ante_hueco_en_inicio_medio_y_fin_de_horizonte() -> None:
    """RF-6: cualquier hueco en (t, t+H] invalida std_futura; huecos fuera no afectan."""
    df = _generar_df_ficticio(n=120)
    # Eliminamos la vela en posición 50 (hueco de 1h faltante).
    df_hueco = _eliminar_rango_horas(df, inicio_pos=50, horas_faltantes=1)
    res = construir_target_volatilidad(df_hueco, horizonte=24)

    # 1) Hueco en t + 1h (t = pos 49, falta pos 50) -> NaN.
    assert pd.isna(res.loc[df.index[49], "std_futura"])
    # 2) Hueco intermedio en (t, t+24] (t = pos 40, falta pos 50) -> NaN.
    assert pd.isna(res.loc[df.index[40], "std_futura"])
    # 3) Hueco en el extremo final t + 24h (t = pos 26, falta pos 50) -> NaN.
    assert pd.isna(res.loc[df.index[26], "std_futura"])
    # 4) Hueco justo fuera del horizonte en t + 25h (t = pos 25, (25, 49] completo) -> válido.
    assert pd.notna(res.loc[df.index[25], "std_futura"])
    # 5) Reapertura tras el hueco (t = pos 51): su retorno propio es NaN pero (51, 75] es completo.
    assert pd.isna(res.loc[df.index[51], "retorno_log"])
    assert pd.notna(res.loc[df.index[51], "std_futura"])


def test_target_serie_corta_y_horizonte_por_defecto() -> None:
    """Serie de 1 vela no falla y usa horizonte por defecto de CONFIG cuando se omite."""
    df_1 = _generar_df_ficticio(n=1)
    res_1 = construir_target_volatilidad(df_1)
    assert len(res_1) == 1
    assert pd.isna(res_1["retorno_log"].iloc[0])
    assert pd.isna(res_1["std_futura"].iloc[0])


@pytest.mark.parametrize("horizonte_invalido", [0, 1, -5, True])
def test_target_rechaza_horizonte_menor_a_dos(horizonte_invalido: object) -> None:
    """RF-7: horizonte debe ser un entero >= 2."""
    df = _generar_df_ficticio(n=30)
    with pytest.raises(ValueError):
        construir_target_volatilidad(df, horizonte=horizonte_invalido)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "mutar",
    [
        lambda df: df.iloc[:0],
        lambda df: df.drop(columns=["close"]),
        lambda df: df.tz_localize(None),
        lambda df: df.set_axis(df.index + pd.Timedelta(minutes=15)),
        lambda df: df.assign(close=df["close"].where(df.index != df.index[3], 0.0)),
    ],
)
def test_target_rechaza_precondiciones_invalidas(mutar: object) -> None:
    """RF-2: construir_target_volatilidad valida precondiciones vía features.volatility."""
    df_invalido = mutar(_generar_df_ficticio(n=30))  # type: ignore[operator]
    with pytest.raises(ValueError):
        construir_target_volatilidad(df_invalido, horizonte=24)
