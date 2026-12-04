from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import UTC, timedelta, tzinfo
from typing import Literal

import numpy as np
import pandas as pd

COLUMNAS_OHLCV: tuple[str, ...] = ("open", "high", "low", "close", "volume")
COLUMNAS_PRECIO: tuple[str, ...] = ("open", "high", "low", "close")
EstadoIngesta = Literal["aprobado", "sin_cambios", "rechazado"]

_PATRON_TIMEFRAME = re.compile(r"^([1-9]\d*)([mhd])$")
_UNIDADES_TIMEFRAME: dict[str, str] = {"m": "minutes", "h": "hours", "d": "days"}


@dataclass(frozen=True)
class HuecoTemporal:
    """Hueco temporal entre dos velas consecutivas mayor al umbral normal."""

    marca_anterior: pd.Timestamp
    marca_posterior: pd.Timestamp
    duracion: pd.Timedelta

    @property
    def duracion_horas(self) -> float:
        return self.duracion.total_seconds() / 3600.0


@dataclass(frozen=True)
class ResumenAdvertencias:
    """Advertencias no bloqueantes sobre anomalías reales del mercado."""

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


@dataclass(frozen=True)
class ResultadoIngesta:
    """Resultado observable de una ejecución completa de ingesta validada."""

    estado: EstadoIngesta
    exchange_id: str
    symbol: str
    timeframe: str
    desde: str
    total_velas: int = 0
    velas_nuevas: int = 0
    rango_inicio: pd.Timestamp | None = None
    rango_fin: pd.Timestamp | None = None
    huella_sha256: str | None = None
    errores: tuple[str, ...] = ()
    advertencias: ResumenAdvertencias = field(default_factory=ResumenAdvertencias)


def _es_zona_utc(tz: tzinfo | None) -> bool:
    return tz is not None and (tz == UTC or str(tz) in {"UTC", "Etc/UTC", "UTC+00:00"})


def _asegurar_utc(marca: pd.Timestamp, nombre: str) -> pd.Timestamp:
    if pd.isna(marca) or marca.tzinfo is None or marca.utcoffset() != timedelta(0):
        raise ValueError(f"'{nombre}' debe estar explícitamente en UTC (recibido: {marca!r}).")
    return marca.tz_convert("UTC")


def parsear_intervalo(timeframe: str) -> pd.Timedelta:
    """Convierte un timeframe configurado (p. ej. '1h') en una duración exacta."""
    match = _PATRON_TIMEFRAME.fullmatch(timeframe)
    if match is None:
        raise ValueError(f"Formato de timeframe inválido: {timeframe!r} (ej. '1h').")
    return pd.Timedelta(**{_UNIDADES_TIMEFRAME[match.group(2)]: int(match.group(1))})


def parsear_y_validar_desde(
    desde: str, intervalo: pd.Timedelta, referencia_utc: pd.Timestamp
) -> pd.Timestamp:
    """Valida que `desde` sea ISO 8601 en UTC y tenga al menos una vela cerrada disponible."""
    ref_utc = _asegurar_utc(referencia_utc, "referencia_utc")
    if not isinstance(desde, str) or not desde.strip():
        raise ValueError("La fecha inicial 'desde' no puede estar vacía.")
    try:
        marca = pd.Timestamp(desde)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Formato inválido para 'desde': {desde!r}.") from exc

    desde_utc = _asegurar_utc(marca, "desde")
    if desde_utc + intervalo > ref_utc:
        raise ValueError(
            f"'desde' ({desde_utc.isoformat()}) es posterior al inicio de la última vela cerrada "
            f"para la referencia {ref_utc.isoformat()}."
        )
    return desde_utc


def filtrar_velas_cerradas(
    df: pd.DataFrame, intervalo: pd.Timedelta, referencia_utc: pd.Timestamp
) -> pd.DataFrame:
    """Conserva únicamente velas cerradas (`marca + intervalo <= referencia_utc`)."""
    ref_utc = _asegurar_utc(referencia_utc, "referencia_utc")
    if df.empty:
        return df.copy()
    if not isinstance(df.index, pd.DatetimeIndex) or not _es_zona_utc(df.index.tz):
        raise ValueError("El DataFrame debe tener DatetimeIndex explícito en UTC.")
    return df.loc[(df.index + intervalo) <= ref_utc].copy()


