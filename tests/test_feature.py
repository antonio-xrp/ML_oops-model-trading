from __future__ import annotations

import ast
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mo_trading.config import FeaturesConfig
from mo_trading.features import volatility as vol_mod
from mo_trading.features.volatility import (
    calcular_retornos_log_horarios,
    construir_features_volatilidad,
)


def _generar_df_ficticio(n: int = 1000, seed: int = 0) -> pd.DataFrame:
    """OHLCV sintético puro (sin columna retorno_log) suficiente para vol_1m."""
    rng = np.random.default_rng(seed)
    close = 50_000 * np.exp(np.cumsum(rng.normal(0, 0.004, n)))
    fechas = pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC")

    df = pd.DataFrame({"close": close, "volume": rng.uniform(100, 1000, n)}, index=fechas)
    df["open"] = df["close"].shift(1).fillna(df["close"].iloc[0])
    df["high"] = df[["open", "close"]].max(axis=1) * 1.001
    df["low"] = df[["open", "close"]].min(axis=1) * 0.999
    return df


def _eliminar_rango_horas(df: pd.DataFrame, inicio_pos: int, horas_faltantes: int) -> pd.DataFrame:
    """Elimina `horas_faltantes` velas consecutivas para simular un hueco > 1h."""
    return pd.concat([df.iloc[:inicio_pos], df.iloc[inicio_pos + horas_faltantes :]])


def test_modulo_features_no_importa_labeling() -> None:
    """RF-1 / Principio 6: features/volatility.py nunca debe depender de labeling/."""
    codigo = Path(vol_mod.__file__).read_text(encoding="utf-8")
    arbol = ast.parse(codigo)
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            assert all("labeling" not in alias.name for alias in nodo.names)
        elif isinstance(nodo, ast.ImportFrom):
            assert "labeling" not in (nodo.module or "")


def test_paridad_directa_sobre_ohlcv_ignora_retorno_externo_y_no_muta() -> None:
    """RF-1 / RF-2: opera sobre OHLCV puro, ignora retorno_log previo y no muta la entrada."""
    df = _generar_df_ficticio(n=800)
    copia_original = df.copy(deep=True)

    f_puro, feats = construir_features_volatilidad(df)
    pd.testing.assert_frame_equal(df, copia_original)
    assert feats == ["vol_6h", "vol_1d", "vol_1w", "vol_1m", "vol_rel"]
    assert list(f_puro.columns) == feats
    assert f_puro.index.equals(df.index)

    df_con_ruido = df.copy()
    df_con_ruido["retorno_log"] = 999.0
    f_con_ruido, _ = construir_features_volatilidad(df_con_ruido)
    pd.testing.assert_frame_equal(f_puro, f_con_ruido)


def test_respeta_orden_configurado_y_unidad_datetime_us() -> None:
    """RF-1: respeta el orden en FeaturesConfig y preserva índice datetime64[us, UTC]."""
    df = _generar_df_ficticio(n=800)
    df.index = df.index.as_unit("us")
    cfg = FeaturesConfig(
        nombres=["vol_rel", "vol_1m", "vol_1w", "vol_1d", "vol_6h"],
        ventanas_volatilidad_horas={"vol_6h": 6, "vol_1d": 24, "vol_1w": 168, "vol_1m": 720},
        ventana_volumen_horas=20,
        cobertura_minima=0.9,
    )

    f, feats = construir_features_volatilidad(df, cfg=cfg)
    assert feats == cfg.nombres
    assert list(f.columns) == cfg.nombres
    assert f.index.equals(df.index)
    assert f.index.dtype == df.index.dtype


def test_equivalencia_exacta_en_serie_sin_huecos_y_nan_solo_en_warmup() -> None:
    """Sin huecos coincide exactamente con el cálculo estándar y no deja NaN tras 720h."""
    df = _generar_df_ficticio(n=1000)
    f, feats = construir_features_volatilidad(df)

    ret = np.log(df["close"]).diff()
    esperado = pd.DataFrame(
        {
            "vol_6h": ret.rolling(6).std(),
            "vol_1d": ret.rolling(24).std(),
            "vol_1w": ret.rolling(168).std(),
            "vol_1m": ret.rolling(720).std(),
            "vol_rel": df["volume"] / df["volume"].rolling(20).mean(),
        },
        index=df.index,
    )

    assert f.iloc[720:][feats].notna().all().all()
    pd.testing.assert_frame_equal(f, esperado, check_exact=False, rtol=1e-12, atol=1e-15)


def test_retornos_horarios_invalidan_saltos_multi_hora() -> None:
    """RF-3: inicio de serie y primera vela tras hueco > 1h producen NaN; adyacentes 1h no."""
    df = _generar_df_ficticio(n=60)
    df_hueco = _eliminar_rango_horas(df, inicio_pos=20, horas_faltantes=3)
    ts_reapertura = df.index[23]
    ts_siguiente = df.index[24]

    ret = calcular_retornos_log_horarios(df_hueco)

    assert ret.index.equals(df_hueco.index)
    assert pd.isna(ret.iloc[0])
    assert pd.isna(ret.loc[ts_reapertura])
    esperado_siguiente = np.log(df.loc[ts_siguiente, "close"] / df.loc[ts_reapertura, "close"])
    assert np.isclose(ret.loc[ts_siguiente], esperado_siguiente, rtol=1e-12)


