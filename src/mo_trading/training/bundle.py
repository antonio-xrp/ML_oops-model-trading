from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from mo_trading.config import CONFIG

ARCHIVO_MODELO = "model.pkl"
ARCHIVO_META = "meta.json"
ARCHIVO_MANIFIESTO = "manifest.json"


def calcular_sha256_archivo(ruta: Path) -> str:
    """Calcula el digest SHA-256 hexadecimal de un archivo en disco."""
    hasher = hashlib.sha256()
    with ruta.open("rb") as fh:
        for bloque in iter(lambda: fh.read(65536), b""):
            hasher.update(bloque)
    return hasher.hexdigest()


def construir_firma_modelo(feats: list[str]) -> dict[str, Any]:
    """Construye la firma explícita de entrada/salida esperada del modelo."""
    if not feats:
        raise ValueError("La firma del modelo requiere al menos una feature.")
    return {
        "inputs": [{"name": nombre, "dtype": "float64"} for nombre in feats],
        "output": {"name": "std_futura", "dtype": "float64", "min_exclusive": 0.0},
    }


def construir_manifiesto_bundle(
    meta: dict[str, Any],
    *,
    alias: str,
    sha256_modelo: str,
    sha256_meta: str,
    version_registro: str | None = None,
    referencia_utc: datetime | None = None,
) -> dict[str, Any]:
    """Construye el manifiesto determinístico de integridad para el bundle activo."""
    if not alias.strip():
        raise ValueError("El alias del manifiesto no puede estar vacío.")
    ahora = (referencia_utc if referencia_utc is not None else datetime.now(UTC)).astimezone(UTC)
    feats = list(meta["features"])
    return {
        "nombre": meta["nombre"],
        "version": meta["version"],
        "version_registro": version_registro,
        "alias": alias,
        "fecha_promocion_utc": ahora.isoformat(),
        "firma": construir_firma_modelo(feats),
        "artefactos": {
            "modelo": {"archivo": ARCHIVO_MODELO, "sha256": sha256_modelo},
            "meta": {"archivo": ARCHIVO_META, "sha256": sha256_meta},
        },
    }


def _cargar_json(ruta: Path, descripcion: str) -> dict[str, Any]:
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"No se pudo leer {descripcion} ({ruta}): {exc}") from exc
    if not isinstance(datos, dict):
        raise ValueError(f"{descripcion} debe ser un objeto JSON válido.")
    return datos


def validar_integridad_bundle(
    bundle_dir: Path,
    *,
    alias_esperado: str | None = None,
) -> tuple[Any, dict[str, Any], dict[str, Any]]:
    """Valida existencia, huellas SHA-256, firma, cargabilidad y positividad `> 0`."""
    if not bundle_dir.is_dir():
        raise FileNotFoundError(f"No existe el directorio del bundle: {bundle_dir}")

    ruta_modelo = bundle_dir / ARCHIVO_MODELO
    ruta_meta = bundle_dir / ARCHIVO_META
    ruta_manifiesto = bundle_dir / ARCHIVO_MANIFIESTO
    for ruta in (ruta_modelo, ruta_meta, ruta_manifiesto):
        if not ruta.is_file():
            raise FileNotFoundError(f"Falta archivo requerido en el bundle: {ruta}")

    meta = _cargar_json(ruta_meta, "meta.json")
    manifest = _cargar_json(ruta_manifiesto, "manifest.json")

    for clave in ("nombre", "version", "features", "percentiles", "horizonte_horas"):
        if clave not in meta:
            raise ValueError(f"Falta clave obligatoria '{clave}' en meta.json.")
    for clave in ("nombre", "version", "alias", "firma", "artefactos"):
        if clave not in manifest:
            raise ValueError(f"Falta clave obligatoria '{clave}' en manifest.json.")

    if meta["nombre"] != manifest["nombre"] or meta["version"] != manifest["version"]:
        raise ValueError("Inconsistencia de nombre/versión entre meta.json y manifest.json.")
    if alias_esperado is not None and manifest["alias"] != alias_esperado:
        raise ValueError(
            f"Alias del bundle inválido: esperado {alias_esperado!r}, actual {manifest['alias']!r}."
        )

    artefactos = manifest["artefactos"]
    sha_modelo_real = calcular_sha256_archivo(ruta_modelo)
    sha_meta_real = calcular_sha256_archivo(ruta_meta)
    if sha_modelo_real != artefactos.get("modelo", {}).get("sha256"):
        raise ValueError("Huella SHA-256 de model.pkl no coincide con manifest.json.")
    if sha_meta_real != artefactos.get("meta", {}).get("sha256"):
        raise ValueError("Huella SHA-256 de meta.json no coincide con manifest.json.")

    feats = list(meta["features"])
    inputs_firma = [item.get("name") for item in manifest["firma"].get("inputs", [])]
    if not feats or inputs_firma != feats:
        raise ValueError(
            f"Firma de entrada incompatible con meta.json: firma={inputs_firma}, meta={feats}."
        )

    try:
        modelo = joblib.load(ruta_modelo)
    except Exception as exc:
        raise ValueError(f"Error al cargar model.pkl del bundle: {exc}") from exc
    if not hasattr(modelo, "predict"):
        raise ValueError("El objeto cargado en model.pkl no implementa `.predict()`.")

    muestra = pd.DataFrame([[0.005] * len(feats)], columns=feats)
    pred = np.asarray(modelo.predict(muestra), dtype=np.float64)
    if pred.shape != (1,) or not np.all(np.isfinite(pred)) or not np.all(pred > 0.0):
        raise ValueError(
            f"El modelo del bundle falló la verificación de predicción positiva (> 0): {pred!r}."
        )

    return modelo, meta, manifest