def combinar_historico_incremental(
    historico_local: pd.DataFrame, lote_nuevo: pd.DataFrame
) -> tuple[pd.DataFrame, int]:
    """Agrega solo marcas estrictamente posteriores sin sobrescribir ni deduplicar el lote nuevo."""
    if historico_local.empty:
        copia = lote_nuevo.copy()
        return copia, len(copia)
    if lote_nuevo.empty:
        return historico_local.copy(), 0

    nuevas = lote_nuevo.loc[lote_nuevo.index > historico_local.index.max()]
    if nuevas.empty:
        return historico_local.copy(), 0
    return pd.concat([historico_local, nuevas], axis=0), len(nuevas)


def verificar_discrepancia_desde(df: pd.DataFrame, desde_utc: pd.Timestamp) -> str | None:
    """Advierte si el inicio del histórico difiere de `desde` sin alterar registros."""
    if df.empty:
        return None
    desde_norm = _asegurar_utc(desde_utc, "desde_utc")
    inicio = pd.Timestamp(df.index.min()).tz_convert("UTC")
    if inicio == desde_norm:
        return None
    relacion = "posterior" if inicio > desde_norm else "anterior"
    return (
        f"Inicio local ({inicio.isoformat()}) {relacion} a 'desde' configurado "
        f"({desde_norm.isoformat()}); se conserva la historia y se actualiza solo hacia adelante."
    )


def detectar_anomalias_mercado(
    df: pd.DataFrame,
    max_gap_horas: int,
    marca_corte_incremental: pd.Timestamp | None = None,
    discrepancia_desde: str | None = None,
) -> ResumenAdvertencias:
    """Detecta huecos `> max_gap_horas` y velas con `volume == 0` sin modificar el DataFrame."""
    vol_cero = int((df["volume"] == 0).sum()) if "volume" in df.columns else 0
    huecos: tuple[HuecoTemporal, ...] = ()
    duracion_max: pd.Timedelta | None = None

    if len(df) >= 2:
        umbral = pd.Timedelta(hours=max_gap_horas)
        diffs = df.index.to_series().diff()
        posiciones = np.flatnonzero((diffs > umbral).to_numpy())
        huecos = tuple(
            HuecoTemporal(
                marca_anterior=pd.Timestamp(df.index[pos - 1]),
                marca_posterior=pd.Timestamp(df.index[pos]),
                duracion=pd.Timedelta(df.index[pos] - df.index[pos - 1]),
            )
            for pos in posiciones
        )
        if huecos:
            duracion_max = max(h.duracion for h in huecos)

    nuevos_huecos: tuple[HuecoTemporal, ...] = ()
    nuevas_vol_cero = 0
    if marca_corte_incremental is not None:
        corte = _asegurar_utc(marca_corte_incremental, "marca_corte_incremental")
        # Incluye huecos dentro del lote nuevo y un posible salto en la unión con el corte previo.
        nuevos_huecos = tuple(h for h in huecos if h.marca_posterior > corte)
        if "volume" in df.columns:
            nuevas_vol_cero = int(((df.index > corte) & (df["volume"] == 0)).sum())

    return ResumenAdvertencias(
        huecos=huecos,
        duracion_max_hueco=duracion_max,
        velas_volumen_cero=vol_cero,
        nuevos_huecos_incrementales=nuevos_huecos,
        nuevas_velas_volumen_cero_incrementales=nuevas_vol_cero,
        discrepancia_desde=discrepancia_desde,
    )