def test_ventanas_tiempo_real_y_umbral_cobertura_volatilidad() -> None:
    """RF-4: ventanas calendario sin arrastrar pasado; cobertura arriba/abajo del umbral."""
    df = _generar_df_ficticio(n=900)

    # 1) Hueco de 1h faltante (2 retornos NaN) -> vol_1d (22/24 >= 0.90) válida; vol_6h (4/6) NaN.
    df_gap_1h = _eliminar_rango_horas(df, inicio_pos=750, horas_faltantes=1)
    ts_eval = df.index[753]  # 2h tras la reapertura: ambos NaN caen dentro de 6h y 24h
    f_1h, _ = construir_features_volatilidad(df_gap_1h)

    assert len(f_1h) == len(df_gap_1h)  # sin filas sintéticas
    assert pd.isna(f_1h.loc[ts_eval, "vol_6h"])
    assert pd.notna(f_1h.loc[ts_eval, "vol_1d"])

    # Verificar que vol_1d usa SOLO los 22 retornos válidos dentro de (ts_eval - 24h, ts_eval]
    ret_1h = calcular_retornos_log_horarios(df_gap_1h)
    ventana_24h = ret_1h.loc[
        (ret_1h.index > ts_eval - pd.Timedelta(hours=24)) & (ret_1h.index <= ts_eval)
    ]
    validos_24h = ventana_24h.dropna()
    assert len(validos_24h) == 22
    assert np.isclose(f_1h.loc[ts_eval, "vol_1d"], validos_24h.std(ddof=1), rtol=1e-12)

    # 2) Hueco de 2h faltantes (3 retornos NaN -> 21/24 < 22) -> vol_1d NaN, vol_1m válida.
    df_gap_2h = _eliminar_rango_horas(df, inicio_pos=750, horas_faltantes=2)
    ts_eval_2h = df.index[754]
    f_2h, _ = construir_features_volatilidad(df_gap_2h)
    assert pd.isna(f_2h.loc[ts_eval_2h, "vol_1d"])
    assert pd.notna(f_2h.loc[ts_eval_2h, "vol_1m"])

    # 3) Hueco de 34h (35 retornos NaN -> 685/720 >= 648) -> vol_1m sigue válida.
    df_gap_34h = _eliminar_rango_horas(df, inicio_pos=750, horas_faltantes=34)
    ts_eval_34h = df.index[790]
    f_34h, _ = construir_features_volatilidad(df_gap_34h)
    assert pd.notna(f_34h.loc[ts_eval_34h, "vol_1m"])
    assert pd.isna(f_34h.loc[ts_eval_34h, "vol_1w"])  # 133/168 < 152


def test_warmup_calendario_completo_y_minimo_dos_observaciones() -> None:
    """RF-4 / RF-5: con cobertura < 1, exige warm-up calendario completo y >= 2 obs en std."""
    df = _generar_df_ficticio(n=800)
    cfg = FeaturesConfig(
        nombres=["vol_6h", "vol_1d", "vol_1w", "vol_1m", "vol_rel"],
        ventanas_volatilidad_horas={"vol_6h": 6, "vol_1d": 24, "vol_1w": 168, "vol_1m": 720},
        ventana_volumen_horas=20,
        cobertura_minima=0.5,
    )
    f, _ = construir_features_volatilidad(df, cfg=cfg)

    # Incluso con cobertura=0.5, antes del ancho completo W debe ser NaN
    assert f["vol_1m"].iloc[:720].isna().all()
    assert pd.notna(f["vol_1m"].iloc[720])
    assert f["vol_rel"].iloc[:19].isna().all()
    assert pd.notna(f["vol_rel"].iloc[19])

    # Con cobertura muy baja (0.05 -> ceil(6 * 0.05) = 1), max(2, ...) sigue exigiendo >= 2 retornos
    df_mucho_hueco = _eliminar_rango_horas(df.iloc[:40], inicio_pos=15, horas_faltantes=4)
    cfg_baja = FeaturesConfig(
        nombres=["vol_6h", "vol_1d", "vol_1w", "vol_1m", "vol_rel"],
        ventanas_volatilidad_horas={"vol_6h": 6, "vol_1d": 24, "vol_1w": 168, "vol_1m": 720},
        ventana_volumen_horas=20,
        cobertura_minima=0.05,
    )
    f_baja, _ = construir_features_volatilidad(df_mucho_hueco, cfg=cfg_baja)
    # En la reapertura (idx 19), (13:00, 19:00] solo tiene 1 retorno válido (14:00) -> debe ser NaN
    assert pd.isna(f_baja.loc[df.index[19], "vol_6h"])


