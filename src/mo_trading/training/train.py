from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import mlflow
import mlflow.sklearn
import numpy as np
import pandas as pd
from mlflow.models import infer_signature
from mlflow.tracking import MlflowClient

from mo_trading.config import CONFIG, Config
from mo_trading.training.bundle import publicar_bundle_champion
from mo_trading.training.evaluate import evaluar_holdout, walk_forward_evaluacion
from mo_trading.training.model import construir_pipeline
from mo_trading.training.registry import evaluar_candidato_contra_champion


def _asegurar_indice_utc(index: pd.Index) -> pd.DatetimeIndex:
    if not isinstance(index, pd.DatetimeIndex):
        raise ValueError("Se requiere un DatetimeIndex en UTC.")
    tz = index.tz
    if tz is None or not (tz == UTC or str(tz) in {"UTC", "Etc/UTC", "UTC+00:00"}):
        raise ValueError(f"El índice debe estar explícitamente en UTC (recibido: {tz}).")
    if index.isna().any() or index.has_duplicates or not index.is_monotonic_increasing:
        raise ValueError(
            "El índice temporal debe ser estrictamente creciente, sin NaT ni duplicados."
        )
    return index


def calcular_huella_dataset_supervisado(data: pd.DataFrame) -> str:
    """Calcula huella SHA-256 canónica del dataset supervisado (inmune a unidad `us`/`ns`)."""
    if data.empty:
        raise ValueError("No se puede calcular la huella de un dataset vacío.")
    idx = _asegurar_indice_utc(data.index)
    hasher = hashlib.sha256()
    hasher.update(",".join(str(c) for c in data.columns).encode("utf-8"))
    hasher.update(idx.tz_convert("UTC").as_unit("ns").asi8.tobytes())
    valores = np.ascontiguousarray(data.to_numpy(dtype=np.float64)) + 0.0
    hasher.update(valores.tobytes())
    return hasher.hexdigest()


def calcular_percentiles_regimen(y: pd.Series, ventana_dias: int) -> dict[str, Any]:
    """Calcula `p33`, `p66` y rejilla `p0..p100` sobre los últimos `ventana_dias` días."""
    if ventana_dias <= 0:
        raise ValueError(f"'ventana_dias' debe ser > 0 (recibido: {ventana_dias}).")
    if y.empty:
        raise ValueError("La serie objetivo está vacía; no se pueden calcular percentiles.")
    idx = _asegurar_indice_utc(y.index)
    if not np.all(np.isfinite(y.to_numpy(dtype=np.float64))):
        raise ValueError("La serie objetivo contiene valores no finitos.")

    t_max = idx.max()
    y_ventana = y.loc[idx >= (t_max - pd.Timedelta(days=ventana_dias))]
    p33, p66 = (float(v) for v in y_ventana.quantile([0.33, 0.66]).tolist())
    rejilla = [float(v) for v in y_ventana.quantile(np.linspace(0.0, 1.0, 101)).tolist()]
    cobertura_dias = float(
        (y_ventana.index.max() - y_ventana.index.min()).total_seconds() / 86400.0
    )

    return {
        "ventana_percentiles_dias": int(ventana_dias),
        "cobertura_efectiva_dias": cobertura_dias,
        "n_observaciones_ventana": len(y_ventana),
        "percentiles": [p33, p66],
        "percentiles_rejilla": rejilla,
    }


def construir_metadata(
    data: pd.DataFrame,
    feats: list[str],
    cfg: Config | None = None,
    *,
    huella_raw: str | None = None,
    referencia_utc: datetime | None = None,
) -> dict[str, Any]:
    """Construye metadatos trazables del modelo alineados al contrato de la API (RF-5)."""
    cfg_eff = cfg if cfg is not None else CONFIG
    ahora = (referencia_utc if referencia_utc is not None else datetime.now(UTC)).astimezone(UTC)

    regimen = calcular_percentiles_regimen(
        data["std_futura"], cfg_eff.training.ventana_percentiles_dias
    )
    huella_ds = calcular_huella_dataset_supervisado(data)

    return {
        "nombre": cfg_eff.training.modelo_nombre,
        "version": ahora.strftime("%Y%m%d_%H%M%S"),
        "features": list(feats),
        "horizonte_horas": cfg_eff.target.horizonte_horas,
        "ventana_percentiles_dias": regimen["ventana_percentiles_dias"],
        "cobertura_efectiva_dias": regimen["cobertura_efectiva_dias"],
        "n_observaciones_ventana": regimen["n_observaciones_ventana"],
        "percentiles": regimen["percentiles"],
        "percentiles_rejilla": regimen["percentiles_rejilla"],
        "n_observaciones": len(data),
        "fecha_entrenamiento": ahora.isoformat(),
        "dataset": {
            "inicio_utc": pd.Timestamp(data.index.min()).tz_convert("UTC").isoformat(),
            "fin_utc": pd.Timestamp(data.index.max()).tz_convert("UTC").isoformat(),
            "sha256": huella_ds,
            "sha256_raw": huella_raw,
        },
        "entrenamiento": {
            "ridge_alpha": cfg_eff.training.ridge_alpha,
            "target_transform": cfg_eff.training.target_transform,
            "min_prediccion": cfg_eff.training.min_prediccion,
            "gap_walkforward": cfg_eff.training.gap_walkforward,
            "gap_holdout": cfg_eff.training.gap_holdout,
        },
    }


