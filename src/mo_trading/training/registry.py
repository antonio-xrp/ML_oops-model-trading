from __future__ import annotations

import json
import math
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import mlflow
import mlflow.sklearn
import numpy as np
import pandas as pd
from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient

from mo_trading.config import CONFIG, Config
from mo_trading.training.baselines import baseline_naive
from mo_trading.training.bundle import publicar_bundle_champion
from mo_trading.training.evaluate import evaluar_contra_baseline

DecisionPromocion = Literal["promovido", "no_promovido", "esquema_incompatible"]


@dataclass(frozen=True)
class ResultadoChampionChallenger:
    """Resultado determinístico de la comparación entre candidato y `@champion` vigente."""

    decision: DecisionPromocion
    es_bootstrap: bool
    metricas_challenger: dict[str, float]
    metricas_champion: dict[str, float] | None
    version_champion_previa: str | None
    motivo: str


@dataclass(frozen=True)
class InfoVersionModelo:
    """Resumen trazable de una versión registrada en MLflow Registry."""

    version: str
    run_id: str
    estado: str
    promocion: str | None
    es_champion: bool
    version_artefacto: str | None
    fecha_creacion_utc: str
    mae_holdout: float | None
    qlike_holdout: float | None
    features: list[str]


def verificar_compatibilidad_esquema(
    feats_champion: Sequence[str], feats_actuales: Sequence[str]
) -> bool:
    """Exige igualdad exacta de nombres y orden entre el esquema del `@champion` y el actual."""
    return list(feats_champion) == list(feats_actuales)


def evaluar_champion_vs_challenger(
    metricas_challenger: Mapping[str, float],
    metricas_champion: Mapping[str, float],
    margen: float = 0.0,
) -> bool:
    """Retorna True solo si el candidato supera al `@champion` en `MAE` y `QLIKE`."""
    if margen < 0.0 or not math.isfinite(margen):
        raise ValueError(f"'margen' debe ser finito y >= 0 (recibido: {margen}).")

    for nombre, m in (("challenger", metricas_challenger), ("champion", metricas_champion)):
        for clave in ("MAE", "QLIKE"):
            if clave not in m or not math.isfinite(float(m[clave])):
                raise ValueError(f"Falta métrica finita '{clave}' para {nombre}.")

    mae_ch = float(metricas_challenger["MAE"])
    mae_cmp = float(metricas_champion["MAE"])
    qlike_ch = float(metricas_challenger["QLIKE"])
    qlike_cmp = float(metricas_champion["QLIKE"])

    if margen == 0.0:
        return mae_ch < mae_cmp and qlike_ch < qlike_cmp
    return (mae_cmp - mae_ch) >= margen and (qlike_cmp - qlike_ch) >= margen


def _descargar_meta_de_run(client: MlflowClient, run_id: str) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp_dir:
        ruta_meta = Path(client.download_artifacts(run_id, "meta.json", dst_path=tmp_dir))
        return json.loads(ruta_meta.read_text(encoding="utf-8"))


def _cargar_modelo_y_meta_de_version(
    client: MlflowClient, mv: Any, cfg: Config
) -> tuple[Any, dict[str, Any]]:
    tracking_anterior = mlflow.get_tracking_uri()
    mlflow.set_tracking_uri(cfg.mlflow.tracking_uri_abs)
    try:
        try:
            meta = _descargar_meta_de_run(client, mv.run_id)
        except Exception as exc:
            raise ValueError(
                f"La versión {mv.version} (run_id={mv.run_id}) carece de 'meta.json' válido: {exc}"
            ) from exc

        for clave in ("nombre", "version", "features", "percentiles", "horizonte_horas"):
            if clave not in meta:
                raise ValueError(
                    f"El 'meta.json' de la versión {mv.version} no contiene '{clave}'."
                )

        try:
            modelo = mlflow.sklearn.load_model(mv.source)
        except Exception as exc:
            raise ValueError(
                f"No se pudo cargar el artefacto del modelo v{mv.version}: {exc}"
            ) from exc

        feats = list(meta["features"])
        muestra = pd.DataFrame([[0.005] * len(feats)], columns=feats)
        pred = np.asarray(modelo.predict(muestra), dtype=np.float64)
        if pred.shape != (1,) or not np.all(np.isfinite(pred)) or not np.all(pred > 0.0):
            raise ValueError(
                f"La versión {mv.version} falló la validación de predicción > 0: {pred!r}."
            )

        return modelo, meta
    finally:
        mlflow.set_tracking_uri(tracking_anterior)


