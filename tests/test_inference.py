from __future__ import annotations

import math
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

import ccxt
import numpy as np
import pandas as pd
import pytest

from mo_trading.config import Config, cargar_config
from mo_trading.features.volatility import construir_features_volatilidad
from mo_trading.inference.predictor import (
    BundleModelo,
    ErrorDatosServicio,
    ErrorModeloNoDisponible,
    ErrorValidacionInferencia,
    ServicioInferencia,
    calcular_expiracion_cache,
    clasificar_regimen,
    predecir_desde_ohlcv,
)
from mo_trading.training.bundle import ARCHIVO_MODELO, publicar_bundle_champion
from mo_trading.training.model import construir_pipeline


def _serie_ohlcv_sintetica(
    n_velas: int = 800,
    *,
    fin_utc: str = "2026-12-06T16:00:00Z",
    semilla: int = 42,
) -> pd.DataFrame:
    rng = np.random.default_rng(semilla)
    fin = pd.Timestamp(fin_utc)
    idx = pd.date_range(end=fin, periods=n_velas, freq="1h")
    retornos = rng.normal(0.0, 0.004, n_velas)
    close = 95_000.0 * np.exp(np.cumsum(retornos))
    open_ = np.roll(close, 1)
    open_[0] = close[0] * 0.999
    high = np.maximum(open_, close) * (1.0 + rng.uniform(0.0005, 0.003, n_velas))
    low = np.minimum(open_, close) * (1.0 - rng.uniform(0.0005, 0.003, n_velas))
    volume = rng.uniform(100.0, 1500.0, n_velas)
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": volume},
        index=idx,
    )


def _crear_bundle_prueba(
    champion_dir: Path,
    *,
    min_prediccion: float = 1e-6,
    con_rejilla: bool = True,
) -> dict[str, Any]:
    rng = np.random.default_rng(11)
    feats = ["vol_6h", "vol_1d", "vol_1w", "vol_1m", "vol_rel"]
    X = pd.DataFrame(rng.uniform(0.001, 0.02, (120, len(feats))), columns=feats)
    y = pd.Series(0.4 * X["vol_1d"] + 0.4 * X["vol_1w"] + 0.001, name="std_futura")
    modelo = construir_pipeline(alpha=1.0, min_prediccion=min_prediccion).fit(X, y)

    meta: dict[str, Any] = {
        "nombre": "volatilidad_btc_ridge",
        "version": "20261206_120000",
        "features": feats,
        "horizonte_horas": 24,
        "ventana_percentiles_dias": 365,
        "percentiles": [0.003, 0.005],
        "fecha_entrenamiento": "2026-12-06T12:00:00+00:00",
    }
    if con_rejilla:
        meta["percentiles_rejilla"] = np.linspace(0.001, 0.011, 101).tolist()

    publicar_bundle_champion(
        modelo,
        meta,
        champion_dir,
        alias="champion",
        version_registro="1",
        referencia_utc=datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC),
    )
    return meta


def _config_con_champion(
    tmp_path: Path,
    champion_dir: Path,
    *,
    cache_ttl_segundos: int = 300,
    min_velas_requeridas: int = 750,
    max_gap_horas: int = 1,
) -> Config:
    base = cargar_config()
    return base.model_copy(
        update={
            "data": base.data.model_copy(
                update={"max_gap_horas": max_gap_horas, "backoff_base_segundos": 0.0}
            ),
            "training": base.training.model_copy(update={"champion_dir": champion_dir}),
            "inference": base.inference.model_copy(
                update={
                    "min_velas_requeridas": min_velas_requeridas,
                    "cache_ttl_segundos": cache_ttl_segundos,
                }
            ),
            "models_dir": tmp_path / "models",
        }
    )


