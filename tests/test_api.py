from __future__ import annotations

import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

import ccxt
import numpy as np
import pandas as pd
import pytest
import yaml
from fastapi.testclient import TestClient

from mo_trading.api.app import crear_app
from mo_trading.config import ENV_CONFIG_VAR, Config, cargar_config
from mo_trading.inference.predictor import ServicioInferencia
from mo_trading.training.bundle import publicar_bundle_champion
from mo_trading.training.model import construir_pipeline


def _serie_ohlcv(
    n_velas: int = 800,
    *,
    fin_utc: str = "2026-12-06T16:00:00Z",
    semilla: int = 21,
) -> pd.DataFrame:
    rng = np.random.default_rng(semilla)
    idx = pd.date_range(end=pd.Timestamp(fin_utc), periods=n_velas, freq="1h")
    retornos = rng.normal(0.0, 0.004, n_velas)
    close = 96_000.0 * np.exp(np.cumsum(retornos))
    open_ = np.roll(close, 1)
    open_[0] = close[0] * 0.999
    high = np.maximum(open_, close) * (1.0 + rng.uniform(0.0005, 0.003, n_velas))
    low = np.minimum(open_, close) * (1.0 - rng.uniform(0.0005, 0.003, n_velas))
    volume = rng.uniform(100.0, 1200.0, n_velas)
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": volume},
        index=idx,
    )


def _df_a_payload(df: pd.DataFrame) -> dict[str, Any]:
    velas = [
        {
            "timestamp": pd.Timestamp(ts).tz_convert("UTC").isoformat(),
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "volume": float(row["volume"]),
        }
        for ts, row in df.iterrows()
    ]
    return {"velas": velas}


def _publicar_champion_prueba(champion_dir: Path, version: str = "20261206_120000") -> None:
    rng = np.random.default_rng(7)
    feats = ["vol_6h", "vol_1d", "vol_1w", "vol_1m", "vol_rel"]
    X = pd.DataFrame(rng.uniform(0.001, 0.02, (120, len(feats))), columns=feats)
    y = pd.Series(0.4 * X["vol_1d"] + 0.4 * X["vol_1w"] + 0.001, name="std_futura")
    modelo = construir_pipeline(alpha=1.0).fit(X, y)
    meta = {
        "nombre": "volatilidad_btc_ridge",
        "version": version,
        "features": feats,
        "horizonte_horas": 24,
        "ventana_percentiles_dias": 365,
        "percentiles": [0.003, 0.005],
        "percentiles_rejilla": np.linspace(0.001, 0.011, 101).tolist(),
        "fecha_entrenamiento": "2026-12-06T12:00:00+00:00",
    }
    publicar_bundle_champion(
        modelo,
        meta,
        champion_dir,
        alias="champion",
        version_registro="1",
        referencia_utc=datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC),
    )


