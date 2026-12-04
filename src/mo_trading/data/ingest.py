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
    EstadoIngesta,
    ResultadoIngesta,
    ResumenAdvertencias,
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


def _ts_a_ms(ts: pd.Timestamp) -> int:
    # En pandas 3.1 `Timestamp.as_unit("ms").value` sigue devolviendo ns; dividir por 1e6 da ms.
    return int(ts.tz_convert("UTC").as_unit("ns").value // 1_000_000)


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
    fd, tmp_name = tempfile.mkstemp(dir=ruta.parent, prefix=f".{ruta.stem}_", suffix=".tmp.parquet")
    os.close(fd)
    ruta_tmp = Path(tmp_name)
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


def _solicitar_lote(
    exchange: ClienteExchange,
    symbol: str,
    timeframe: str,
    since_ms: int,
    limite: int,
    max_reintentos: int,
    backoff_base: float,
    sleep_fn: Callable[[float], None],
) -> list[list[float]]:
    # Solo reintenta fallos transitorios (NetworkError); ExchangeError se propaga inmediato.
    for intento in range(max_reintentos):
        try:
            return exchange.fetch_ohlcv(symbol, timeframe, since=since_ms, limit=limite)
        except ccxt.NetworkError:
            sleep_fn(backoff_base * (2**intento))
    return exchange.fetch_ohlcv(symbol, timeframe, since=since_ms, limit=limite)


def descargar_ohlcv(
    exchange_id: str,
    symbol: str,
    timeframe: str,
    desde: str | pd.Timestamp,
    limite_por_request: int = 1000,
    max_reintentos: int = 3,
    backoff_base_segundos: float = 1.0,
    referencia_utc: pd.Timestamp | None = None,
    cliente_exchange: ClienteExchange | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> pd.DataFrame:
    """Descarga velas cerradas paginadas desde un exchange vía ccxt (todo-o-nada).

    No deduplica marcas repetidas internas del lote para que la validación (RF-5) las bloquee.
    """
    ref_utc = (referencia_utc or pd.Timestamp.now(tz="UTC")).tz_convert("UTC")
    intervalo = parsear_intervalo(timeframe)
    intervalo_ms = int(intervalo.total_seconds() * 1000)
    ref_ms = _ts_a_ms(ref_utc)

    exchange = cliente_exchange or _crear_cliente_exchange(exchange_id)
    _validar_capacidades_exchange(exchange, exchange_id, timeframe)

    since_ms = _ts_a_ms(desde) if isinstance(desde, pd.Timestamp) else exchange.parse8601(desde)
    if since_ms is None:
        raise ValueError(f"La fuente no pudo interpretar la fecha inicial 'desde': {desde!r}.")

    filas: list[list[float]] = []
    # Solo consulta mientras pueda existir al menos una vela cerrada >= since_ms.
    while since_ms + intervalo_ms <= ref_ms:
        lote = _solicitar_lote(
            exchange,
            symbol,
            timeframe,
            since_ms,
            limite_por_request,
            max_reintentos,
            backoff_base_segundos,
            sleep_fn,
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
        return pd.DataFrame(
            {col: pd.Series(dtype="float64") for col in COLUMNAS_OHLCV},
            index=pd.DatetimeIndex([], tz="UTC", name="datetime"),
        )

    df = pd.DataFrame(filas, columns=["datetime", *COLUMNAS_OHLCV])
    df["datetime"] = pd.to_datetime(df["datetime"], unit="ms", utc=True)
    return filtrar_velas_cerradas(df.set_index("datetime").astype("float64"), intervalo, ref_utc)


def ejecutar_ingesta_validada(
    cfg: Config,
    referencia_utc: pd.Timestamp | None = None,
    cliente_exchange: ClienteExchange | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> ResultadoIngesta:
    """Orquesta ingesta inicial/incremental, validación OHLCV y persistencia atómica."""
    dcfg = cfg.data
    ref_utc = (referencia_utc or pd.Timestamp.now(tz="UTC")).tz_convert("UTC")

    def _resultado(
        estado: EstadoIngesta,
        df: pd.DataFrame | None = None,
        nuevas: int = 0,
        errores: tuple[str, ...] = (),
        advertencias: ResumenAdvertencias | None = None,
    ) -> ResultadoIngesta:
        con_rango = df is not None and not df.empty and estado != "rechazado"
        return ResultadoIngesta(
            estado=estado,
            exchange_id=dcfg.exchange_id,
            symbol=dcfg.symbol,
            timeframe=dcfg.timeframe,
            desde=dcfg.desde,
            total_velas=len(df) if df is not None else 0,
            velas_nuevas=nuevas,
            rango_inicio=pd.Timestamp(df.index.min()).tz_convert("UTC") if con_rango else None,
            rango_fin=pd.Timestamp(df.index.max()).tz_convert("UTC") if con_rango else None,
            huella_sha256=calcular_huella_dataset(df) if con_rango else None,
            errores=errores,
            advertencias=advertencias or ResumenAdvertencias(),
        )

    try:
        intervalo = parsear_intervalo(dcfg.timeframe)
        desde_utc = parsear_y_validar_desde(dcfg.desde, intervalo, ref_utc)
        historico_local = cargar_historico_local(dcfg.raw_path_abs)
    except (ValueError, OSError) as exc:
        return _resultado("rechazado", errores=(str(exc),))

    ultima_marca: pd.Timestamp | None = None
    adv_local = ResumenAdvertencias()
    desde_consulta = desde_utc
    if historico_local is not None:
        val_local = validar_ohlcv(
            historico_local, intervalo, dcfg.max_gap_horas, ref_utc, desde_utc=desde_utc
        )
        if not val_local.aprobado:
            return _resultado("rechazado", df=historico_local, errores=val_local.errores)
        adv_local = val_local.advertencias
        ultima_marca = pd.Timestamp(historico_local.index.max()).tz_convert("UTC")
        desde_consulta = ultima_marca + intervalo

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
        return _resultado("rechazado", df=historico_local, errores=(str(exc),))

    if historico_local is None:
        if lote_nuevo.empty:
            return _resultado(
                "rechazado", errores=("La descarga inicial no devolvió velas cerradas.",)
            )
        combinado, velas_nuevas = lote_nuevo, len(lote_nuevo)
    else:
        combinado, velas_nuevas = combinar_historico_incremental(historico_local, lote_nuevo)
        if velas_nuevas == 0:
            return _resultado("sin_cambios", df=historico_local, advertencias=adv_local)

    val_final = validar_ohlcv(
        combinado, intervalo, dcfg.max_gap_horas, ref_utc, ultima_marca, desde_utc
    )
    if not val_final.aprobado:
        return _resultado(
            "rechazado",
            df=combinado,
            nuevas=velas_nuevas,
            errores=val_final.errores,
            advertencias=val_final.advertencias,
        )

    try:
        guardar_parquet_atomico(combinado, dcfg.raw_path_abs)
    except OSError as exc:
        return _resultado(
            "rechazado",
            df=combinado,
            errores=(f"Error de E/S al persistir el histórico: {exc}",),
        )

    return _resultado(
        "aprobado", df=combinado, nuevas=velas_nuevas, advertencias=val_final.advertencias
    )