class _ExchangeFalso:
    has: ClassVar[dict[str, bool]] = {"fetchOHLCV": True}
    timeframes: ClassVar[dict[str, str]] = {"1h": "1h"}

    def __init__(self, df: pd.DataFrame | None = None, error: Exception | None = None) -> None:
        self.df = df
        self.error = error
        self.llamadas = 0

    def parse8601(self, timestamp: str) -> int | None:
        ts = pd.Timestamp(timestamp)
        return int(ts.tz_convert("UTC").as_unit("ns").value // 1_000_000)

    def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str = "1m",
        since: int | None = None,
        limit: int | None = None,
    ) -> list[list[float]]:
        self.llamadas += 1
        if self.error is not None:
            raise self.error
        assert self.df is not None
        if since is None:
            sub = self.df
        else:
            since_ts = pd.Timestamp(since, unit="ms", tz="UTC")
            sub = self.df.loc[self.df.index >= since_ts]
        if limit is not None:
            sub = sub.iloc[:limit]
        filas: list[list[float]] = []
        for ts, row in sub.iterrows():
            ms = int(pd.Timestamp(ts).tz_convert("UTC").as_unit("ns").value // 1_000_000)
            filas.append(
                [
                    float(ms),
                    float(row["open"]),
                    float(row["high"]),
                    float(row["low"]),
                    float(row["close"]),
                    float(row["volume"]),
                ]
            )
        return filas


def test_cargar_modelo_sin_mlflow_y_estado_degradado_si_corrupto(tmp_path: Path) -> None:
    """RF-1: carga @champion sin MLflow/labeling y degrada ante ausencia o corrupción."""
    champion_dir = tmp_path / "champion"
    _crear_bundle_prueba(champion_dir)
    cfg = _config_con_champion(tmp_path, champion_dir)

    mlflow_prev = sys.modules.pop("mlflow", None)
    labeling_prev = sys.modules.pop("mo_trading.labeling", None)
    try:
        servicio = ServicioInferencia(cfg)
        assert "mlflow" not in sys.modules
        assert "mo_trading.labeling" not in sys.modules
    finally:
        if mlflow_prev is not None:
            sys.modules["mlflow"] = mlflow_prev
        if labeling_prev is not None:
            sys.modules["mo_trading.labeling"] = labeling_prev

    assert servicio.modelo_cargado is True
    assert servicio.info_modelo()["version"] == "20261206_120000"

    # Bundle corrupto -> estado degradado sin explotar en arranque.
    (champion_dir / ARCHIVO_MODELO).write_bytes(b"corrupto")
    degradado = ServicioInferencia(cfg)
    assert degradado.modelo_cargado is False
    with pytest.raises(ErrorModeloNoDisponible):
        degradado.info_modelo()


def test_paridad_train_serve_y_formulas_derivadas(tmp_path: Path) -> None:
    """RF-2: paridad exacta de features con entrenamiento y derivadas matemáticas del contrato."""
    champion_dir = tmp_path / "champion"
    _crear_bundle_prueba(champion_dir)
    cfg = _config_con_champion(tmp_path, champion_dir)
    servicio = ServicioInferencia(cfg)

    df = _serie_ohlcv_sintetica(800, fin_utc="2026-12-06T16:00:00Z")
    ref = pd.Timestamp("2026-12-06T17:15:00Z")

    resultado = servicio.predecir_serie(df, referencia_utc=ref)
    feats_train, nombres = construir_features_volatilidad(df, cfg.features)
    ultima_train = feats_train.iloc[-1]

    for nombre in nombres:
        assert resultado.features[nombre] == pytest.approx(float(ultima_train[nombre]), rel=1e-12)

    assert resultado.vela_referencia_utc == pd.Timestamp("2026-12-06T16:00:00Z")
    assert resultado.vol_1h >= cfg.training.min_prediccion
    assert resultado.vol_24h == pytest.approx(resultado.vol_1h * math.sqrt(24.0), rel=1e-12)
    assert resultado.vol_anualizada == pytest.approx(
        resultado.vol_1h * math.sqrt(8760.0), rel=1e-12
    )
    assert resultado.precio_referencia == pytest.approx(float(df["close"].iloc[-1]), rel=1e-12)
    assert resultado.movimiento_1sigma_usdt == pytest.approx(
        resultado.precio_referencia * resultado.vol_24h, rel=1e-12
    )
    assert resultado.regimen in {"baja", "media", "alta"}
    assert 0.0 <= resultado.percentil_regimen <= 100.0


def test_clasificar_regimen_con_y_sin_rejilla() -> None:
    """RF-2: verifica umbrales p33/p66 y cálculo de percentil con rejilla y fallback."""
    meta_rejilla = {
        "percentiles": [0.003, 0.005],
        "percentiles_rejilla": np.linspace(0.001, 0.011, 101).tolist(),
    }
    assert clasificar_regimen(0.0025, meta_rejilla)[0] == "baja"
    assert clasificar_regimen(0.003, meta_rejilla)[0] == "baja"
    assert clasificar_regimen(0.004, meta_rejilla)[0] == "media"
    assert clasificar_regimen(0.006, meta_rejilla) == ("alta", pytest.approx(50.0, abs=1e-6))

    meta_min = {"percentiles": [0.003, 0.005]}
    reg, pct = clasificar_regimen(0.003, meta_min)
    assert reg == "baja"
    assert pct == pytest.approx(33.0, abs=1e-6)


def test_predecir_serie_rechaza_velas_insuficientes_futuras_y_hueco(tmp_path: Path) -> None:
    """RF-4 / casos límite: rechaza < min_velas, velas futuras y hueco reciente con NaN."""
    champion_dir = tmp_path / "champion"
    _crear_bundle_prueba(champion_dir)
    cfg = _config_con_champion(tmp_path, champion_dir)
    servicio = ServicioInferencia(cfg)

    df = _serie_ohlcv_sintetica(800, fin_utc="2026-12-06T16:00:00Z")

    # 1. Velas insuficientes.
    with pytest.raises(ErrorValidacionInferencia, match="750"):
        servicio.predecir_serie(df.iloc[-700:], referencia_utc=pd.Timestamp("2026-12-06T17:15:00Z"))

    # 2. Vela futura / aún abierta respecto a referencia_utc.
    with pytest.raises(ErrorValidacionInferencia, match="abiertas"):
        servicio.predecir_serie(df, referencia_utc=pd.Timestamp("2026-12-06T16:30:00Z"))

    # 3. Hueco reciente grande (> 10% de 720h) deja features NaN en la última vela.
    extra = _serie_ohlcv_sintetica(900, fin_utc="2026-12-06T16:00:00Z")
    serie_hueco = pd.concat([extra.iloc[:700], extra.iloc[800:]])
    assert len(serie_hueco) == 800
    with pytest.raises(ErrorValidacionInferencia, match="finitas"):
        servicio.predecir_serie(serie_hueco, referencia_utc=pd.Timestamp("2026-12-06T17:15:00Z"))


def test_predecir_serie_tolera_hueco_antiguo_si_ultima_vela_es_finita(tmp_path: Path) -> None:
    """RF-4: tolera huecos internos antiguos si la cobertura reciente produce features finitas."""
    champion_dir = tmp_path / "champion"
    _crear_bundle_prueba(champion_dir)
    cfg = _config_con_champion(tmp_path, champion_dir)
    servicio = ServicioInferencia(cfg)

    df = _serie_ohlcv_sintetica(820, fin_utc="2026-12-06T16:00:00Z")
    # Hueco de 2h al inicio de la serie (fuera de la ventana de 720h finales).
    df_hueco = df.drop(index=df.index[10:12])
    assert len(df_hueco) >= 750

    res = servicio.predecir_serie(df_hueco, referencia_utc=pd.Timestamp("2026-12-06T17:15:00Z"))
    assert res.vela_referencia_utc == pd.Timestamp("2026-12-06T16:00:00Z")


def test_cache_acotado_por_ttl_y_cierre_horario_utc(tmp_path: Path) -> None:
    """RF-3 / caso límite: expira por TTL y al cierre horario UTC aunque el TTL siga vigente."""
    assert calcular_expiracion_cache(
        pd.Timestamp("2026-12-06T17:58:00Z"), 300, pd.Timedelta(hours=1)
    ) == pd.Timestamp("2026-12-06T18:00:00Z")

    champion_dir = tmp_path / "champion"
    _crear_bundle_prueba(champion_dir)
    cfg = _config_con_champion(tmp_path, champion_dir, cache_ttl_segundos=300)

    # Incluye una vela abierta (17:00) que debe descartarse cuando ahora = 17:58.
    df = _serie_ohlcv_sintetica(820, fin_utc="2026-12-06T17:00:00Z")
    exchange = _ExchangeFalso(df=df)
    servicio = ServicioInferencia(cfg, cliente_exchange=exchange, sleep_fn=lambda _: None)

    # t=17:58:00Z -> consulta exchange (1), vela_referencia = 16:00:00Z.
    r1 = servicio.predecir_latest(referencia_utc=pd.Timestamp("2026-12-06T17:58:00Z"))
    assert r1.vela_referencia_utc == pd.Timestamp("2026-12-06T16:00:00Z")
    assert exchange.llamadas == 1

    # t=17:59:30Z -> hit de caché (TTL ni cierre han vencido).
    r2 = servicio.predecir_latest(referencia_utc=pd.Timestamp("2026-12-06T17:59:30Z"))
    assert r2.vela_referencia_utc == pd.Timestamp("2026-12-06T16:00:00Z")
    assert exchange.llamadas == 1

    # t=18:00:00Z -> cerró la vela 17:00:00Z; expira caché aunque solo pasaron 120s (< 300s).
    r3 = servicio.predecir_latest(referencia_utc=pd.Timestamp("2026-12-06T18:00:00Z"))
    assert r3.vela_referencia_utc == pd.Timestamp("2026-12-06T17:00:00Z")
    assert exchange.llamadas == 2


def test_predecir_latest_no_cachea_errores_y_rechaza_datos_obsoletos(tmp_path: Path) -> None:
    """RF-3: fallo de exchange o datos obsoletos lanzan ErrorDatosServicio sin quedar en caché."""
    champion_dir = tmp_path / "champion"
    _crear_bundle_prueba(champion_dir)
    cfg = _config_con_champion(tmp_path, champion_dir, max_gap_horas=1)

    # 1. Error transitorio de red -> ErrorDatosServicio, luego recuperación inmediata.
    df_sano = _serie_ohlcv_sintetica(820, fin_utc="2026-12-06T16:00:00Z")
    exchange = _ExchangeFalso(error=ccxt.NetworkError("timeout"))
    servicio = ServicioInferencia(cfg, cliente_exchange=exchange, sleep_fn=lambda _: None)

    with pytest.raises(ErrorDatosServicio, match="exchange"):
        servicio.predecir_latest(referencia_utc=pd.Timestamp("2026-12-06T17:10:00Z"))

    exchange.error = None
    exchange.df = df_sano
    ok = servicio.predecir_latest(referencia_utc=pd.Timestamp("2026-12-06T17:10:00Z"))
    assert ok.vela_referencia_utc == pd.Timestamp("2026-12-06T16:00:00Z")

    # 2. Datos obsoletos (última vela 14:00 cuando última esperada es 16:00, retraso=2h > 1h).
    df_obsoleto = _serie_ohlcv_sintetica(820, fin_utc="2026-12-06T14:00:00Z")
    servicio_obsoleto = ServicioInferencia(
        cfg, cliente_exchange=_ExchangeFalso(df=df_obsoleto), sleep_fn=lambda _: None
    )
    with pytest.raises(ErrorDatosServicio, match="obsoletos"):
        servicio_obsoleto.predecir_latest(referencia_utc=pd.Timestamp("2026-12-06T17:10:00Z"))


def test_predecir_desde_ohlcv_acota_min_prediccion(tmp_path: Path) -> None:
    """RF-2: respeta el piso mínimo positivo configurado incluso ante salida menor del modelo."""

    class _ModeloPequeno:
        def predict(self, X: pd.DataFrame) -> np.ndarray:
            return np.full(len(X), 1e-12, dtype=np.float64)

    cfg = _config_con_champion(tmp_path, tmp_path / "unused")
    df = _serie_ohlcv_sintetica(800, fin_utc="2026-12-06T16:00:00Z")
    bundle = BundleModelo(
        modelo=_ModeloPequeno(),
        meta={
            "nombre": "volatilidad_btc_ridge",
            "version": "vtest",
            "features": list(cfg.features.nombres),
            "horizonte_horas": 24,
            "percentiles": [0.003, 0.005],
        },
        manifest={"alias": "champion"},
    )
    res = predecir_desde_ohlcv(df, bundle, cfg, referencia_utc=pd.Timestamp("2026-12-06T17:00:00Z"))
    assert res.vol_1h == pytest.approx(cfg.training.min_prediccion)