def obtener_champion_actual(cfg: Config | None = None) -> tuple[str, Any, dict[str, Any]] | None:
    """Obtiene `(version_registro, modelo, meta)` del `@champion` vigente, o `None` si no hay."""
    cfg_eff = cfg if cfg is not None else CONFIG
    client = MlflowClient(tracking_uri=cfg_eff.mlflow.tracking_uri_abs)
    try:
        mv = client.get_model_version_by_alias(
            cfg_eff.training.modelo_nombre, cfg_eff.training.alias_champion
        )
    except MlflowException:
        return None

    modelo, meta = _cargar_modelo_y_meta_de_version(client, mv, cfg_eff)
    return str(mv.version), modelo, meta


def evaluar_candidato_contra_champion(
    modelo_dev: Any,
    holdout: pd.DataFrame,
    feats: list[str],
    metricas_candidato_ho: dict[str, float],
    cfg: Config | None = None,
) -> ResultadoChampionChallenger:
    """Compara al candidato (`modelo_dev`) contra el `@champion` vigente sobre el mismo hold-out."""
    cfg_eff = cfg if cfg is not None else CONFIG
    champion_actual = obtener_champion_actual(cfg_eff)

    if champion_actual is None:
        return ResultadoChampionChallenger(
            decision="promovido",
            es_bootstrap=True,
            metricas_challenger=metricas_candidato_ho,
            metricas_champion=None,
            version_champion_previa=None,
            motivo=f"Sin @{cfg_eff.training.alias_champion} previo (bootstrap inicial).",
        )

    version_champ, modelo_champ, meta_champ = champion_actual
    feats_champ = list(meta_champ["features"])
    if not verificar_compatibilidad_esquema(feats_champ, feats):
        return ResultadoChampionChallenger(
            decision="esquema_incompatible",
            es_bootstrap=False,
            metricas_challenger=metricas_candidato_ho,
            metricas_champion=None,
            version_champion_previa=version_champ,
            motivo=(
                f"Esquema incompatible con @{cfg_eff.training.alias_champion} v{version_champ}: "
                f"champion={feats_champ}, actual={feats}."
            ),
        )

    pred_champ = modelo_champ.predict(holdout[feats])
    metricas_champ = evaluar_contra_baseline(
        holdout["std_futura"],
        pred_champ,
        baseline_naive(holdout),
    )

    _ = modelo_dev  # El desempeño del candidato ya fue evaluado sobre `holdout` con `modelo_dev`.
    gana = evaluar_champion_vs_challenger(
        metricas_candidato_ho,
        metricas_champ,
        margen=cfg_eff.training.margen_mejora_champion,
    )
    if gana:
        return ResultadoChampionChallenger(
            decision="promovido",
            es_bootstrap=False,
            metricas_challenger=metricas_candidato_ho,
            metricas_champion=metricas_champ,
            version_champion_previa=version_champ,
            motivo=(
                f"Candidato supera a @{cfg_eff.training.alias_champion} v{version_champ} en "
                f"MAE ({metricas_candidato_ho['MAE']:.6f} < {metricas_champ['MAE']:.6f}) y "
                f"QLIKE ({metricas_candidato_ho['QLIKE']:.4f} < {metricas_champ['QLIKE']:.4f})."
            ),
        )

    return ResultadoChampionChallenger(
        decision="no_promovido",
        es_bootstrap=False,
        metricas_challenger=metricas_candidato_ho,
        metricas_champion=metricas_champ,
        version_champion_previa=version_champ,
        motivo=(
            f"Candidato no supera a @{cfg_eff.training.alias_champion} v{version_champ} en ambos "
            f"criterios (MAE={metricas_candidato_ho['MAE']:.6f} vs {metricas_champ['MAE']:.6f}, "
            f"QLIKE={metricas_candidato_ho['QLIKE']:.4f} vs {metricas_champ['QLIKE']:.4f})."
        ),
    )