def guardar_modelo(
    modelo: object,
    meta: dict[str, Any],
    models_dir: Path | None = None,
) -> tuple[Path, Path]:
    """Persiste el modelo versionado y sus metadatos localmente."""
    destino = models_dir if models_dir is not None else CONFIG.models_dir_abs
    destino.mkdir(parents=True, exist_ok=True)

    prefijo = f"{meta['nombre']}_{meta['version']}"
    ruta_modelo = destino / f"{prefijo}.pkl"
    ruta_meta = destino / f"{prefijo}_meta.json"

    joblib.dump(modelo, ruta_modelo)
    with ruta_meta.open("w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    return ruta_modelo, ruta_meta


def _registrar_parametros_corrida(
    cfg: Config,
    dev: pd.DataFrame,
    holdout: pd.DataFrame,
    data: pd.DataFrame,
    feats: list[str],
    huella_ds: str,
    huella_raw: str | None,
) -> None:
    params: dict[str, Any] = {
        "modelo_nombre": cfg.training.modelo_nombre,
        "alias_champion": cfg.training.alias_champion,
        "margen_mejora_champion": cfg.training.margen_mejora_champion,
        "alpha": cfg.training.ridge_alpha,
        "target_transform": cfg.training.target_transform,
        "min_prediccion": cfg.training.min_prediccion,
        "horizonte_horas": cfg.target.horizonte_horas,
        "n_splits_walkforward": cfg.training.n_splits_walkforward,
        "gap_walkforward": cfg.training.gap_walkforward,
        "gap_holdout": cfg.training.gap_holdout,
        "holdout_frac": cfg.training.holdout_frac,
        "min_ventanas_positivas_frac": cfg.training.min_ventanas_positivas_frac,
        "ventana_percentiles_dias": cfg.training.ventana_percentiles_dias,
        "features": ",".join(feats),
        "n_observaciones": len(data),
        "n_dev": len(dev),
        "n_holdout": len(holdout),
        "dataset_inicio_utc": pd.Timestamp(data.index.min()).tz_convert("UTC").isoformat(),
        "dataset_fin_utc": pd.Timestamp(data.index.max()).tz_convert("UTC").isoformat(),
        "dataset_sha256": huella_ds,
    }
    if huella_raw is not None:
        params["raw_sha256"] = huella_raw
    mlflow.log_params(params)


def entrenar_y_registrar(
    dev: pd.DataFrame,
    holdout: pd.DataFrame,
    data: pd.DataFrame,
    feats: list[str],
    cfg: Config | None = None,
    *,
    huella_raw: str | None = None,
    referencia_utc: datetime | None = None,
) -> tuple[object, dict[str, Any]] | None:
    """Orquesta walk-forward -> hold-out -> Champion vs Challenger -> registro y bundle."""
    cfg_eff = cfg if cfg is not None else CONFIG
    ahora = (referencia_utc if referencia_utc is not None else datetime.now(UTC)).astimezone(UTC)
    huella_ds = calcular_huella_dataset_supervisado(data)

    tracking_anterior = mlflow.get_tracking_uri()
    mlflow.set_tracking_uri(cfg_eff.mlflow.tracking_uri_abs)
    mlflow.set_experiment(cfg_eff.mlflow.experiment_name)
    try:
        run_name = f"{cfg_eff.training.modelo_nombre}_{ahora:%Y%m%d_%H%M%S}"
        with mlflow.start_run(run_name=run_name):
            _registrar_parametros_corrida(cfg_eff, dev, holdout, data, feats, huella_ds, huella_raw)

            # 1. Walk-forward con purga temporal
            reporte_wf = walk_forward_evaluacion(
                dev,
                feats,
                cfg_eff.training,
                horizonte_horas=cfg_eff.target.horizonte_horas,
            )
            mlflow.log_metric("frac_ventanas_ganadas", reporte_wf["frac_ventanas_ganadas"])
            for clave, valor in reporte_wf["resumen"].items():
                mlflow.log_metric(f"wf_{clave}", valor)
            for _, row in reporte_wf["detalle"].iterrows():
                ventana = int(row["ventana"])
                for col in reporte_wf["detalle"].columns:
                    if col != "ventana":
                        mlflow.log_metric(f"{col}_ventana_{ventana}", float(row[col]))

            if not reporte_wf["aprobado"]:
                mlflow.set_tags({"estado": "rechazado", "motivo_rechazo": "walk_forward"})
                print("Modelo NO pasó la puerta de aceptación en walk-forward.")
                return None

            # 2. Hold-out: entrenado SOLO con dev, evaluado una única vez
            reporte_ho = evaluar_holdout(dev, holdout, feats, cfg_eff.training)
            for clave, valor in reporte_ho["metricas"].items():
                mlflow.log_metric(f"{clave}_holdout", valor)

            if not reporte_ho["aprobado"]:
                mlflow.set_tags({"estado": "rechazado", "motivo_rechazo": "holdout"})
                print("Modelo NO pasó la puerta de aceptación en hold-out (MAE y QLIKE vs vol_1d).")
                return None

            # 3. Champion vs Challenger sobre el mismo hold-out actual
            res_cc = evaluar_candidato_contra_champion(
                reporte_ho.get("modelo"),
                holdout,
                feats,
                reporte_ho["metricas"],
                cfg_eff,
            )
            if res_cc.metricas_champion is not None:
                for clave, valor in res_cc.metricas_champion.items():
                    mlflow.log_metric(f"{clave}_champion_holdout", valor)

            # 4. Modelo candidato final entrenado con todo el conjunto supervisado limpio
            meta = construir_metadata(
                data,
                feats,
                cfg_eff,
                huella_raw=huella_raw,
                referencia_utc=ahora,
            )
            modelo_final = construir_pipeline(cfg_eff.training)
            modelo_final.fit(data[feats], data["std_futura"])

            muestra_firma = data[feats].iloc[: min(5, len(data))]
            firma = infer_signature(muestra_firma, modelo_final.predict(muestra_firma))

            model_info = mlflow.sklearn.log_model(
                modelo_final,
                name="modelo",
                registered_model_name=cfg_eff.training.modelo_nombre,
                signature=firma,
                skops_trusted_types=["mo_trading.training.model.ModeloVolatilidad"],
            )
            version_registro = str(model_info.registered_model_version)

            mlflow.log_dict(meta, "meta.json")
            mlflow.set_tags(
                {
                    "estado": "aprobado",
                    "promocion": res_cc.decision,
                    "es_bootstrap": str(res_cc.es_bootstrap).lower(),
                }
            )
            guardar_modelo(modelo_final, meta, models_dir=cfg_eff.models_dir_abs)

            if res_cc.decision == "promovido":
                publicar_bundle_champion(
                    modelo_final,
                    meta,
                    cfg_eff.champion_dir_abs,
                    alias=cfg_eff.training.alias_champion,
                    version_registro=version_registro,
                    referencia_utc=ahora,
                )
                client = MlflowClient(tracking_uri=cfg_eff.mlflow.tracking_uri_abs)
                client.set_registered_model_alias(
                    cfg_eff.training.modelo_nombre,
                    cfg_eff.training.alias_champion,
                    version_registro,
                )
                print(
                    f"Modelo aprobado y promovido a @{cfg_eff.training.alias_champion} "
                    f"(v{version_registro}): {meta['nombre']} ({meta['version']})"
                )
            else:
                print(f"Modelo aprobado pero {res_cc.decision}: {res_cc.motivo}")

            meta_salida = {
                **meta,
                "version_registro": version_registro,
                "promocion": res_cc.decision,
            }
            return modelo_final, meta_salida
    finally:
        mlflow.set_tracking_uri(tracking_anterior)
