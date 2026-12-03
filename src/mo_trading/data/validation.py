from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, timedelta, tzinfo

import numpy as np
import pandas as pd

COLUMNAS_OHLCV: tuple[str, ...] = ("open", "high", "low", "close", "volume")
COLUMNAS_PRECIO: tuple[str, ...] = ("open", "high", "low", "close")

_PATRON_TIMEFRAME = re.compile(r"^([1-9]\d*)([mhd])$")
_UNIDADES_TIMEFRAME: dict[str, str] = {
    "m": "minutes",
    "h": "hours",
    "d": "days",
}


@dataclass(frozen=True)
class HuecoTemporal:
    """Representa un hueco temporal detectado entre dos velas consecutivas."""

    marca_anterior: pd.Timestamp
    marca_posterior: pd.Timestamp
    duracion: pd.Timedelta

    @property
    def duracion_horas(self) -> float:
        """Duración del hueco expresada en horas."""
        return self.duracion.total_seconds() / 3600.0


@dataclass(frozen=True)
class ResumenAdvertencias:
    """Agrupa las advertencias no bloqueantes de anomalías reales del mercado."""

    huecos: tuple[HuecoTemporal, ...] = ()
    duracion_max_hueco: pd.Timedelta | None = None
    velas_volumen_cero: int = 0
    nuevos_huecos_incrementales: tuple[HuecoTemporal, ...] = ()
    nuevas_velas_volumen_cero_incrementales: int = 0
    discrepancia_desde: str | None = None

    @property
    def total_huecos(self) -> int:
        return len(self.huecos)

    @property
    def total_nuevos_huecos_incrementales(self) -> int:
        return len(self.nuevos_huecos_incrementales)

    @property
    def tiene_advertencias(self) -> bool:
        return (
            self.total_huecos > 0
            or self.velas_volumen_cero > 0
            or self.discrepancia_desde is not None
        )


@dataclass(frozen=True)
class ResultadoValidacion:
    """Resultado determinístico de la compuerta de validación OHLCV."""

    aprobado: bool
    errores: tuple[str, ...] = ()
    advertencias: ResumenAdvertencias = field(default_factory=ResumenAdvertencias)


def _es_zona_utc(tz: tzinfo | None) -> bool:
    """Indica si una zona horaria corresponde explícitamente a UTC."""
    if tz is None:
        return False
    return tz == UTC or str(tz) in {"UTC", "Etc/UTC", "UTC+00:00"}


def _es_timestamp_utc(marca: pd.Timestamp) -> bool:
    """Indica si un Timestamp posee zona horaria explícita equivalente a UTC."""
    return not pd.isna(marca) and marca.tzinfo is not None and marca.utcoffset() == timedelta(0)


def _validar_intervalo_positivo(intervalo: pd.Timedelta) -> None:
    if pd.isna(intervalo) or intervalo <= pd.Timedelta(0):
        raise ValueError(f"El intervalo debe ser positivo (recibido: {intervalo!r}).")


def _validar_referencia_utc(referencia_utc: pd.Timestamp) -> pd.Timestamp:
    if not _es_timestamp_utc(referencia_utc):
        raise ValueError(
            "La referencia temporal debe tener zona horaria explícita UTC "
            f"(actual: {referencia_utc!r})."
        )
    return referencia_utc.tz_convert("UTC")


def parsear_intervalo(timeframe: str) -> pd.Timedelta:
    """Convierte un intervalo OHLCV configurado (p. ej. '1h') en una duración exacta."""
    coincidencia = _PATRON_TIMEFRAME.fullmatch(timeframe)
    if coincidencia is None:
        raise ValueError(
            f"Formato de timeframe inválido: {timeframe!r}. "
            "Se espera un entero positivo seguido de 'm', 'h' o 'd' (p. ej. '1h')."
        )
    cantidad = int(coincidencia.group(1))
    unidad = _UNIDADES_TIMEFRAME[coincidencia.group(2)]
    return pd.Timedelta(**{unidad: cantidad})


