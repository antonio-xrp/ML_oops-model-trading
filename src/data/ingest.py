from pathlib import Path

import ccxt
import pandas as pd


def descargar_ohlcv(
    exchange_id: str = "binance",
    symbol: str = "BTC/USDT",
    timeframe: str = "4h",
    desde: str = "2018-01-01T00:00:00Z",
    limite_por_request: int = 1000,
) -> pd.DataFrame:
    """Descarga velas OHLCV paginadas desde un exchange vía ccxt.

    Args:
        exchange_id: Id del exchange en ccxt (p. ej. "binance", "bitstamp").
        symbol: Par a descargar (p. ej. "BTC/USDT", "BTC/USD").
        timeframe: Intervalo de las velas (p. ej. "1h", "4h", "1d").
        desde: Fecha inicial en formato ISO 8601 (UTC).
        limite_por_request: Máximo de velas por llamada a la API.

    Returns:
        DataFrame indexado por timestamp (UTC) con columnas
        open, high, low, close, volume. Excluye la vela aún no cerrada.
    """

    # Conetarnos con binance
    exchange: ccxt.Exchange = getattr(ccxt, exchange_id)({"enableRateLimit": True})

    since: int = exchange.parse8601(desde)
    tf_ms: int = exchange.parse_timeframe(timeframe) * 1000
    ahora: int = exchange.milliseconds()
    filas: list[list[float]] = []

    while since < ahora:
        lote: list[list[float]] = exchange.fetch_ohlcv(
            symbol, timeframe, since=since, limit=limite_por_request
        )

        if not lote:
            break
        filas.extend(lote)
        since = int(lote[-1][0]) + tf_ms

    columnas: list[str] = ["timestamp", "open", "high", "low", "close", "volume"]
    df: pd.DataFrame = pd.DataFrame(filas, columns=columnas)
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    df = df.drop_duplicates("timestamp").set_index("timestamp").sort_index()

    # Quitar la vela en curso (aún no cerrada)
    cierre_vela: pd.Series = df.index.to_series() + pd.Timedelta(milliseconds=tf_ms)
    df = df[cierre_vela <= pd.Timestamp.now(tz="UTC")]

    return df.astype("float64")


if __name__ == "__main__":
    df: pd.DataFrame = descargar_ohlcv()

    # directorio raiz del proyecto
    ROOT_DIR = Path(__file__).resolve().parents[2]
    DATA_DIR = ROOT_DIR / "data"
    archivo = DATA_DIR / "btcusdt_4h.parquet"

    # guardamos
    df.to_parquet(archivo)

    # comprobamos filas, inicio y fin
    print(df.shape, df.index.min(), df.index.max())
