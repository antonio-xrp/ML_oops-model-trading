from __future__ import annotations

import itertools
import json
from datetime import UTC, datetime
from pathlib import Path

import joblib
import mlflow
import numpy as np
import pandas as pd
import pytest

from mo_trading.config import CONFIG, Config
from mo_trading.training import train as train_mod
from mo_trading.training.splits import hold_out_split


def _dataset_entrenamiento(
    n: int = 500, *, señal_fuerte: bool = True, semilla: int = 23
) -> tuple[pd.DataFrame, list[str]]:
    rng = np.random.default_rng(semilla)
    idx = pd.date_range("2024-01-01T00:00:00Z", periods=n, freq="1h", tz="UTC")
    vol_1w = rng.uniform(0.003, 0.012, n)
    vol_1m = vol_1w * rng.uniform(0.9, 1.1, n)
    vol_1d = np.clip(vol_1w + rng.normal(0.0, 0.003, n), 0.001, 0.05)
    vol_6h = np.clip(vol_1d + rng.normal(0.0, 0.002, n), 0.001, 0.05)
    vol_rel = rng.uniform(0.3, 2.5, n)

    if señal_fuerte:
        std_futura = np.clip(0.85 * vol_1w + 0.15 * vol_1m + rng.normal(0.0, 0.0004, n), 0.001, 0.1)
    else:
        std_futura = np.clip(vol_1d + rng.normal(0.0, 1e-6, n), 0.001, 0.1)

    feats = ["vol_6h", "vol_1d", "vol_1w", "vol_1m", "vol_rel"]
    df = pd.DataFrame(
        {
            "std_futura": std_futura,
            "vol_6h": vol_6h,
            "vol_1d": vol_1d,
            "vol_1w": vol_1w,
            "vol_1m": vol_1m,
            "vol_rel": vol_rel,
        },
        index=idx,
    )
    return df, feats


def _config_aislada(tmp_path: Path) -> Config:
    tracking_uri = f"sqlite:///{tmp_path / 'mlflow_test.db'}"
    exp_name = "test_spec003"
    client = mlflow.tracking.MlflowClient(tracking_uri=tracking_uri)
    client.create_experiment(exp_name, artifact_location=(tmp_path / "mlruns").as_uri())

    return CONFIG.model_copy(
        update={
            "models_dir": tmp_path / "models",
            "training": CONFIG.training.model_copy(
                update={
                    "champion_dir": tmp_path / "models" / "champion",
                    "n_splits_walkforward": 3,
                    "gap_walkforward": 24,
                    "gap_holdout": 24,
                }
            ),
            "mlflow": CONFIG.mlflow.model_copy(
                update={
                    "tracking_uri": tracking_uri,
                    "experiment_name": exp_name,
                }
            ),
        }
    )


def test_huella_dataset_inmune_a_unidad_us_vs_ns() -> None:
    """Hallazgo pandas 3.1: la huella SHA-256 debe coincidir entre índices `us` y `ns`."""
    df_ns, _ = _dataset_entrenamiento(50)
    df_us = df_ns.copy()
    df_us.index = df_ns.index.as_unit("us")

    h_ns = train_mod.calcular_huella_dataset_supervisado(df_ns)
    h_us = train_mod.calcular_huella_dataset_supervisado(df_us)
    assert len(h_ns) == 64
    assert h_ns == h_us

    df_mod = df_ns.copy()
    df_mod.iloc[0, 0] += 1e-6
    assert train_mod.calcular_huella_dataset_supervisado(df_mod) != h_ns


def test_percentiles_regimen_usa_solo_ventana_reciente_365d() -> None:
    """RF-5: percentiles y rejilla p0..p100 se calculan solo sobre los últimos 365 días."""
    # 500 días diarios: primeros 134 con vol 0.05; últimos 365 días entre 0.002 y 0.006.
    idx = pd.date_range("2024-01-01T00:00:00Z", periods=500, freq="1D", tz="UTC")
    valores = np.concatenate([np.full(134, 0.05), np.linspace(0.002, 0.006, 366)])
    serie = pd.Series(valores, index=idx, name="std_futura")

    reg = train_mod.calcular_percentiles_regimen(serie, ventana_dias=365)

    assert reg["ventana_percentiles_dias"] == 365
    assert reg["cobertura_efectiva_dias"] == pytest.approx(365.0)
    assert reg["n_observaciones_ventana"] == 366
    p33, p66 = reg["percentiles"]
    assert 0.002 < p33 < p66 < 0.006
    rejilla = reg["percentiles_rejilla"]
    assert len(rejilla) == 101
    assert rejilla[0] == pytest.approx(0.002)
    assert rejilla[-1] == pytest.approx(0.006)
    assert all(a <= b for a, b in itertools.pairwise(rejilla))