def _cfg_prueba(tmp_path: Path, champion_dir: Path, *, cache_ttl: int = 300) -> Config:
    base = cargar_config()
    return base.model_copy(
        update={
            "data": base.data.model_copy(update={"backoff_base_segundos": 0.0}),
            "training": base.training.model_copy(update={"champion_dir": champion_dir}),
            "inference": base.inference.model_copy(update={"cache_ttl_segundos": cache_ttl}),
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
        return int(pd.Timestamp(timestamp).tz_convert("UTC").as_unit("ns").value // 1_000_000)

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
        sub = (
            self.df
            if since is None
            else self.df.loc[self.df.index >= pd.Timestamp(since, unit="ms", tz="UTC")]
        )
        if limit is not None:
            sub = sub.iloc[:limit]
        return [
            [
                float(int(pd.Timestamp(ts).tz_convert("UTC").as_unit("ns").value // 1_000_000)),
                float(row["open"]),
                float(row["high"]),
                float(row["low"]),
                float(row["close"]),
                float(row["volume"]),
            ]
            for ts, row in sub.iterrows()
        ]


def test_health_y_model_info_ok(tmp_path: Path) -> None:
    """RF-1 / RF-4: GET /health y GET /model/info cumplen el contrato oficial."""
    champion_dir = tmp_path / "champion"
    _publicar_champion_prueba(champion_dir, version="20261206_120000")
    cfg = _cfg_prueba(tmp_path, champion_dir)
    app = crear_app(cfg)

    with TestClient(app) as client:
        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json() == {
            "estado": "ok",
            "modelo_cargado": True,
            "modelo_version": "20261206_120000",
            "activo": "BTC/USDT",
        }

        r_info = client.get("/model/info")
        assert r_info.status_code == 200
        assert r_info.json() == {
            "nombre": "volatilidad_btc_ridge",
            "version": "20261206_120000",
            "alias": "champion",
            "horizonte_horas": 24,
            "features": ["vol_6h", "vol_1d", "vol_1w", "vol_1m", "vol_rel"],
            "fecha_entrenamiento": "2026-12-06T12:00:00+00:00",
            "ventana_percentiles_dias": 365,
        }


def test_sin_modelo_degrada_health_y_devuelve_503_en_rutas(tmp_path: Path) -> None:
    """RF-1 / RF-4: sin bundle válido, /health=200 degradado y /model/info,/predict*=503."""
    cfg = _cfg_prueba(tmp_path, tmp_path / "champion_inexistente")
    app = crear_app(cfg)
    payload = _df_a_payload(_serie_ohlcv(800, fin_utc="2026-12-06T16:00:00Z"))

    with TestClient(app) as client:
        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json() == {
            "estado": "degradado",
            "modelo_cargado": False,
            "modelo_version": None,
            "activo": "BTC/USDT",
        }
        assert client.get("/model/info").status_code == 503
        assert client.get("/predict/latest").status_code == 503
        assert client.post("/predict", json=payload).status_code == 503


def test_predict_latest_contrato_cache_incluir_features_y_errores_503(tmp_path: Path) -> None:
    """RF-3 / RF-4: /predict/latest oculta features por defecto, cachea hasta cierre y da 503."""
    champion_dir = tmp_path / "champion"
    _publicar_champion_prueba(champion_dir)
    cfg = _cfg_prueba(tmp_path, champion_dir, cache_ttl=300)

    df = _serie_ohlcv(820, fin_utc="2026-12-06T17:00:00Z")
    exchange = _ExchangeFalso(df=df)
    reloj = {"ahora": pd.Timestamp("2026-12-06T17:58:00Z")}
    servicio = ServicioInferencia(
        cfg,
        cliente_exchange=exchange,
        proveedor_ahora=lambda: reloj["ahora"],
        sleep_fn=lambda _: None,
    )
    app = crear_app(cfg, servicio=servicio)

    with TestClient(app) as client:
        r1 = client.get("/predict/latest")
        assert r1.status_code == 200
        cuerpo1 = r1.json()
        assert "features" not in cuerpo1
        assert cuerpo1["activo"] == "BTC/USDT"
        assert cuerpo1["timeframe"] == "1h"
        assert cuerpo1["horizonte_horas"] == 24
        assert cuerpo1["vela_referencia_utc"] == "2026-12-06T16:00:00Z"
        assert cuerpo1["modelo"] == {
            "nombre": "volatilidad_btc_ridge",
            "version": "20261206_120000",
            "alias": "champion",
        }
        pred = cuerpo1["prediccion"]
        assert pred["vol_24h"] == pytest.approx(pred["vol_1h"] * math.sqrt(24.0), rel=1e-12)
        assert pred["vol_anualizada"] == pytest.approx(
            pred["vol_1h"] * math.sqrt(8760.0), rel=1e-12
        )
        assert pred["movimiento_1sigma_usdt"] == pytest.approx(
            pred["precio_referencia"] * pred["vol_24h"], rel=1e-12
        )
        assert pred["regimen"] in {"baja", "media", "alta"}
        assert 0.0 <= pred["percentil_regimen"] <= 100.0
        assert exchange.llamadas == 1

        # Cambio de ?incluir_features=true dentro de ventana de caché no re-consulta exchange.
        reloj["ahora"] = pd.Timestamp("2026-12-06T17:59:00Z")
        r2 = client.get("/predict/latest?incluir_features=true")
        assert r2.status_code == 200
        cuerpo2 = r2.json()
        assert set(cuerpo2["features"].keys()) == {
            "vol_6h",
            "vol_1d",
            "vol_1w",
            "vol_1m",
            "vol_rel",
        }
        assert cuerpo2["prediccion"] == pred
        assert exchange.llamadas == 1

        # Al cerrar la vela de las 17:00 (18:00Z) el caché expira aunque solo pasaron 120s.
        reloj["ahora"] = pd.Timestamp("2026-12-06T18:00:00Z")
        r3 = client.get("/predict/latest")
        assert r3.status_code == 200
        assert r3.json()["vela_referencia_utc"] == "2026-12-06T17:00:00Z"
        assert exchange.llamadas == 2

    # Fallo del exchange -> 503.
    srv_error = ServicioInferencia(
        cfg,
        cliente_exchange=_ExchangeFalso(error=ccxt.ExchangeError("caído")),
        proveedor_ahora=lambda: pd.Timestamp("2026-12-06T17:10:00Z"),
        sleep_fn=lambda _: None,
    )
    with TestClient(crear_app(cfg, servicio=srv_error)) as client_err:
        assert client_err.get("/predict/latest").status_code == 503

    # Datos obsoletos -> 503.
    srv_obsoleto = ServicioInferencia(
        cfg,
        cliente_exchange=_ExchangeFalso(df=_serie_ohlcv(820, fin_utc="2026-12-06T14:00:00Z")),
        proveedor_ahora=lambda: pd.Timestamp("2026-12-06T17:10:00Z"),
        sleep_fn=lambda _: None,
    )
    with TestClient(crear_app(cfg, servicio=srv_obsoleto)) as client_obs:
        assert client_obs.get("/predict/latest").status_code == 503


def test_post_predict_exito_incluir_features_y_validaciones_422(tmp_path: Path) -> None:
    """RF-4 / casos límite: POST /predict respeta esquema oficial y rechaza inválidos con 422."""
    champion_dir = tmp_path / "champion"
    _publicar_champion_prueba(champion_dir)
    cfg = _cfg_prueba(tmp_path, champion_dir)
    ahora = pd.Timestamp("2026-12-06T17:15:00Z")
    app = crear_app(cfg, proveedor_ahora=lambda: ahora)

    df = _serie_ohlcv(800, fin_utc="2026-12-06T16:00:00Z")
    payload_ok = _df_a_payload(df)

    with TestClient(app) as client:
        r_ok = client.post("/predict", json=payload_ok)
        assert r_ok.status_code == 200
        assert "features" not in r_ok.json()
        assert r_ok.json()["vela_referencia_utc"] == "2026-12-06T16:00:00Z"

        r_feat = client.post("/predict?incluir_features=true", json=payload_ok)
        assert r_feat.status_code == 200
        assert len(r_feat.json()["features"]) == 5

        # 1. Velas insuficientes (< 750) -> 422.
        assert client.post("/predict", json=_df_a_payload(df.iloc[-749:])).status_code == 422

        # 2. Lista vacía -> 422.
        assert client.post("/predict", json={"velas": []}).status_code == 422

        # 3. Timestamp sin zona UTC explícita -> 422.
        sin_tz = _df_a_payload(df)
        sin_tz["velas"][-1]["timestamp"] = "2026-12-06T16:00:00"
        assert client.post("/predict", json=sin_tz).status_code == 422

        # 4. Vela futura/abierta respecto al reloj actual -> 422.
        futura = _df_a_payload(_serie_ohlcv(800, fin_utc="2026-12-06T17:00:00Z"))
        assert client.post("/predict", json=futura).status_code == 422

        # 5. Timestamp desalineado a 1h -> 422.
        desalineado = _df_a_payload(df)
        desalineado["velas"][-1]["timestamp"] = "2026-12-06T16:30:00Z"
        assert client.post("/predict", json=desalineado).status_code == 422

        # 6. Precio no positivo -> 422.
        precio_cero = _df_a_payload(df)
        precio_cero["velas"][-1]["close"] = 0.0
        assert client.post("/predict", json=precio_cero).status_code == 422

        # 7. Volumen negativo -> 422.
        vol_neg = _df_a_payload(df)
        vol_neg["velas"][-1]["volume"] = -1.0
        assert client.post("/predict", json=vol_neg).status_code == 422

        # 8. Inconsistencia OHLC (high < low) -> 422.
        ohlc_bad = _df_a_payload(df)
        ohlc_bad["velas"][-1]["high"] = ohlc_bad["velas"][-1]["low"] * 0.9
        assert client.post("/predict", json=ohlc_bad).status_code == 422

        # 9. Hueco reciente con features NaN en última vela -> 422.
        df_largo = _serie_ohlcv(900, fin_utc="2026-12-06T16:00:00Z")
        df_hueco_rec = pd.concat([df_largo.iloc[:700], df_largo.iloc[800:]])
        assert client.post("/predict", json=_df_a_payload(df_hueco_rec)).status_code == 422


def test_crear_app_respeta_mo_trading_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-5: `crear_app()` sin argumentos respeta `MO_TRADING_CONFIG` para portabilidad."""
    champion_dir = tmp_path / "champion_custom"
    _publicar_champion_prueba(champion_dir, version="20261206_999999")

    datos_cfg = yaml.safe_load(Path("config/config.yaml").read_text(encoding="utf-8"))
    datos_cfg["training"]["champion_dir"] = str(champion_dir)
    datos_cfg["data"]["symbol"] = "BTC/USDT"
    ruta_cfg = tmp_path / "config_api.yaml"
    ruta_cfg.write_text(yaml.safe_dump(datos_cfg), encoding="utf-8")

    monkeypatch.setenv(ENV_CONFIG_VAR, str(ruta_cfg))
    app = crear_app()

    with TestClient(app) as client:
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["modelo_cargado"] is True
        assert r.json()["modelo_version"] == "20261206_999999"