def promover_version_a_champion(
    version_registro: str,
    cfg: Config | None = None,
    *,
    referencia_utc: datetime | None = None,
) -> dict[str, Any]:
    """Promueve o revierte manualmente `@champion` a una versión aprobada y actualiza el bundle."""
    cfg_eff = cfg if cfg is not None else CONFIG
    version_str = str(version_registro).strip()
    if not version_str:
        raise ValueError("Debe especificarse una versión de registro válida.")

    client = MlflowClient(tracking_uri=cfg_eff.mlflow.tracking_uri_abs)
    try:
        mv = client.get_model_version(cfg_eff.training.modelo_nombre, version_str)
    except MlflowException as exc:
        raise ValueError(
            f"No existe la versión {version_str!r} de '{cfg_eff.training.modelo_nombre}'."
        ) from exc

    run = client.get_run(mv.run_id)
    estado = run.data.tags.get("estado", "desconocido")
    if estado != "aprobado":
        raise ValueError(
            f"La versión {version_str} no puede promoverse porque su estado es {estado!r}."
        )

    modelo, meta = _cargar_modelo_y_meta_de_version(client, mv, cfg_eff)
    manifest = publicar_bundle_champion(
        modelo,
        meta,
        cfg_eff.champion_dir_abs,
        alias=cfg_eff.training.alias_champion,
        version_registro=str(mv.version),
        referencia_utc=referencia_utc,
    )
    client.set_registered_model_alias(
        cfg_eff.training.modelo_nombre, cfg_eff.training.alias_champion, str(mv.version)
    )
    client.set_tag(mv.run_id, "promocion", "promovido")
    return manifest


def listar_versiones_modelo(
    cfg: Config | None = None, *, solo_aprobadas: bool = True
) -> list[InfoVersionModelo]:
    """Lista versiones registradas de `modelo_nombre` identificando cuál posee `@champion`."""
    cfg_eff = cfg if cfg is not None else CONFIG
    client = MlflowClient(tracking_uri=cfg_eff.mlflow.tracking_uri_abs)
    try:
        mvs = client.search_model_versions(f"name='{cfg_eff.training.modelo_nombre}'")
    except MlflowException:
        return []

    version_champion: str | None = None
    try:
        mv_champ = client.get_model_version_by_alias(
            cfg_eff.training.modelo_nombre, cfg_eff.training.alias_champion
        )
        version_champion = str(mv_champ.version)
    except MlflowException:
        version_champion = None

    resultado: list[InfoVersionModelo] = []
    for mv in sorted(mvs, key=lambda item: int(item.version), reverse=True):
        run = client.get_run(mv.run_id)
        tags = run.data.tags
        estado = tags.get("estado", "desconocido")
        if solo_aprobadas and estado != "aprobado":
            continue

        feats_raw = run.data.params.get("features", "")
        feats = [f for f in feats_raw.split(",") if f] if feats_raw else []
        version_artefacto: str | None = None
        try:
            meta_run = _descargar_meta_de_run(client, mv.run_id)
            version_artefacto = str(meta_run["version"]) if "version" in meta_run else None
            if not feats and isinstance(meta_run.get("features"), list):
                feats = [str(f) for f in meta_run["features"]]
        except Exception:
            version_artefacto = None

        creado_ms = int(mv.creation_timestamp)
        fecha_utc = datetime.fromtimestamp(creado_ms / 1000.0, tz=UTC).isoformat()
        metrics = run.data.metrics
        resultado.append(
            InfoVersionModelo(
                version=str(mv.version),
                run_id=str(mv.run_id),
                estado=estado,
                promocion=tags.get("promocion"),
                es_champion=(str(mv.version) == version_champion),
                version_artefacto=version_artefacto,
                fecha_creacion_utc=fecha_utc,
                mae_holdout=float(metrics["MAE_holdout"]) if "MAE_holdout" in metrics else None,
                qlike_holdout=(
                    float(metrics["QLIKE_holdout"]) if "QLIKE_holdout" in metrics else None
                ),
                features=feats,
            )
        )
    return resultado