def parsear_y_validar_desde(
    desde: str,
    intervalo: pd.Timedelta,
    referencia_utc: pd.Timestamp,
) -> pd.Timestamp:
    """Valida que `desde` sea ISO 8601 en UTC y tenga al menos una vela cerrada disponible."""
    _validar_intervalo_positivo(intervalo)
    ref_utc = _validar_referencia_utc(referencia_utc)

    if not isinstance(desde, str) or not desde.strip():
        raise ValueError("La fecha inicial 'desde' no puede estar vacía.")

    try:
        marca_desde = pd.Timestamp(desde)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"La fecha inicial 'desde' tiene un formato inválido: {desde!r}.") from exc

    if pd.isna(marca_desde):
        raise ValueError(f"La fecha inicial 'desde' tiene un formato inválido: {desde!r}.")

    if marca_desde.tzinfo is None:
        raise ValueError(
            f"La fecha inicial 'desde' debe incluir zona horaria explícita UTC: {desde!r}."
        )

    if marca_desde.utcoffset() != timedelta(0):
        raise ValueError(
            f"La fecha inicial 'desde' debe estar en zona horaria UTC (recibido: {desde!r})."
        )

    desde_utc = marca_desde.tz_convert("UTC")
    if desde_utc + intervalo > ref_utc:
        raise ValueError(
            f"La fecha inicial 'desde' ({desde_utc.isoformat()}) es posterior al inicio de la "
            f"última vela cerrada disponible para la referencia UTC {ref_utc.isoformat()}."
        )

    return desde_utc


def filtrar_velas_cerradas(
    df: pd.DataFrame,
    intervalo: pd.Timedelta,
    referencia_utc: pd.Timestamp,
) -> pd.DataFrame:
    """Conserva únicamente las velas cerradas (`marca_temporal + intervalo <= referencia_utc`)."""
    _validar_intervalo_positivo(intervalo)
    ref_utc = _validar_referencia_utc(referencia_utc)

    if df.empty:
        return df.copy()

    if not isinstance(df.index, pd.DatetimeIndex) or df.index.tz is None:
        raise ValueError("El DataFrame debe tener un DatetimeIndex con zona horaria UTC.")

    mascara_cerradas = (df.index + intervalo) <= ref_utc
    return df.loc[mascara_cerradas].copy()


def combinar_historico_incremental(
    historico_local: pd.DataFrame,
    lote_nuevo: pd.DataFrame,
) -> tuple[pd.DataFrame, int]:
    """Combina histórico local con marcas estrictamente posteriores sin deduplicar el lote nuevo."""
    if historico_local.empty:
        copia_lote = lote_nuevo.copy()
        return copia_lote, len(copia_lote)

    if lote_nuevo.empty:
        return historico_local.copy(), 0

    ultima_marca_local = historico_local.index.max()
    velas_nuevas = lote_nuevo.loc[lote_nuevo.index > ultima_marca_local]
    if velas_nuevas.empty:
        return historico_local.copy(), 0

    combinado = pd.concat([historico_local, velas_nuevas], axis=0)
    return combinado, len(velas_nuevas)


def verificar_discrepancia_desde(
    df: pd.DataFrame,
    desde_utc: pd.Timestamp,
    intervalo: pd.Timedelta,
) -> str | None:
    """Emite una advertencia si el inicio del histórico local difiere de `desde` configurado."""
    _validar_intervalo_positivo(intervalo)
    if not _es_timestamp_utc(desde_utc):
        raise ValueError(
            f"La fecha 'desde_utc' debe estar explícitamente en UTC (actual: {desde_utc!r})."
        )

    if df.empty:
        return None

    primera_marca = pd.Timestamp(df.index.min()).tz_convert("UTC")
    desde_normalizado = desde_utc.tz_convert("UTC")

    if primera_marca == desde_normalizado:
        return None

    diferencia = abs(primera_marca - desde_normalizado)
    pasos = diferencia / intervalo

    if primera_marca > desde_normalizado:
        return (
            f"Discrepancia de fecha inicial: el histórico local comienza en "
            f"{primera_marca.isoformat()}, posterior a 'desde' configurado "
            f"({desde_normalizado.isoformat()}, diferencia de {diferencia} / {pasos:.1f} velas). "
            "Se actualiza solo hacia adelante sin backfill retroactivo."
        )

    return (
        f"Discrepancia de fecha inicial: el histórico local comienza en "
        f"{primera_marca.isoformat()}, anterior a 'desde' configurado "
        f"({desde_normalizado.isoformat()}, diferencia de {diferencia} / {pasos:.1f} velas). "
        "Se conservan los registros previos sin eliminarlos."
    )