def publicar_bundle_champion(
    modelo: object,
    meta: dict[str, Any],
    champion_dir: Path | None = None,
    *,
    alias: str | None = None,
    version_registro: str | None = None,
    referencia_utc: datetime | None = None,
) -> dict[str, Any]:
    """Publica el bundle activo de forma atómica; conserva el bundle previo ante fallos."""
    destino = champion_dir if champion_dir is not None else CONFIG.champion_dir_abs
    alias_eff = alias if alias is not None else CONFIG.training.alias_champion
    destino.parent.mkdir(parents=True, exist_ok=True)

    staging = Path(tempfile.mkdtemp(dir=destino.parent, prefix=f".staging_{destino.name}_"))
    backup: Path | None = None
    try:
        ruta_modelo = staging / ARCHIVO_MODELO
        ruta_meta = staging / ARCHIVO_META
        ruta_manifiesto = staging / ARCHIVO_MANIFIESTO

        joblib.dump(modelo, ruta_modelo)
        ruta_meta.write_text(json.dumps(meta, indent=2), encoding="utf-8")

        manifest = construir_manifiesto_bundle(
            meta,
            alias=alias_eff,
            sha256_modelo=calcular_sha256_archivo(ruta_modelo),
            sha256_meta=calcular_sha256_archivo(ruta_meta),
            version_registro=version_registro,
            referencia_utc=referencia_utc,
        )
        ruta_manifiesto.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        # Validación completa antes de reemplazar el bundle activo.
        validar_integridad_bundle(staging, alias_esperado=alias_eff)

        if destino.exists():
            backup = Path(tempfile.mkdtemp(dir=destino.parent, prefix=f".backup_{destino.name}_"))
            shutil.rmtree(backup)
            destino.rename(backup)
            try:
                staging.rename(destino)
            except Exception:
                if not destino.exists() and backup.exists():
                    backup.rename(destino)
                raise
            shutil.rmtree(backup, ignore_errors=True)
        else:
            staging.rename(destino)

        return manifest
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def cargar_bundle_champion(
    champion_dir: Path | None = None,
    *,
    alias_esperado: str | None = None,
) -> tuple[Any, dict[str, Any], dict[str, Any]]:
    """Carga y verifica el bundle activo en disco sin depender de MLflow."""
    destino = champion_dir if champion_dir is not None else CONFIG.champion_dir_abs
    return validar_integridad_bundle(destino, alias_esperado=alias_esperado)
