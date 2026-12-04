from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import UTC, timedelta, tzinfo
from typing import Literal

import numpy as np
import pandas as pd

COLUMNAS_OHLCV: tuple[str, ...] = ("open", "high", "low", "close", "volume")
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
        return bool(self.huecos or self.velas_volumen_cero or self.discrepancia_desde)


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
        desde_utc = _asegurar_utc(pd.Timestamp(desde), "desde")
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Formato inválido para 'desde': {desde!r}.") from exc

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
        return lote_nuevo.copy(), len(lote_nuevo)
    if lote_nuevo.empty:
        return historico_local.copy(), 0

    nuevas = lote_nuevo.loc[lote_nuevo.index > historico_local.index.max()]
    if nuevas.empty:
        return historico_local.copy(), 0
    return pd.concat([historico_local, nuevas], axis=0), len(nuevas)


def detectar_anomalias_mercado(
    df: pd.DataFrame,
    max_gap_horas: int,
    marca_corte_incremental: pd.Timestamp | None = None,
    discrepancia_desde: str | None = None,
) -> ResumenAdvertencias:
    """Detecta huecos `> max_gap_horas` y velas con `volume == 0` sin modificar el DataFrame."""
    huecos: tuple[HuecoTemporal, ...] = ()
    if len(df) >= 2:
        posiciones = np.flatnonzero(
            (df.index.to_series().diff() > pd.Timedelta(hours=max_gap_horas)).to_numpy()
        )
        huecos = tuple(
            HuecoTemporal(
                marca_anterior=(ant := pd.Timestamp(df.index[pos - 1])),
                marca_posterior=(post := pd.Timestamp(df.index[pos])),
                duracion=pd.Timedelta(post - ant),
            )
            for pos in posiciones
        )

    vol_cero = int((df["volume"] == 0).sum()) if "volume" in df.columns else 0
    nuevos_huecos: tuple[HuecoTemporal, ...] = ()
    nuevas_vol_cero = 0
    if marca_corte_incremental is not None:
        corte = _asegurar_utc(marca_corte_incremental, "marca_corte_incremental")
        # Incluye saltos dentro del lote nuevo y un posible hueco justo en la unión.
        nuevos_huecos = tuple(h for h in huecos if h.marca_posterior > corte)
        if "volume" in df.columns:
            nuevas_vol_cero = int(((df.index > corte) & (df["volume"] == 0)).sum())

    return ResumenAdvertencias(
        huecos=huecos,
        duracion_max_hueco=max((h.duracion for h in huecos), default=None),
        velas_volumen_cero=vol_cero,
        nuevos_huecos_incrementales=nuevos_huecos,
        nuevas_velas_volumen_cero_incrementales=nuevas_vol_cero,
        discrepancia_desde=discrepancia_desde,
    )


def _validar_indice(df: pd.DataFrame) -> tuple[bool, list[str]]:
    if not isinstance(df.index, pd.DatetimeIndex):
        return False, ["El índice debe ser un DatetimeIndex en UTC."]
    if not _es_zona_utc(df.index.tz):
        return False, [
            f"Las marcas temporales deben estar en UTC explícito (actual: {df.index.tz})."
        ]
    if (nats := int(df.index.isna().sum())) > 0:
        return False, [f"Se detectaron {nats} marcas temporales nulas (NaT)."]
    return True, []


def _validar_dominio_numerico(df: pd.DataFrame) -> tuple[bool, list[str]]:
    no_num = [
        c
        for c in COLUMNAS_OHLCV
        if not pd.api.types.is_numeric_dtype(df[c]) or pd.api.types.is_bool_dtype(df[c])
    ]
    if no_num:
        return False, [f"Columnas con tipo no numérico: {no_num}."]

    vals = df[list(COLUMNAS_OHLCV)].to_numpy(dtype=np.float64)
    op, hi, lo, cl, vol = vals.T
    errores: list[str] = []
    if (nulos := int(np.isnan(vals).sum())) > 0:
        errores.append(f"Se detectaron {nulos} valores nulos (NaN) en campos OHLCV.")
    if (infs := int(np.isinf(vals).sum())) > 0:
        errores.append(f"Se detectaron {infs} valores infinitos en campos OHLCV.")
    if (no_pos := int((vals[:, :4] <= 0).sum())) > 0:
        errores.append(f"Se detectaron {no_pos} precios menores o iguales a cero.")
    inconsist = int(
        (
            (hi < np.maximum(np.maximum(op, cl), lo)) | (lo > np.minimum(np.minimum(op, cl), hi))
        ).sum()
    )
    if inconsist > 0:
        errores.append(f"Se detectaron {inconsist} velas con inconsistencia OHLC.")
    if (vol_neg := int((vol < 0).sum())) > 0:
        errores.append(f"Se detectaron {vol_neg} velas con volumen negativo.")
    return True, errores