def test_vol_rel_cobertura_volumen_cero_y_media_cero_sin_inf() -> None:
    """RF-5: volume == 0 con media > 0 da 0.0; media == 0 da NaN; respeta cobertura de 20h."""
    df = _generar_df_ficticio(n=100)
    # Caso 1: una vela con volume == 0 y media positiva -> 0.0
    df.iloc[30, df.columns.get_loc("volume")] = 0.0
    # Caso 2: 20 velas consecutivas con volume == 0 -> media == 0 -> NaN (nunca inf)
    df.iloc[50:70, df.columns.get_loc("volume")] = 0.0

    f, _ = construir_features_volatilidad(df)
    assert f["vol_rel"].iloc[30] == 0.0
    assert pd.isna(f["vol_rel"].iloc[69])
    assert not np.isinf(f["vol_rel"].to_numpy(dtype=float)).any()

    # Caso 3: cobertura en vol_rel (20h, 0.90 -> min 18 velas): 2 faltantes ok, 3 faltantes NaN
    df_2_miss = _eliminar_rango_horas(_generar_df_ficticio(n=60), inicio_pos=30, horas_faltantes=2)
    f_2_miss, _ = construir_features_volatilidad(df_2_miss)
    ts_check = df_2_miss.index[35]
    assert pd.notna(f_2_miss.loc[ts_check, "vol_rel"])

    df_3_miss = _eliminar_rango_horas(_generar_df_ficticio(n=60), inicio_pos=30, horas_faltantes=3)
    f_3_miss, _ = construir_features_volatilidad(df_3_miss)
    assert pd.isna(f_3_miss.loc[df_3_miss.index[35], "vol_rel"])


def test_serie_corta_de_una_vela_no_falla() -> None:
    """Serie válida de 1 vela no falla y emite NaN en todas las features."""
    df_1 = _generar_df_ficticio(n=1)
    f, feats = construir_features_volatilidad(df_1)

    assert len(f) == 1
    assert f.index.equals(df_1.index)
    assert f[feats].isna().all().all()


def test_features_no_usan_datos_futuros_con_y_sin_huecos() -> None:
    """RF-1: invarianza causal estricta en series continuas y con huecos."""
    df_continuo = _generar_df_ficticio(n=900)
    df_con_huecos = _eliminar_rango_horas(
        _eliminar_rango_horas(df_continuo, inicio_pos=750, horas_faltantes=5),
        inicio_pos=820,
        horas_faltantes=3,
    )

    for df in (df_continuo, df_con_huecos):
        f_completo, feats = construir_features_volatilidad(df)
        for corte in (760, 800):
            fila_con_futuro = f_completo.iloc[corte]
            f_truncado, _ = construir_features_volatilidad(df.iloc[: corte + 1])
            fila_sin_futuro = f_truncado.iloc[-1]

            for feat in feats:
                a, b = fila_con_futuro[feat], fila_sin_futuro[feat]
                if pd.isna(a) or pd.isna(b):
                    assert pd.isna(a) and pd.isna(b), f"Inconsistencia NaN en {feat} corte {corte}"
                else:
                    assert np.isclose(a, b, rtol=1e-12, atol=1e-15), (
                        f"Feature '{feat}' cambia al agregar futuro en corte {corte}: {a} vs {b}"
                    )


@pytest.mark.parametrize(
    "mutar",
    [
        lambda df: df.iloc[:0],  # vacío
        lambda df: df.drop(columns=["close"]),  # falta close
        lambda df: df.drop(columns=["volume"]),  # falta volume
        lambda df: df.reset_index(drop=True),  # índice no DatetimeIndex
        lambda df: df.tz_localize(None),  # sin UTC
        lambda df: df.tz_convert("America/Bogota"),  # zona no UTC
        lambda df: df.set_axis(pd.DatetimeIndex([pd.NaT, *df.index[1:]])),  # NaT en índice
        lambda df: pd.concat([df.iloc[:5], df.iloc[4:6]]),  # duplicados
        lambda df: df.iloc[::-1],  # desordenado
        lambda df: df.set_axis(df.index + pd.Timedelta(minutes=30)),  # desalineado a 1h
        lambda df: df.assign(close=df["close"].where(df.index != df.index[2], 0.0)),  # close == 0
        lambda df: df.assign(close=df["close"].where(df.index != df.index[2], -5.0)),  # close < 0
        lambda df: df.assign(volume=df["volume"].where(df.index != df.index[2], -1.0)),  # vol < 0
        lambda df: df.assign(close=df["close"].where(df.index != df.index[2], np.nan)),  # NaN
        lambda df: df.assign(volume=df["volume"].where(df.index != df.index[2], np.inf)),  # inf
        lambda df: df.assign(close="invalido"),  # no numérico
        lambda df: df.assign(volume=True),  # booleano
        lambda df: pd.concat([df, df[["close"]]], axis=1),  # columna duplicada
    ],
)
def test_precondiciones_invalidas_lanzan_value_error(mutar: object) -> None:
    """RF-2: cualquier violación estructural, temporal o de dominio lanza ValueError."""
    df_invalido = mutar(_generar_df_ficticio(n=30))  # type: ignore[operator]
    with pytest.raises(ValueError):
        construir_features_volatilidad(df_invalido)