def test_percentiles_regimen_historia_corta_reporta_cobertura_efectiva() -> None:
    """Caso límite: con historia < 365d usa toda la historia y registra cobertura real."""
    idx = pd.date_range("2025-01-01T00:00:00Z", periods=241, freq="1h", tz="UTC")
    serie = pd.Series(np.linspace(0.002, 0.008, len(idx)), index=idx)

    reg = train_mod.calcular_percentiles_regimen(serie, ventana_dias=365)

    assert reg["ventana_percentiles_dias"] == 365
    assert reg["cobertura_efectiva_dias"] == pytest.approx(10.0)
    assert reg["n_observaciones_ventana"] == 241
    assert len(reg["percentiles_rejilla"]) == 101


def test_construir_metadata_alineada_al_contrato_y_trazable() -> None:
    """RF-5: nombre canónico `volatilidad_btc_ridge`, fecha inyectable y trazabilidad SHA-256."""
    df, feats = _dataset_entrenamiento(100)
    ref = datetime(2026, 12, 5, 15, 30, 0, tzinfo=UTC)

    meta = train_mod.construir_metadata(df, feats, CONFIG, huella_raw="raw-sha", referencia_utc=ref)

    assert meta["nombre"] == "volatilidad_btc_ridge"
    assert meta["version"] == "20261205_153000"
    assert meta["features"] == feats
    assert meta["horizonte_horas"] == 24
    assert meta["ventana_percentiles_dias"] == 365
    assert len(meta["percentiles"]) == 2
    assert len(meta["percentiles_rejilla"]) == 101
    assert meta["dataset"]["sha256_raw"] == "raw-sha"
    assert len(meta["dataset"]["sha256"]) == 64
    assert meta["dataset"]["inicio_utc"] == df.index.min().isoformat()
    assert meta["dataset"]["fin_utc"] == df.index.max().isoformat()


def test_entrenar_y_registrar_aprobado_persiste_modelo_y_traza_mlflow(tmp_path: Path) -> None:
    """RF-3, RF-5, RF-6: aprueba WF y hold-out, guarda artefacto y registra en MLflow."""
    cfg = _config_aislada(tmp_path)
    df, feats = _dataset_entrenamiento(500, señal_fuerte=True)
    dev, holdout = hold_out_split(df, cfg.training.holdout_frac, cfg.training.gap_holdout)
    ref = datetime(2026, 12, 5, 16, 0, 0, tzinfo=UTC)

    resultado = train_mod.entrenar_y_registrar(
        dev, holdout, df, feats, cfg, huella_raw="raw-sha-ok", referencia_utc=ref
    )

    assert resultado is not None
    modelo, meta = resultado
    assert meta["nombre"] == "volatilidad_btc_ridge"
    assert meta["version"] == "20261205_160000"

    ruta_pkl = cfg.models_dir_abs / "volatilidad_btc_ridge_20261205_160000.pkl"
    ruta_meta = cfg.models_dir_abs / "volatilidad_btc_ridge_20261205_160000_meta.json"
    assert ruta_pkl.exists()
    assert ruta_meta.exists()

    cargado = joblib.load(ruta_pkl)
    pred = cargado.predict(holdout[feats].iloc[:5])
    assert np.all(pred > 0.0)
    np.testing.assert_allclose(pred, modelo.predict(holdout[feats].iloc[:5]))

    meta_disco = json.loads(ruta_meta.read_text(encoding="utf-8"))
    assert len(meta_disco["percentiles_rejilla"]) == 101
    assert meta_disco["dataset"]["sha256_raw"] == "raw-sha-ok"

    client = mlflow.tracking.MlflowClient(tracking_uri=cfg.mlflow.tracking_uri_abs)
    exp = client.get_experiment_by_name(cfg.mlflow.experiment_name)
    assert exp is not None
    runs = client.search_runs([exp.experiment_id])
    assert len(runs) == 1
    run = runs[0]
    assert run.data.tags["estado"] == "aprobado"
    assert run.data.tags["promocion"] == "promovido"
    assert run.data.params["target_transform"] == "none"
    assert run.data.params["raw_sha256"] == "raw-sha-ok"
    for metrica in ("MAE_holdout", "RMSE_holdout", "QLIKE_holdout", "R2_holdout", "wf_QLIKE"):
        assert metrica in run.data.metrics

    # Spec 004 RF-1/RF-3: versión registrada con firma explícita y bundle @champion publicado.
    mv = client.get_model_version_by_alias(cfg.training.modelo_nombre, cfg.training.alias_champion)
    assert str(mv.version) == "1"
    prev_uri = mlflow.get_tracking_uri()
    mlflow.set_tracking_uri(cfg.mlflow.tracking_uri_abs)
    try:
        modelo_info = mlflow.models.get_model_info(mv.source)
    finally:
        mlflow.set_tracking_uri(prev_uri)
    assert modelo_info.signature is not None
    assert list(modelo_info.signature.inputs.input_names()) == feats
    assert (cfg.champion_dir_abs / "manifest.json").is_file()


