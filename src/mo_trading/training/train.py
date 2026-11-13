from __future__ import annotations

import json
from datetime import UTC, datetime

import joblib
import mlflow
import mlflow.sklearn
import pandas as pd
from sklearn.metrics import mean_absolute_error, r2_score

from mo_trading.config import CONFIG
from mo_trading.training.evaluate import walk_forward_evaluacion
from mo_trading.training.model import construir_pipeline

# Metada informe API


def _construir_metadata(data: pd.DataFrame, feats: list[str]) -> dict:
    """Metadata descriptiva del modelo, derivada de los datos de entrenamiento."""
    y = data["std_futura"]
    return {
        "nombre": "volatilidad_ridge",
        "version": datetime.now(UTC).strftime("%Y%m%d_%H%M%S"),
        "features": feats,
        "percentiles": y.quantile([0.33, 0.66]).tolist(),
        "horizonte_horas": CONFIG.target.horizonte_horas,
        "n_observaciones": len(data),
        "fecha_entrenamiento": datetime.now(UTC).isoformat(),
    }


def guardar_modelo(modelo, meta: dict) -> None:
    """Persiste el modelo y su metadata localmente (lo que la API carga en runtime)."""
    models_dir = CONFIG.models_dir_abs

    models_dir.mkdir(parents=True, exist_ok=True)

    version = meta["version"]
    joblib.dump(modelo, models_dir / f"volatilidad_ridge_{version}.pkl")

    with open(models_dir / f"volatilidad_ridge_{version}_meta.json", "w") as fh:
        json.dump(meta, fh, indent=2)


def entrenar_y_registrar(
    dev: pd.DataFrame, holdout: pd.DataFrame, data: pd.DataFrame, feats: list[str]
) -> tuple[object, dict] | None:
    """Orquesta el flujo completo: walk-forward -> puerta -> hold-out -> modelo final.

    Registra cada paso en MLflow. Si el modelo es aprobado, lo persiste
    también localmente para que la API lo cargue sin depender de un
    servidor MLflow en runtime.
    """
    mlflow.set_tracking_uri(CONFIG.mlflow.tracking_uri_abs)
    mlflow.set_experiment(CONFIG.mlflow.experiment_name)

    with mlflow.start_run(
        run_name=f"volatilidad_ridge_{datetime.now(UTC):%Y%m%d_%H%M%S}"
    ):

    # Parámetros que se usa en el modelo
        mlflow.log_params(
            {
                "alpha": CONFIG.training.ridge_alpha,
                "horizonte_horas": CONFIG.target.horizonte_horas,
                "features": feats,
            }
        )

        # 1. Walk-forward
        reporte = walk_forward_evaluacion(dev, feats)
        mlflow.log_metric("frac_ventanas_ganadas", reporte["frac_ventanas_ganadas"])
        
        for _, row in reporte["detalle"].iterrows():
            mlflow.log_metric(f"MAE_ventana_{int(row['ventana'])}", row["MAE"])

        if not reporte["aprobado"]:
            mlflow.set_tag("estado", "rechazado")
            print("Modelo NO pasó la puerta de aceptación.")
            return None

        # 2. Hold-out: modelo entrenado SOLO con dev, evaluado una única vez
        modelo_dev = construir_pipeline()
        modelo_dev.fit(dev[feats], dev["std_futura"])
        pred_holdout = modelo_dev.predict(holdout[feats])

        mae_holdout = mean_absolute_error(holdout["std_futura"], pred_holdout)
        r2_holdout = r2_score(holdout["std_futura"], pred_holdout)
        mlflow.log_metric("MAE_holdout", mae_holdout)
        mlflow.log_metric("R2_holdout", r2_holdout)

        # 3. Modelo final: entrenado con TODO (dev + holdout)
        meta = _construir_metadata(data, feats)
        modelo_final = construir_pipeline()
        modelo_final.fit(data[feats], data["std_futura"])

        mlflow.sklearn.log_model(
            modelo_final, name="modelo", registered_model_name="volatilidad_btc_ridge"
        )

        mlflow.log_dict(meta, "meta.json")
        mlflow.set_tag("estado", "aprobado")

        # 4. Persistencia local
        guardar_modelo(modelo_final, meta)

        print(f"Modelo aprobado y guardado: {meta['version']}")
        return modelo_final, meta
