from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import pytest

from mo_trading.config import CONFIG, Config
from mo_trading.training import train as train_mod
from mo_trading.training.bundle import cargar_bundle_champion
from mo_trading.training.registry import (
    evaluar_champion_vs_challenger,
    listar_versiones_modelo,
    obtener_champion_actual,
    promover_version_a_champion,
    verificar_compatibilidad_esquema,
)
from mo_trading.training.splits import hold_out_split


def _dataset_sintetico(
    n: int = 500, *, ruido_target: float = 0.0004, semilla: int = 31
) -> tuple[pd.DataFrame, list[str]]:
    rng = np.random.default_rng(semilla)
    idx = pd.date_range("2024-01-01T00:00:00Z", periods=n, freq="1h", tz="UTC")
    vol_1w = rng.uniform(0.003, 0.012, n)
    vol_1m = vol_1w * rng.uniform(0.9, 1.1, n)
    vol_1d = np.clip(vol_1w + rng.normal(0.0, 0.003, n), 0.001, 0.05)
    vol_6h = np.clip(vol_1d + rng.normal(0.0, 0.002, n), 0.001, 0.05)
    vol_rel = rng.uniform(0.3, 2.5, n)
    std_futura = np.clip(
        0.85 * vol_1w + 0.15 * vol_1m + rng.normal(0.0, ruido_target, n), 0.001, 0.1
    )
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
    tracking_uri = f"sqlite:///{tmp_path / 'mlflow_reg.db'}"
    exp_name = "test_registry"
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
                update={"tracking_uri": tracking_uri, "experiment_name": exp_name}
            ),
        }
    )


def test_evaluar_champion_vs_challenger_reglas_y_empate() -> None:
    """RF-2: exige mejora simultánea en MAE y QLIKE; empate conserva @champion."""
    champ = {"MAE": 0.0020, "QLIKE": 0.50}

    assert evaluar_champion_vs_challenger({"MAE": 0.0019, "QLIKE": 0.48}, champ) is True
    assert evaluar_champion_vs_challenger({"MAE": 0.0020, "QLIKE": 0.50}, champ) is False
    assert evaluar_champion_vs_challenger({"MAE": 0.0019, "QLIKE": 0.50}, champ) is False
    assert evaluar_champion_vs_challenger({"MAE": 0.0020, "QLIKE": 0.48}, champ) is False
    assert evaluar_champion_vs_challenger({"MAE": 0.0018, "QLIKE": 0.55}, champ) is False

    # Con margen > 0 exige superar en ambos por al menos `margen`.
    assert (
        evaluar_champion_vs_challenger({"MAE": 0.0018, "QLIKE": 0.45}, champ, margen=0.0001) is True
    )
    assert (
        evaluar_champion_vs_challenger({"MAE": 0.00195, "QLIKE": 0.45}, champ, margen=0.0001)
        is False
    )

    with pytest.raises(ValueError, match="margen"):
        evaluar_champion_vs_challenger(champ, champ, margen=-0.1)


def test_verificar_compatibilidad_esquema() -> None:
    assert verificar_compatibilidad_esquema(["vol_6h", "vol_1d"], ["vol_6h", "vol_1d"]) is True
    assert verificar_compatibilidad_esquema(["vol_6h", "vol_1d"], ["vol_1d", "vol_6h"]) is False
    assert verificar_compatibilidad_esquema(["vol_6h"], ["vol_6h", "vol_1d"]) is False


