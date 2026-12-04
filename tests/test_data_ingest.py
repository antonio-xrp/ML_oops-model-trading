from __future__ import annotations

from pathlib import Path

import ccxt
import pandas as pd
import pytest

from mo_trading.config import Config, cargar_config
from mo_trading.data.ingest import (
    cargar_historico_local,
    ejecutar_ingesta_validada,
    guardar_parquet_atomico,
)
from mo_trading.data.validation import calcular_huella_dataset

REF_UTC = pd.Timestamp("2026-01-10T15:30:00Z")


def _vela(ts_iso: str, precio: float = 50000.0, volumen: float = 10.0) -> list[float]:
    ms = int(pd.Timestamp(ts_iso).as_unit("ns").value // 1_000_000)
    return [ms, precio, precio + 50.0, precio - 50.0, precio + 10.0, volumen]


def _cfg_local(
    tmp_path: Path,
    desde: str = "2026-01-10T10:00:00Z",
    max_reintentos: int = 2,
    backoff_base: float = 1.0,
) -> Config:
    base = cargar_config()
    datos = base.model_dump()
    datos["data"]["raw_path"] = tmp_path / "subdir" / "btcusdt_1h.parquet"
    datos["data"]["desde"] = desde
    datos["data"]["max_reintentos"] = max_reintentos
    datos["data"]["backoff_base_segundos"] = backoff_base
    return Config(**datos)


class FakeExchange:
    """Doble de prueba compatible con `ccxt.Exchange` para tests 100% sin red."""

    def __init__(
        self,
        respuestas: list[list[list[float]] | Exception] | None = None,
        has_ohlcv: bool = True,
        timeframes: dict[str, str] | None = None,
    ) -> None:
        self._respuestas = list(respuestas or [])
        self.has: dict[str, object] = {"fetchOHLCV": has_ohlcv}
        self.timeframes = timeframes if timeframes is not None else {"1h": "1h"}
        self.llamadas: list[tuple[str, str, int | None, int | None]] = []

    def parse8601(self, timestamp: str) -> int | None:
        try:
            ts = pd.Timestamp(timestamp)
            return None if pd.isna(ts) else int(ts.as_unit("ns").value // 1_000_000)
        except (ValueError, TypeError):
            return None

    def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str = "1m",
        since: int | None = None,
        limit: int | None = None,
    ) -> list[list[float]]:
        self.llamadas.append((symbol, timeframe, since, limit))
        if not self._respuestas:
            return []
        item = self._respuestas.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _guardar_historico_valido(ruta: Path, marcas: list[str], precio: float = 50000.0) -> str:
    idx = pd.DatetimeIndex([pd.Timestamp(m) for m in marcas], name="datetime")
    df = pd.DataFrame(
        {
            "open": [precio + i for i in range(len(marcas))],
            "high": [precio + i + 50.0 for i in range(len(marcas))],
            "low": [precio + i - 50.0 for i in range(len(marcas))],
            "close": [precio + i + 10.0 for i in range(len(marcas))],
            "volume": [25.0] * len(marcas),
        },
        index=idx,
    )
    guardar_parquet_atomico(df, ruta)
    return calcular_huella_dataset(df)


def test_ingesta_inicial_multipagina_descarta_vela_abierta_y_crea_directorio(
    tmp_path: Path,
) -> None:
    cfg = _cfg_local(tmp_path)
    ex = FakeExchange(
        respuestas=[
            [_vela("2026-01-10T10:00:00Z"), _vela("2026-01-10T11:00:00Z")],
            [
                _vela("2026-01-10T12:00:00Z"),
                _vela("2026-01-10T13:00:00Z"),
                _vela("2026-01-10T14:00:00Z"),
                _vela("2026-01-10T15:00:00Z"),  # abierta respecto a 15:30Z -> descartada
            ],
        ]
    )

    res = ejecutar_ingesta_validada(cfg, referencia_utc=REF_UTC, cliente_exchange=ex)

    assert res.estado == "aprobado"
    assert res.total_velas == 5
    assert res.velas_nuevas == 5
    assert res.rango_fin == pd.Timestamp("2026-01-10T14:00:00Z")
    assert res.huella_sha256 is not None
    assert cfg.data.raw_path_abs.exists()
    guardado = cargar_historico_local(cfg.data.raw_path_abs)
    assert guardado is not None and len(guardado) == 5


def test_ingesta_inicial_sin_velas_cerradas_es_rechazada(tmp_path: Path) -> None:
    cfg = _cfg_local(tmp_path)
    ex = FakeExchange(respuestas=[[_vela("2026-01-10T15:00:00Z")]])  # solo vela abierta

    res = ejecutar_ingesta_validada(cfg, referencia_utc=REF_UTC, cliente_exchange=ex)

    assert res.estado == "rechazado"
    assert not cfg.data.raw_path_abs.exists()


def test_ingesta_incremental_preserva_historia_y_reporta_anomalias_nuevas(tmp_path: Path) -> None:
    cfg = _cfg_local(tmp_path, desde="2026-01-10T09:00:00Z")
    _guardar_historico_valido(
        cfg.data.raw_path_abs,
        ["2026-01-10T10:00:00Z", "2026-01-10T11:00:00Z"],
        precio=50000.0,
    )
    ex = FakeExchange(
        respuestas=[
            [
                _vela("2026-01-10T11:00:00Z", precio=99999.0),  # borde repetido -> ignorado
                _vela("2026-01-10T14:00:00Z", precio=51000.0, volumen=0.0),  # hueco 3h + vol 0
            ],
            [],
        ]
    )

    res = ejecutar_ingesta_validada(cfg, referencia_utc=REF_UTC, cliente_exchange=ex)

    assert res.estado == "aprobado"
    assert res.total_velas == 3
    assert res.velas_nuevas == 1
    assert res.advertencias.total_nuevos_huecos_incrementales == 1
    assert res.advertencias.nuevas_velas_volumen_cero_incrementales == 1
    assert res.advertencias.discrepancia_desde is not None
    # La vela 11:00 previa no fue sobrescrita
    guardado = pd.read_parquet(cfg.data.raw_path_abs)
    assert guardado.loc[pd.Timestamp("2026-01-10T11:00:00Z"), "open"] == pytest.approx(50001.0)


def test_ingesta_incremental_sin_cambios_es_idempotente_y_no_reescribe(tmp_path: Path) -> None:
    cfg = _cfg_local(tmp_path)
    huella_previa = _guardar_historico_valido(
        cfg.data.raw_path_abs, ["2026-01-10T10:00:00Z", "2026-01-10T11:00:00Z"]
    )
    mtime_previo = cfg.data.raw_path_abs.stat().st_mtime_ns
    ex = FakeExchange(respuestas=[[_vela("2026-01-10T15:00:00Z")]])  # solo vela abierta

    res = ejecutar_ingesta_validada(cfg, referencia_utc=REF_UTC, cliente_exchange=ex)

    assert res.estado == "sin_cambios"
    assert res.velas_nuevas == 0
    assert res.huella_sha256 == huella_previa
    assert cfg.data.raw_path_abs.stat().st_mtime_ns == mtime_previo


def test_historico_local_corrupto_o_invalido_rechaza_sin_llamar_exchange(tmp_path: Path) -> None:
    cfg = _cfg_local(tmp_path)
    cfg.data.raw_path_abs.parent.mkdir(parents=True, exist_ok=True)
    cfg.data.raw_path_abs.write_bytes(b"esto-no-es-un-parquet")
    ex = FakeExchange()

    res_bytes = ejecutar_ingesta_validada(cfg, referencia_utc=REF_UTC, cliente_exchange=ex)
    assert res_bytes.estado == "rechazado"
    assert len(ex.llamadas) == 0

    # Parquet legible pero con precio negativo (falla RF-4)
    idx = pd.DatetimeIndex([pd.Timestamp("2026-01-10T10:00:00Z")], name="datetime")
    pd.DataFrame(
        {"open": [-1.0], "high": [10.0], "low": [-2.0], "close": [5.0], "volume": [1.0]},
        index=idx,
    ).to_parquet(cfg.data.raw_path_abs)

    res_dom = ejecutar_ingesta_validada(cfg, referencia_utc=REF_UTC, cliente_exchange=ex)
    assert res_dom.estado == "rechazado"
    assert len(ex.llamadas) == 0


def test_resiliencia_ccxt_reintenta_network_error_y_falla_inmediato_exchange_error(
    tmp_path: Path,
) -> None:
    # 1. Reintento exitoso con backoff exponencial en NetworkError
    cfg = _cfg_local(tmp_path, max_reintentos=2, backoff_base=0.5)
    esperas: list[float] = []
    ex_ok = FakeExchange(
        respuestas=[
            ccxt.RequestTimeout("timeout 1"),
            ccxt.RateLimitExceeded("rate limit 2"),
            [_vela("2026-01-10T10:00:00Z"), _vela("2026-01-10T14:00:00Z")],
            [],
        ]
    )
    res_ok = ejecutar_ingesta_validada(
        cfg, referencia_utc=REF_UTC, cliente_exchange=ex_ok, sleep_fn=esperas.append
    )
    assert res_ok.estado == "aprobado"
    assert esperas == [0.5, 1.0]

    # 2. Fallo inmediato sin reintentos en ExchangeError
    esperas_err: list[float] = []
    ex_det = FakeExchange(respuestas=[ccxt.BadSymbol("par inválido")])
    res_det = ejecutar_ingesta_validada(
        _cfg_local(tmp_path / "det"),
        referencia_utc=REF_UTC,
        cliente_exchange=ex_det,
        sleep_fn=esperas_err.append,
    )
    assert res_det.estado == "rechazado"
    assert len(ex_det.llamadas) == 1
    assert esperas_err == []


def test_agotar_reintentos_en_pagina_intermedia_y_cursor_estancado_preservan_historico(
    tmp_path: Path,
) -> None:
    cfg = _cfg_local(tmp_path, max_reintentos=1, backoff_base=0.1)
    huella_previa = _guardar_historico_valido(cfg.data.raw_path_abs, ["2026-01-10T10:00:00Z"])

    # Corte parcial en página 2 tras agotar reintentos -> todo-o-nada
    ex_corte = FakeExchange(
        respuestas=[
            [_vela("2026-01-10T11:00:00Z")],
            ccxt.NetworkError("caída 1"),
            ccxt.NetworkError("caída 2"),
        ]
    )
    res_corte = ejecutar_ingesta_validada(
        cfg, referencia_utc=REF_UTC, cliente_exchange=ex_corte, sleep_fn=lambda _: None
    )
    assert res_corte.estado == "rechazado"
    assert calcular_huella_dataset(pd.read_parquet(cfg.data.raw_path_abs)) == huella_previa

    # Cursor estancado -> aborta sin bucle infinito
    ex_estancado = FakeExchange(respuestas=[[_vela("2026-01-10T10:00:00Z")]])
    res_est = ejecutar_ingesta_validada(cfg, referencia_utc=REF_UTC, cliente_exchange=ex_estancado)
    assert res_est.estado == "rechazado"
    assert any("estancada" in e.lower() for e in res_est.errores)


def test_duplicados_en_lote_nuevo_capacidades_desde_invalida_y_fallo_escritura(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _cfg_local(tmp_path)
    huella_previa = _guardar_historico_valido(cfg.data.raw_path_abs, ["2026-01-10T10:00:00Z"])

    # Duplicado dentro del lote nuevo -> RF-5 rechaza y preserva histórico
    ex_dup = FakeExchange(
        respuestas=[[_vela("2026-01-10T11:00:00Z"), _vela("2026-01-10T11:00:00Z")], []]
    )
    res_dup = ejecutar_ingesta_validada(cfg, referencia_utc=REF_UTC, cliente_exchange=ex_dup)
    assert res_dup.estado == "rechazado"
    assert any("duplicadas" in e.lower() for e in res_dup.errores)
    assert calcular_huella_dataset(pd.read_parquet(cfg.data.raw_path_abs)) == huella_previa

    # Exchange sin fetchOHLCV -> rechazado inmediato
    ex_no_ohlcv = FakeExchange(has_ohlcv=False)
    res_no = ejecutar_ingesta_validada(cfg, referencia_utc=REF_UTC, cliente_exchange=ex_no_ohlcv)
    assert res_no.estado == "rechazado"
    assert len(ex_no_ohlcv.llamadas) == 0

    # Fecha 'desde' futura -> rechazado antes de consultar exchange
    ex_fut = FakeExchange()
    res_fut = ejecutar_ingesta_validada(
        _cfg_local(tmp_path / "fut", desde="2026-01-10T15:00:00Z"),
        referencia_utc=REF_UTC,
        cliente_exchange=ex_fut,
    )
    assert res_fut.estado == "rechazado"
    assert len(ex_fut.llamadas) == 0

    # Fallo de E/S en reemplazo atómico -> histórico previo intacto y sin temporales huérfanos
    def _fallar_replace(_src: object, _dst: object) -> None:
        raise OSError("disco lleno")

    monkeypatch.setattr("mo_trading.data.ingest.os.replace", _fallar_replace)
    ex_io = FakeExchange(respuestas=[[_vela("2026-01-10T11:00:00Z")], []])
    res_io = ejecutar_ingesta_validada(cfg, referencia_utc=REF_UTC, cliente_exchange=ex_io)
    assert res_io.estado == "rechazado"
    assert calcular_huella_dataset(pd.read_parquet(cfg.data.raw_path_abs)) == huella_previa
    assert list(cfg.data.raw_path_abs.parent.glob("*.tmp.parquet")) == []