def test_entrenar_y_registrar_rechazado_en_walkforward_no_guarda_modelo(tmp_path: Path) -> None:
    """RF-3, RF-6: rechazo en WF guarda métricas con estado `rechazado` sin crear artefactos."""
    cfg = _config_aislada(tmp_path)
    df, feats = _dataset_entrenamiento(500, señal_fuerte=False)
    dev, holdout = hold_out_split(df, cfg.training.holdout_frac, cfg.training.gap_holdout)

    resultado = train_mod.entrenar_y_registrar(dev, holdout, df, feats, cfg)

    assert resultado is None
    assert not cfg.models_dir_abs.exists() or list(cfg.models_dir_abs.iterdir()) == []

    client = mlflow.tracking.MlflowClient(tracking_uri=cfg.mlflow.tracking_uri_abs)
    exp = client.get_experiment_by_name(cfg.mlflow.experiment_name)
    assert exp is not None
    runs = client.search_runs([exp.experiment_id])
    assert len(runs) == 1
    run = runs[0]
    assert run.data.tags["estado"] == "rechazado"
    assert run.data.tags["motivo_rechazo"] == "walk_forward"
    assert "wf_MAE" in run.data.metrics
    assert "MAE_holdout" not in run.data.metrics
    assert client.search_registered_models() == []
    assert not cfg.champion_dir_abs.exists()


def test_entrenar_y_registrar_rechazado_en_holdout_conserva_metricas_sin_guardar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Caso límite RF-3: aprueba WF pero falla hold-out -> registra ambas métricas sin artefacto."""
    cfg = _config_aislada(tmp_path)
    df, feats = _dataset_entrenamiento(500, señal_fuerte=True)
    dev, holdout = hold_out_split(df, cfg.training.holdout_frac, cfg.training.gap_holdout)

    monkeypatch.setattr(
        train_mod,
        "evaluar_holdout",
        lambda *_args, **_kwargs: {
            "metricas": {
                "MAE": 0.0020,
                "RMSE": 0.0030,
                "QLIKE": 0.95,
                "R2": 0.10,
                "MAE_baseline": 0.0022,
                "RMSE_baseline": 0.0032,
                "QLIKE_baseline": 0.80,
                "R2_baseline": -0.05,
            },
            "aprobado": False,
        },
    )

    resultado = train_mod.entrenar_y_registrar(dev, holdout, df, feats, cfg)

    assert resultado is None
    assert not cfg.models_dir_abs.exists() or list(cfg.models_dir_abs.iterdir()) == []

    client = mlflow.tracking.MlflowClient(tracking_uri=cfg.mlflow.tracking_uri_abs)
    exp = client.get_experiment_by_name(cfg.mlflow.experiment_name)
    assert exp is not None
    runs = client.search_runs([exp.experiment_id])
    assert len(runs) == 1
    run = runs[0]
    assert run.data.tags["estado"] == "rechazado"
    assert run.data.tags["motivo_rechazo"] == "holdout"
    assert "wf_MAE" in run.data.metrics
    assert run.data.metrics["QLIKE_holdout"] == pytest.approx(0.95)
    assert run.data.metrics["QLIKE_baseline_holdout"] == pytest.approx(0.80)
    assert client.search_registered_models() == []
