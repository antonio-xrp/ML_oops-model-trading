from __future__ import annotations

import os
import tempfile
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Protocol

import ccxt
import pandas as pd

from mo_trading.config import Config
from mo_trading.data.validation import (
    COLUMNAS_OHLCV,
    ResultadoIngesta,
    calcular_huella_dataset,
    combinar_historico_incremental,
    filtrar_velas_cerradas,
    parsear_intervalo,
    parsear_y_validar_desde,
    validar_ohlcv,
)


class ClienteExchange(Protocol):
    """Interfaz mínima compatible con `ccxt.Exchange` para inyección en pruebas sin red."""

    has: Mapping[str, object]

    def parse8601(self, timestamp: str) -> int | None: ...

    def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str = "1m",
        since: int | None = None,
        limit: int | None = None,
    ) -> list[list[float]]: ...


def cargar_historico_local(ruta: Path) -> pd.DataFrame | None:
    """Carga el Parquet local si existe; lanza `OSError` ante archivos corruptos o ilegibles."""
    if not ruta.exists():
        return None
    try:
        return pd.read_parquet(ruta)
    except Exception as exc:
        raise OSError(f"Histórico local corrupto o ilegible en {ruta}: {exc}") from exc


def guardar_parquet_atomico(df: pd.DataFrame, ruta: Path) -> None:
    """Crea el directorio destino si falta y escribe el Parquet mediante reemplazo atómico."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fd, nombre_tmp = tempfile.mkstemp(
        dir=ruta.parent, prefix=f".{ruta.stem}_", suffix=".tmp.parquet"
    )
    os.close(fd)
    ruta_tmp = Path(nombre_tmp)
    try:
        df.to_parquet(ruta_tmp)
        os.replace(ruta_tmp, ruta)
    except Exception:
        ruta_tmp.unlink(missing_ok=True)
        raise


def _crear_cliente_exchange(exchange_id: str) -> ClienteExchange:
    clase = getattr(ccxt, exchange_id, None)
    if not isinstance(clase, type) or not issubclass(clase, ccxt.Exchange):
        raise ValueError(f"Exchange no soportado en ccxt: {exchange_id!r}.")
    return clase({"enableRateLimit": True})


def _validar_capacidades_exchange(
    exchange: ClienteExchange, exchange_id: str, timeframe: str
) -> None:
    if not exchange.has.get("fetchOHLCV"):
        raise ccxt.NotSupported(f"El exchange {exchange_id!r} no soporta fetchOHLCV.")
    timeframes = getattr(exchange, "timeframes", None)
    if isinstance(timeframes, Mapping) and timeframes and timeframe not in timeframes:
        raise ccxt.NotSupported(
            f"El exchange {exchange_id!r} no soporta el timeframe {timeframe!r}."
        )


def _solicitar_lote_con_reintentos(
    exchange: ClienteExchange,
    symbol: str,
    timeframe: str,
    since_ms: int,
    limite: int,
    max_reintentos: int,
    backoff_base_segundos: float,
    sleep_fn: Callable[[float], None],
) -> list[list[float]]:
    for intento in range(max_reintentos + 1):
        try:
            return exchange.fetch_ohlcv(symbol, timeframe, since=since_ms, limit=limite)
        except ccxt.NetworkError:
            if intento == max_reintentos:
                raise
            sleep_fn(backoff_base_segundos * (2**intento))
        except ccxt.ExchangeError:
            raise
    return []  # pragma: no cover


def _dataframe_ohlcv_vacio() -> pd.DataFrame:
    return pd.DataFrame(
        {col: pd.Series(dtype="float64") for col in COLUMNAS_OHLCV},
        index=pd.DatetimeIndex([], tz="UTC", name="datetime"),
    )


def descargar_ohlcv(
    exchange_id: str,
    symbol: str,
    timeframe: str,
    desde: str,
    limite_por_request: int = 1000,
    max_reintentos: int = 3,
    backoff_base_segundos: float = 1.0,
    referencia_utc: pd.Timestamp | None = None,
    cliente_exchange: ClienteExchange | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> pd.DataFrame:
    """Descarga velas cerradas paginadas desde un exchange vía ccxt (todo-o-nada).

    No deduplica marcas repetidas dentro del lote descargado para que la compuerta
    de validación (RF-5) las detecte y rechace explícitamente.
    """
    ref_utc = (referencia_utc or pd.Timestamp.now(tz="UTC")).tz_convert("UTC")
    intervalo = parsear_intervalo(timeframe)
    intervalo_ms = int(intervalo.total_seconds() * 1000)
    ref_ms = int(ref_utc.as_unit("ns").value // 1_000_000)

    exchange = (
        cliente_exchange if cliente_exchange is not None else _crear_cliente_exchange(exchange_id)
    )
    _validar_capacidades_exchange(exchange, exchange_id, timeframe)

    since_ms = exchange.parse8601(desde)
    if since_ms is None:
        raise ValueError(f"La fuente no pudo interpretar la fecha inicial 'desde': {desde!r}.")

    filas: list[list[float]] = []
    # Solo tiene sentido consultar mientras pueda existir al menos una vela cerrada >= since_ms.
    while since_ms + intervalo_ms <= ref_ms:
        lote = _solicitar_lote_con_reintentos(
            exchange=exchange,
            symbol=symbol,
            timeframe=timeframe,
            since_ms=since_ms,
            limite=limite_por_request,
            max_reintentos=max_reintentos,
            backoff_base_segundos=backoff_base_segundos,
            sleep_fn=sleep_fn,
        )
        if not lote:
            break
        filas.extend(lote)
        # Patrón ccxt v4.5.91: avanzar 1 ms tras la última vela y exigir progreso estricto.
        nuevo_since = int(lote[-1][0]) + 1
        if nuevo_since <= since_ms:
            raise RuntimeError(
                f"Paginación estancada en {exchange_id} ({symbol} {timeframe}): "
                f"cursor {nuevo_since} <= {since_ms}."
            )
        since_ms = nuevo_since

    if not filas:
        return _dataframe_ohlcv_vacio()

    columnas = ["datetime", *COLUMNAS_OHLCV]
    df = pd.DataFrame(filas, columns=columnas)
    df["datetime"] = pd.to_datetime(df["datetime"], unit="ms", utc=True)
    df = df.set_index("datetime").astype("float64")
    return filtrar_velas_cerradas(df, intervalo, ref_utc)


def ejecutar_ingesta_validada(
    cfg: Config,
    referencia_utc: pd.Timestamp | None = None,
    cliente_exchange: ClienteExchange | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> ResultadoIngesta:
    """Orquesta ingesta inicial/incremental, validación OHLCV y persistencia atómica."""
    dcfg = cfg.data
    ref_utc = (referencia_utc or pd.Timestamp.now(tz="UTC")).tz_convert("UTC")

    def _rechazado(errores: tuple[str, ...], total: int = 0, nuevas: int = 0) -> ResultadoIngesta:
        return ResultadoIngesta(
            estado="rechazado",
            exchange_id=dcfg.exchange_id,
            symbol=dcfg.symbol,
            timeframe=dcfg.timeframe,
            desde=dcfg.desde,
            total_velas=total,
            velas_nuevas=nuevas,
            errores=errores,
        )

    try:
        intervalo = parsear_intervalo(dcfg.timeframe)
        desde_utc = parsear_y_validar_desde(dcfg.desde, intervalo, ref_utc)
    except ValueError as exc:
        return _rechazado((str(exc),))

    try:
        historico_local = cargar_historico_local(dcfg.raw_path_abs)
    except OSError as exc:
        return _rechazado((str(exc),))

    ultima_marca_local: pd.Timestamp | None = None
    val_local = None
    if historico_local is not None:
        val_local = validar_ohlcv(
            historico_local,
            intervalo=intervalo,
            max_gap_horas=dcfg.max_gap_horas,
            referencia_utc=ref_utc,
            desde_utc=desde_utc,
        )
        if not val_local.aprobado:
            return _rechazado(val_local.errores, total=len(historico_local))
        ultima_marca_local = pd.Timestamp(historico_local.index.max()).tz_convert("UTC")
        desde_consulta = (ultima_marca_local + intervalo).isoformat().replace("+00:00", "Z")
    else:
        desde_consulta = desde_utc.isoformat().replace("+00:00", "Z")

    try:
        lote_nuevo = descargar_ohlcv(
            exchange_id=dcfg.exchange_id,
            symbol=dcfg.symbol,
            timeframe=dcfg.timeframe,
            desde=desde_consulta,
            limite_por_request=dcfg.limite_por_request,
            max_reintentos=dcfg.max_reintentos,
            backoff_base_segundos=dcfg.backoff_base_segundos,
            referencia_utc=ref_utc,
            cliente_exchange=cliente_exchange,
            sleep_fn=sleep_fn,
        )
    except (ValueError, RuntimeError, ccxt.BaseError) as exc:
        total_prev = len(historico_local) if historico_local is not None else 0
        return _rechazado((str(exc),), total=total_prev)

    if historico_local is None:
        if lote_nuevo.empty:
            return _rechazado(("La descarga inicial no devolvió velas cerradas.",))
        combinado, velas_nuevas = lote_nuevo, len(lote_nuevo)
    else:
        combinado, velas_nuevas = combinar_historico_incremental(historico_local, lote_nuevo)
        if velas_nuevas == 0:
            assert val_local is not None
            return ResultadoIngesta(
                estado="sin_cambios",
                exchange_id=dcfg.exchange_id,
                symbol=dcfg.symbol,
                timeframe=dcfg.timeframe,
                desde=dcfg.desde,
                total_velas=len(historico_local),
                velas_nuevas=0,
                rango_inicio=pd.Timestamp(historico_local.index.min()).tz_convert("UTC"),
                rango_fin=pd.Timestamp(historico_local.index.max()).tz_convert("UTC"),
                huella_sha256=calcular_huella_dataset(historico_local),
                advertencias=val_local.advertencias,
            )

    val_final = validar_ohlcv(
        combinado,
        intervalo=intervalo,
        max_gap_horas=dcfg.max_gap_horas,
        referencia_utc=ref_utc,
        marca_corte_incremental=ultima_marca_local,
        desde_utc=desde_utc,
    )
    if not val_final.aprobado:
        return ResultadoIngesta(
            estado="rechazado",
            exchange_id=dcfg.exchange_id,
            symbol=dcfg.symbol,
            timeframe=dcfg.timeframe,
            desde=dcfg.desde,
            total_velas=len(combinado),
            velas_nuevas=velas_nuevas,
            errores=val_final.errores,
            advertencias=val_final.advertencias,
        )

    try:
        guardar_parquet_atomico(combinado, dcfg.raw_path_abs)
    except OSError as exc:
        return _rechazado((f"Error de E/S al persistir el histórico: {exc}",), total=len(combinado))

    return ResultadoIngesta(
        estado="aprobado",
        exchange_id=dcfg.exchange_id,
        symbol=dcfg.symbol,
        timeframe=dcfg.timeframe,
        desde=dcfg.desde,
        total_velas=len(combinado),
        velas_nuevas=velas_nuevas,
        rango_inicio=pd.Timestamp(combinado.index.min()).tz_convert("UTC"),
        rango_fin=pd.Timestamp(combinado.index.max()).tz_convert("UTC"),
        huella_sha256=calcular_huella_dataset(combinado),
        advertencias=val_final.advertencias,
    )