def _validar_temporal(
    index: pd.DatetimeIndex, intervalo: pd.Timedelta, ref_utc: pd.Timestamp
) -> list[str]:
    errores: list[str] = []
    if (dups := int(index.duplicated().sum())) > 0:
        errores.append(f"Se detectaron {dups} marcas temporales duplicadas.")
    if not index.is_monotonic_increasing:
        errores.append("Las marcas temporales no están en orden cronológico creciente.")
    # pandas 3.1 carga Parquet en `us`; normalizar a `ns` garantiza alineación exacta.
    if (
        desal := int((index.as_unit("ns").asi8 % int(intervalo.as_unit("ns").value) != 0).sum())
    ) > 0:
        errores.append(f"Se detectaron {desal} marcas desalineadas al intervalo {intervalo}.")
    if (abiertas := int(((index + intervalo) > ref_utc).sum())) > 0:
        errores.append(
            f"Se detectaron {abiertas} velas abiertas o futuras respecto a {ref_utc.isoformat()}."
        )
    return errores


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
    indice_ok, errores = _validar_indice(df)

    cols_dup = bool(df.columns.duplicated().any())
    faltantes = [c for c in COLUMNAS_OHLCV if c not in df.columns]
    extra = [str(c) for c in df.columns if c not in COLUMNAS_OHLCV]
    if cols_dup:
        errores.append("Existen nombres de columnas duplicados.")
    if faltantes:
        errores.append(f"Faltan columnas OHLCV obligatorias: {faltantes}.")
    if extra:
        errores.append(f"Existen columnas adicionales no permitidas: {extra}.")

    if len(df) < 1:
        errores.append("El conjunto de datos está vacío (se requiere al menos 1 vela).")
        return ResultadoValidacion(aprobado=False, errores=tuple(errores))

    dominio_ok = False
    if not faltantes and not cols_dup:
        dominio_ok, err_dom = _validar_dominio_numerico(df)
        errores.extend(err_dom)
    if indice_ok:
        errores.extend(_validar_temporal(df.index, intervalo, ref_utc))  # type: ignore[arg-type]

    advertencias = ResumenAdvertencias()
    if indice_ok and dominio_ok:
        discrepancia = None
        if desde_utc is not None:
            desde_norm = _asegurar_utc(desde_utc, "desde_utc")
            inicio = pd.Timestamp(df.index.min()).tz_convert("UTC")
            if inicio != desde_norm:
                rel = "posterior" if inicio > desde_norm else "anterior"
                discrepancia = (
                    f"Inicio local ({inicio.isoformat()}) {rel} a 'desde' "
                    f"({desde_norm.isoformat()})."
                )
        advertencias = detectar_anomalias_mercado(
            df, max_gap_horas, marca_corte_incremental, discrepancia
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
    """Formatea un resumen conciso y reproducible para la salida del operador (RF-7)."""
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
        inc = (
            f", nuevos_inc=(huecos={adv.total_nuevos_huecos_incrementales}, "
            f"vol0={adv.nuevas_velas_volumen_cero_incrementales})"
            if adv.nuevos_huecos_incrementales or adv.nuevas_velas_volumen_cero_incrementales
            else ""
        )
        lineas.append(
            f"  Advertencias: huecos={adv.total_huecos}, "
            f"max_hueco={adv.duracion_max_hueco or '0h'}, "
            f"volume_cero={adv.velas_volumen_cero}{inc}"
        )
        if adv.discrepancia_desde:
            lineas.append(f"    - {adv.discrepancia_desde}")
        muestra = (
            adv.nuevos_huecos_incrementales
            or tuple(sorted(adv.huecos, key=lambda h: h.duracion, reverse=True))
        )[:max_huecos_mostrados]
        lineas.extend(
            f"    - hueco {h.marca_anterior.isoformat()} -> "
            f"{h.marca_posterior.isoformat()} ({h.duracion})"
            for h in muestra
        )
        if adv.total_huecos > len(muestra):
            lineas.append(f"    - ... ({adv.total_huecos - len(muestra)} huecos adicionales)")

    return "\n".join(lineas)