def validar_ohlcv(
    df: pd.DataFrame,
    intervalo: pd.Timedelta,
    max_gap_horas: int,
    referencia_utc: pd.Timestamp,
    marca_corte_incremental: pd.Timestamp | None = None,
    desde_utc: pd.Timestamp | None = None,
) -> ResultadoValidacion:
    """Evalúa de forma acumulada las reglas RF-4/RF-5 y reporta anomalías RF-6 sin mutar `df`."""
    ref_utc = _asegurar_utc(referencia_utc, "referencia_utc")
    errores: list[str] = []

    indice_valido = (
        isinstance(df.index, pd.DatetimeIndex)
        and _es_zona_utc(df.index.tz)
        and not bool(df.index.isna().any())
    )
    if not isinstance(df.index, pd.DatetimeIndex):
        errores.append("El índice debe ser un DatetimeIndex en UTC.")
    elif df.index.tz is None or not _es_zona_utc(df.index.tz):
        errores.append(
            f"Las marcas temporales deben estar en UTC explícito (actual: {df.index.tz})."
        )
    elif bool(df.index.isna().any()):
        errores.append(f"Se detectaron {int(df.index.isna().sum())} marcas temporales nulas (NaT).")

    cols_duplicadas = bool(df.columns.duplicated().any())
    if cols_duplicadas:
        errores.append("Existen nombres de columnas duplicados.")
    faltantes = [c for c in COLUMNAS_OHLCV if c not in df.columns]
    extra = [str(c) for c in df.columns if c not in COLUMNAS_OHLCV]
    if faltantes:
        errores.append(f"Faltan columnas OHLCV obligatorias: {faltantes}.")
    if extra:
        errores.append(f"Existen columnas adicionales no permitidas: {extra}.")

    if len(df) < 1:
        errores.append("El conjunto de datos está vacío (se requiere al menos 1 vela).")
        return ResultadoValidacion(aprobado=False, errores=tuple(errores))

    # Dominio numérico OHLCV (RF-4)
    esquema_base_ok = not faltantes and not cols_duplicadas
    if esquema_base_ok:
        no_num = [
            c
            for c in COLUMNAS_OHLCV
            if not pd.api.types.is_numeric_dtype(df[c]) or pd.api.types.is_bool_dtype(df[c])
        ]
        if no_num:
            errores.append(f"Columnas con tipo no numérico: {no_num}.")
            esquema_base_ok = False
        else:
            ohlcv = df[list(COLUMNAS_OHLCV)]
            if (nulos := int(ohlcv.isna().sum().sum())) > 0:
                errores.append(f"Se detectaron {nulos} valores nulos (NaN) en campos OHLCV.")
            if (infs := int(np.isinf(ohlcv.to_numpy(dtype=np.float64)).sum())) > 0:
                errores.append(f"Se detectaron {infs} valores infinitos en campos OHLCV.")
            if (no_pos := int((df[list(COLUMNAS_PRECIO)] <= 0).sum().sum())) > 0:
                errores.append(f"Se detectaron {no_pos} precios menores o iguales a cero.")
            inconsistentes = int(
                (
                    (df["high"] < df[["open", "close", "low"]].max(axis=1))
                    | (df["low"] > df[["open", "close", "high"]].min(axis=1))
                ).sum()
            )
            if inconsistentes > 0:
                errores.append(f"Se detectaron {inconsistentes} velas con inconsistencia OHLC.")
            if (vol_neg := int((df["volume"] < 0).sum())) > 0:
                errores.append(f"Se detectaron {vol_neg} velas con volumen negativo.")

    # Integridad temporal (RF-5, defensa en profundidad)
    if indice_valido:
        if (dups := int(df.index.duplicated().sum())) > 0:
            errores.append(f"Se detectaron {dups} marcas temporales duplicadas.")
        if not df.index.is_monotonic_increasing:
            errores.append("Las marcas temporales no están en orden cronológico creciente.")
        intervalo_ns = int(intervalo.as_unit("ns").value)
        # pandas 3.1 carga Parquet en `us`; normalizar a `ns` garantiza alineación exacta.
        if (desal := int((df.index.as_unit("ns").asi8 % intervalo_ns != 0).sum())) > 0:
            errores.append(f"Se detectaron {desal} marcas desalineadas al intervalo {intervalo}.")
        if (abiertas := int(((df.index + intervalo) > ref_utc).sum())) > 0:
            errores.append(
                f"Se detectaron {abiertas} velas abiertas o futuras respecto a "
                f"{ref_utc.isoformat()}."
            )

    advertencias = ResumenAdvertencias()
    if indice_valido and esquema_base_ok:
        discrepancia = (
            verificar_discrepancia_desde(df, desde_utc) if desde_utc is not None else None
        )
        advertencias = detectar_anomalias_mercado(
            df,
            max_gap_horas=max_gap_horas,
            marca_corte_incremental=marca_corte_incremental,
            discrepancia_desde=discrepancia,
        )

    return ResultadoValidacion(
        aprobado=not errores, errores=tuple(errores), advertencias=advertencias
    )


