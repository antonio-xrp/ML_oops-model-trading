from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import UTC, tzinfo

import numpy as np
import pandas as pd

from mo_trading.config import CONFIG, FeaturesConfig

_NS_POR_HORA = 3_600_000_000_000


def _es_zona_utc(tz: tzinfo | None) -> bool:
    return tz is not None and (tz == UTC or str(tz) in {"UTC", "Etc/UTC", "UTC+00:00"})


def validar_serie_horaria(
    df: pd.DataFrame,
    columnas_requeridas: Sequence[str] = ("close", "volume"),
) -> None:
    """Valida precondiciones temporales y numéricas de una serie horaria UTC sin mutarla."""
    if df.empty:
        raise ValueError("La serie de entrada no puede estar vacía.")

    faltantes = [col for col in columnas_requeridas if col not in df.columns]
    if faltantes:
        raise ValueError(f"Faltan columnas requeridas: {faltantes}.")

    if not isinstance(df.index, pd.DatetimeIndex) or not _es_zona_utc(df.index.tz):
        raise ValueError("El índice debe ser un DatetimeIndex explícito en UTC.")
    if df.index.isna().any():
        raise ValueError("El índice temporal contiene marcas nulas (NaT).")
    if df.index.has_duplicates:
        raise ValueError("El índice temporal contiene marcas duplicadas.")
    if not df.index.is_monotonic_increasing:
        raise ValueError("El índice temporal debe estar ordenado de forma estrictamente creciente.")

    # Normaliza a nanosegundos para ser inmune a diferencias us/ms/ns en pandas 3.1.
    ts_ns = df.index.as_unit("ns").asi8
    if np.any((ts_ns % _NS_POR_HORA) != 0):
        raise ValueError("Todas las marcas temporales deben estar alineadas a 1h en punto UTC.")

    for col in columnas_requeridas:
        serie = df[col]
        if isinstance(serie, pd.DataFrame):
            raise ValueError(f"La columna requerida '{col}' está duplicada.")
        if not pd.api.types.is_numeric_dtype(serie) or pd.api.types.is_bool_dtype(serie):
            raise ValueError(f"La columna '{col}' debe ser numérica.")
        valores = serie.to_numpy(dtype=np.float64, copy=False)
        if not np.isfinite(valores).all():
            raise ValueError(f"La columna '{col}' contiene valores nulos o infinitos.")
        if col == "close" and np.any(valores <= 0.0):
            raise ValueError("La columna 'close' debe contener solo precios estrictamente > 0.")
        if col == "volume" and np.any(valores < 0.0):
            raise ValueError("La columna 'volume' no puede contener valores negativos.")


def _retornos_log_en_malla(df: pd.DataFrame) -> tuple[pd.DatetimeIndex, pd.Series]:
    """Proyecta `close` en la malla regular 1h UTC y calcula log-retornos sin cruzar huecos."""
    malla = pd.date_range(df.index[0], df.index[-1], freq="1h")
    close_malla = df["close"].astype(np.float64).reindex(malla)
    ret_malla = np.log(close_malla).diff()
    ret_malla.name = "retorno_log"
    return malla, ret_malla


def calcular_retornos_log_horarios(df: pd.DataFrame) -> pd.Series:
    """Calcula log-retornos horarios causales (`NaN` al inicio y tras cualquier hueco > 1h)."""
    validar_serie_horaria(df, ("close",))
    _, ret_malla = _retornos_log_en_malla(df)
    return ret_malla.reindex(df.index)


def construir_features_volatilidad(
    df: pd.DataFrame,
    cfg: FeaturesConfig | None = None,
) -> tuple[pd.DataFrame, list[str]]:
    """Features causales estilo HAR-RV + volumen relativo sobre malla horaria real.

    Opera directamente sobre OHLCV (`close` y `volume`) sin depender de `labeling/`.
    """
    cfg_ef = CONFIG.features if cfg is None else cfg
    validar_serie_horaria(df, ("close", "volume"))

    malla, ret_malla = _retornos_log_en_malla(df)
    t0 = df.index[0]
    cobertura = cfg_ef.cobertura_minima
    f = pd.DataFrame(index=df.index)

    for nombre, ventana_h in cfg_ef.ventanas_volatilidad_horas.items():
        min_obs = max(2, math.ceil(ventana_h * cobertura))
        vol_malla = ret_malla.rolling(window=ventana_h, min_periods=min_obs).std(ddof=1)
        vol_malla.loc[malla < (t0 + pd.Timedelta(hours=ventana_h))] = np.nan
        f[nombre] = vol_malla.reindex(df.index)

    w_vol = cfg_ef.ventana_volumen_horas
    min_obs_vol = max(1, math.ceil(w_vol * cobertura))
    volumen_malla = df["volume"].astype(np.float64).reindex(malla)
    media_vol = volumen_malla.rolling(window=w_vol, min_periods=min_obs_vol).mean()
    media_vol.loc[malla < (t0 + pd.Timedelta(hours=w_vol - 1))] = np.nan
    media_vol = media_vol.where(media_vol > 0.0)
    f["vol_rel"] = (volumen_malla / media_vol).reindex(df.index)

    nombres = list(cfg_ef.nombres)
    return f[nombres], nombres