def validar_estructura_y_dominio(df: pd.DataFrame) -> list[str]:
    """Evalúa todas las reglas bloqueantes de estructura y dominio OHLCV (RF-2)."""
    errores: list[str] = []

    if not isinstance(df.index, pd.DatetimeIndex):
        errores.append("El índice debe ser de tipo DatetimeIndex en UTC.")
    elif df.index.tz is None:
        errores.append("Las marcas temporales carecen de zona horaria explícita (se requiere UTC).")
    elif not _es_zona_utc(df.index.tz):
        errores.append(
            f"Las marcas temporales deben estar explícitamente en UTC (actual: {df.index.tz})."
        )
    elif bool(df.index.isna().any()):
        errores.append(f"Se detectaron {int(df.index.isna().sum())} marcas temporales nulas (NaT).")

    if bool(df.columns.duplicated().any()):
        errores.append("Existen nombres de columnas duplicados en el conjunto de datos.")

    columnas_actuales = set(df.columns)
    faltantes = [col for col in COLUMNAS_OHLCV if col not in columnas_actuales]
    extra = [str(col) for col in df.columns if col not in COLUMNAS_OHLCV]
    if faltantes:
        errores.append(f"Faltan columnas obligatorias OHLCV: {faltantes}.")
    if extra:
        errores.append(f"Existen columnas adicionales no permitidas: {extra}.")

    if len(df) < 1:
        errores.append("El conjunto de datos está vacío (se requiere al menos 1 vela).")
        return errores

    if faltantes or bool(df.columns.duplicated().any()):
        return errores

    no_numericas = [
        col
        for col in COLUMNAS_OHLCV
        if not pd.api.types.is_numeric_dtype(df[col]) or pd.api.types.is_bool_dtype(df[col])
    ]
    if no_numericas:
        errores.append(f"Columnas con tipo no numérico: {no_numericas}.")
        return errores

    datos_ohlcv = df[list(COLUMNAS_OHLCV)]
    nulos = int(datos_ohlcv.isna().sum().sum())
    if nulos > 0:
        errores.append(f"Se detectaron {nulos} valores nulos (NaN) en campos OHLCV.")

    valores_float = datos_ohlcv.to_numpy(dtype=np.float64)
    infinitos = int(np.isinf(valores_float).sum())
    if infinitos > 0:
        errores.append(f"Se detectaron {infinitos} valores infinitos en campos OHLCV.")

    precios = df[list(COLUMNAS_PRECIO)]
    precios_no_positivos = int((precios <= 0).sum().sum())
    if precios_no_positivos > 0:
        errores.append(f"Se detectaron {precios_no_positivos} precios menores o iguales a cero.")

    inconsistencias_ohlc = int(
        (
            (df["high"] < df[["open", "close", "low"]].max(axis=1))
            | (df["low"] > df[["open", "close", "high"]].min(axis=1))
        ).sum()
    )
    if inconsistencias_ohlc > 0:
        errores.append(f"Se detectaron {inconsistencias_ohlc} velas con inconsistencia OHLC.")

    volumen_negativo = int((df["volume"] < 0).sum())
    if volumen_negativo > 0:
        errores.append(
            f"Se detectaron {volumen_negativo} velas con volumen estrictamente negativo."
        )

    return errores


def validar_integridad_temporal(
    df: pd.DataFrame,
    intervalo: pd.Timedelta,
    referencia_utc: pd.Timestamp,
) -> list[str]:
    """Evalúa todas las reglas bloqueantes de integridad temporal (RF-3)."""
    _validar_intervalo_positivo(intervalo)
    ref_utc = _validar_referencia_utc(referencia_utc)

    if df.empty:
        return []

    if (
        not isinstance(df.index, pd.DatetimeIndex)
        or not _es_zona_utc(df.index.tz)
        or bool(df.index.isna().any())
    ):
        return [
            "No se puede verificar la integridad temporal: el índice debe ser un "
            "DatetimeIndex en UTC sin valores nulos."
        ]

    errores: list[str] = []

    duplicados = int(df.index.duplicated().sum())
    if duplicados > 0:
        errores.append(f"Se detectaron {duplicados} marcas temporales duplicadas.")

    if not df.index.is_monotonic_increasing:
        errores.append("Las marcas temporales no están en orden cronológico creciente.")

    intervalo_ns = int(intervalo.as_unit("ns").value)
    marcas_ns = df.index.as_unit("ns").asi8
    desalineadas = int((marcas_ns % intervalo_ns != 0).sum())
    if desalineadas > 0:
        errores.append(
            f"Se detectaron {desalineadas} marcas temporales desalineadas al intervalo {intervalo}."
        )

    abiertas_o_futuras = int(((df.index + intervalo) > ref_utc).sum())
    if abiertas_o_futuras > 0:
        errores.append(
            f"Se detectaron {abiertas_o_futuras} velas abiertas o futuras respecto a "
            f"{ref_utc.isoformat()}."
        )

    return errores