def calcular_huella_dataset(df: pd.DataFrame) -> str:
    """Calcula huella SHA-256 canónica independiente de unidad (us/ms/ns) o columnas."""
    hasher = hashlib.sha256()
    hasher.update(df.index.tz_convert("UTC").as_unit("ns").asi8.tobytes())
    valores = np.ascontiguousarray(df[list(COLUMNAS_OHLCV)].to_numpy(dtype=np.float64)) + 0.0
    hasher.update(valores.tobytes())
    return hasher.hexdigest()


def formatear_resumen_ingesta(resultado: ResultadoIngesta, max_huecos_mostrados: int = 5) -> str:
    """Formatea un resumen claro y reproducible para la salida del operador (RF-7)."""
    lineas = [
        f"Ingesta OHLCV — estado: {resultado.estado}",
        f"  Parámetros:   {resultado.exchange_id} | {resultado.symbol} "
        f"({resultado.timeframe}) | desde {resultado.desde}",
    ]
    if resultado.total_velas > 0:
        rango = (
            f"{resultado.rango_inicio.isoformat()} -> {resultado.rango_fin.isoformat()}"
            if resultado.rango_inicio is not None and resultado.rango_fin is not None
            else "N/A"
        )
        lineas.append(
            f"  Datos:        {resultado.total_velas:,} velas "
            f"(+{resultado.velas_nuevas:,} nuevas) | {rango}"
        )
    if resultado.estado in {"aprobado", "sin_cambios"} and resultado.huella_sha256:
        lineas.append(f"  SHA-256:      {resultado.huella_sha256}")

    if resultado.errores:
        lineas.append(f"  Errores ({len(resultado.errores)}):")
        lineas.extend(f"    - {err}" for err in resultado.errores)

    adv = resultado.advertencias
    if adv.tiene_advertencias:
        partes = [
            f"huecos={adv.total_huecos}",
            f"max_hueco={adv.duracion_max_hueco or '0h'}",
            f"volume_cero={adv.velas_volumen_cero}",
        ]
        if (
            adv.total_nuevos_huecos_incrementales > 0
            or adv.nuevas_velas_volumen_cero_incrementales > 0
        ):
            partes.append(
                f"nuevos_incrementales=(huecos={adv.total_nuevos_huecos_incrementales}, "
                f"volume_cero={adv.nuevas_velas_volumen_cero_incrementales})"
            )
        lineas.append(f"  Advertencias: {', '.join(partes)}")
        if adv.discrepancia_desde:
            lineas.append(f"    - {adv.discrepancia_desde}")
        muestra = (
            adv.nuevos_huecos_incrementales
            if adv.nuevos_huecos_incrementales
            else tuple(sorted(adv.huecos, key=lambda h: h.duracion, reverse=True))
        )[:max_huecos_mostrados]
        for h in muestra:
            lineas.append(
                f"    - hueco {h.marca_anterior.isoformat()} -> "
                f"{h.marca_posterior.isoformat()} ({h.duracion})"
            )
        if adv.total_huecos > len(muestra):
            lineas.append(f"    - ... ({adv.total_huecos - len(muestra)} huecos adicionales)")

    return "\n".join(lineas)