def test_champion_vs_challenger_victoria_derrota_y_rollback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-1..RF-4: bootstrap v1 -> derrota v2 -> victoria v3 -> rollback a v1 e idempotencia."""
    cfg = _config_aislada(tmp_path)
    df, feats = _dataset_sintetico(500)
    dev, holdout = hold_out_split(df, cfg.training.holdout_frac, cfg.training.gap_holdout)

    # 1. Bootstrap inicial: v1 se promueve automáticamente.
    r1 = train_mod.entrenar_y_registrar(
        dev, holdout, df, feats, cfg, referencia_utc=datetime(2026, 12, 6, 10, 0, 0, tzinfo=UTC)
    )
    assert r1 is not None
    _, meta1 = r1
    assert meta1["version_registro"] == "1"
    assert meta1["promocion"] == "promovido"

    actual = obtener_champion_actual(cfg)
    assert actual is not None and actual[0] == "1"

    # 2. Challenger que NO supera al @champion (empate/peor) -> registrado `no_promovido`.
    orig_ho = train_mod.evaluar_holdout

    def _ho_peor(d: pd.DataFrame, h: pd.DataFrame, f: list[str], c: object) -> dict[str, object]:
        res = orig_ho(d, h, f, c)  # type: ignore[arg-type]
        res["metricas"] = {**res["metricas"], "MAE": 0.0020, "QLIKE": 0.80}
        return res

    monkeypatch.setattr(train_mod, "evaluar_holdout", _ho_peor)
    r2 = train_mod.entrenar_y_registrar(
        dev, holdout, df, feats, cfg, referencia_utc=datetime(2026, 12, 6, 11, 0, 0, tzinfo=UTC)
    )
    assert r2 is not None
    _, meta2 = r2
    assert meta2["version_registro"] == "2"
    assert meta2["promocion"] == "no_promovido"
    assert obtener_champion_actual(cfg)[0] == "1"  # type: ignore[index]
    _, meta_bundle, _ = cargar_bundle_champion(cfg.champion_dir_abs, alias_esperado="champion")
    assert meta_bundle["version"] == meta1["version"]

    # 3. Challenger que SÍ supera al @champion en MAE y QLIKE -> promovido a v3.
    def _ho_mejor(d: pd.DataFrame, h: pd.DataFrame, f: list[str], c: object) -> dict[str, object]:
        res = orig_ho(d, h, f, c)  # type: ignore[arg-type]
        res["metricas"] = {**res["metricas"], "MAE": 1e-5, "QLIKE": 1e-5}
        return res

    monkeypatch.setattr(train_mod, "evaluar_holdout", _ho_mejor)
    r3 = train_mod.entrenar_y_registrar(
        dev, holdout, df, feats, cfg, referencia_utc=datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
    )
    assert r3 is not None
    _, meta3 = r3
    assert meta3["version_registro"] == "3"
    assert meta3["promocion"] == "promovido"
    assert obtener_champion_actual(cfg)[0] == "3"  # type: ignore[index]
    _, meta_bundle3, _ = cargar_bundle_champion(cfg.champion_dir_abs, alias_esperado="champion")
    assert meta_bundle3["version"] == meta3["version"]

    # 4. Rollback manual a v1 + verificación de idempotencia al re-promover v1.
    manifest_rb = promover_version_a_champion(
        "1", cfg, referencia_utc=datetime(2026, 12, 6, 13, 0, 0, tzinfo=UTC)
    )
    assert manifest_rb["version"] == meta1["version"]
    assert obtener_champion_actual(cfg)[0] == "1"  # type: ignore[index]
    _, meta_rb, _ = cargar_bundle_champion(cfg.champion_dir_abs, alias_esperado="champion")
    assert meta_rb["version"] == meta1["version"]

    # Idempotente: volver a promover v1 no falla y conserva integridad.
    promover_version_a_champion("1", cfg)
    versiones = listar_versiones_modelo(cfg)
    assert [v.version for v in versiones] == ["3", "2", "1"]
    assert [v.version for v in versiones if v.es_champion] == ["1"]


def test_champion_vs_challenger_detecta_esquema_incompatible(tmp_path: Path) -> None:
    """Caso límite RF-2: cambio de features frena promoción automática sin romper @champion."""
    cfg = _config_aislada(tmp_path)
    df, feats = _dataset_sintetico(500)
    dev, holdout = hold_out_split(df, cfg.training.holdout_frac, cfg.training.gap_holdout)

    r1 = train_mod.entrenar_y_registrar(
        dev, holdout, df, feats, cfg, referencia_utc=datetime(2026, 12, 6, 10, 0, 0, tzinfo=UTC)
    )
    assert r1 is not None and r1[1]["promocion"] == "promovido"

    feats_recortadas = ["vol_6h", "vol_1d", "vol_1w", "vol_1m"]
    r2 = train_mod.entrenar_y_registrar(
        dev,
        holdout,
        df,
        feats_recortadas,
        cfg,
        referencia_utc=datetime(2026, 12, 6, 11, 0, 0, tzinfo=UTC),
    )
    assert r2 is not None
    assert r2[1]["promocion"] == "esquema_incompatible"
    assert obtener_champion_actual(cfg)[0] == "1"  # type: ignore[index]


def test_promover_version_rechaza_inexistente_rechazada_o_corrupta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-4: rechaza versión inexistente, corrida rechazada o artefacto sin meta.json válido."""
    cfg = _config_aislada(tmp_path)
    df, feats = _dataset_sintetico(500)
    dev, holdout = hold_out_split(df, cfg.training.holdout_frac, cfg.training.gap_holdout)

    # Crear v1 válida como @champion.
    train_mod.entrenar_y_registrar(
        dev, holdout, df, feats, cfg, referencia_utc=datetime(2026, 12, 6, 10, 0, 0, tzinfo=UTC)
    )

    with pytest.raises(ValueError, match="No existe la versión"):
        promover_version_a_champion("999", cfg)

    # Registrar una versión manualmente desde una corrida marcada `rechazado`.
    tracking_prev = mlflow.get_tracking_uri()
    mlflow.set_tracking_uri(cfg.mlflow.tracking_uri_abs)
    try:
        mlflow.set_experiment(cfg.mlflow.experiment_name)
        with mlflow.start_run(run_name="manual_rechazado") as run_rej:
            mlflow.set_tag("estado", "rechazado")
            client = mlflow.tracking.MlflowClient(tracking_uri=cfg.mlflow.tracking_uri_abs)
            mv_rej = client.create_model_version(
                cfg.training.modelo_nombre,
                source=run_rej.info.artifact_uri,
                run_id=run_rej.info.run_id,
            )
    finally:
        mlflow.set_tracking_uri(tracking_prev)

    with pytest.raises(ValueError, match="rechazado"):
        promover_version_a_champion(str(mv_rej.version), cfg)

    # Si falla la descarga/integridad de artefactos en una versión aprobada, @champion sigue en v1.
    with monkeypatch.context() as mp:
        mp.setattr(
            "mo_trading.training.registry._cargar_modelo_y_meta_de_version",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("meta.json corrupto")),
        )
        with pytest.raises(ValueError, match=r"meta\.json corrupto"):
            promover_version_a_champion("1", cfg)

    assert obtener_champion_actual(cfg) is not None
    _, meta_vigente, _ = cargar_bundle_champion(cfg.champion_dir_abs, alias_esperado="champion")
    assert (
        json.loads((cfg.champion_dir_abs / "manifest.json").read_text(encoding="utf-8"))[
            "version_registro"
        ]
        == "1"
    )
    assert meta_vigente["nombre"] == cfg.training.modelo_nombre
