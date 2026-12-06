from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mo_trading.training.bundle import (
    ARCHIVO_MANIFIESTO,
    ARCHIVO_META,
    ARCHIVO_MODELO,
    cargar_bundle_champion,
    publicar_bundle_champion,
    validar_integridad_bundle,
)
from mo_trading.training.model import construir_pipeline


def _modelo_y_meta(
    version: str = "20261206_120000", *, semilla: int = 7
) -> tuple[object, dict[str, object]]:
    rng = np.random.default_rng(semilla)
    feats = ["vol_6h", "vol_1d", "vol_1w", "vol_1m", "vol_rel"]
    X = pd.DataFrame(rng.uniform(0.002, 0.02, (80, len(feats))), columns=feats)
    y = pd.Series(0.5 * X["vol_1d"] + 0.5 * X["vol_1w"] + 0.001, name="std_futura")
    modelo = construir_pipeline(alpha=1.0).fit(X, y)
    meta: dict[str, object] = {
        "nombre": "volatilidad_btc_ridge",
        "version": version,
        "features": feats,
        "horizonte_horas": 24,
        "ventana_percentiles_dias": 365,
        "percentiles": [0.003, 0.005],
    }
    return modelo, meta


class _ModeloInvalidoCero:
    """Stub serializable para probar rechazo de predicciones no positivas en el bundle."""

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return np.zeros(len(X), dtype=np.float64)


def test_publicar_y_cargar_bundle_champion_sin_mlflow(tmp_path: Path) -> None:
    """RF-3: publica model.pkl, meta.json y manifest.json válidos sin depender de MLflow."""
    modelo, meta = _modelo_y_meta("20261206_120000")
    champion_dir = tmp_path / "models" / "champion"
    ref = datetime(2026, 12, 6, 12, 0, 5, tzinfo=UTC)

    manifest = publicar_bundle_champion(
        modelo,
        meta,
        champion_dir,
        alias="champion",
        version_registro="4",
        referencia_utc=ref,
    )

    assert (champion_dir / ARCHIVO_MODELO).is_file()
    assert (champion_dir / ARCHIVO_META).is_file()
    assert (champion_dir / ARCHIVO_MANIFIESTO).is_file()
    assert manifest["version"] == "20261206_120000"
    assert manifest["version_registro"] == "4"
    assert manifest["alias"] == "champion"
    assert manifest["fecha_promocion_utc"] == ref.isoformat()
    assert [i["name"] for i in manifest["firma"]["inputs"]] == meta["features"]

    # Carga limpia y verificación de independencia respecto a MLflow en runtime.
    mlflow_prev = sys.modules.pop("mlflow", None)
    try:
        cargado, meta_c, man_c = cargar_bundle_champion(champion_dir, alias_esperado="champion")
        assert "mlflow" not in sys.modules
    finally:
        if mlflow_prev is not None:
            sys.modules["mlflow"] = mlflow_prev

    assert meta_c["version"] == "20261206_120000"
    assert man_c == manifest
    X_muestra = pd.DataFrame([[0.005] * 5], columns=meta["features"])
    np.testing.assert_allclose(cargado.predict(X_muestra), modelo.predict(X_muestra))


def test_publicar_bundle_preserva_bundle_previo_si_falla_validacion(tmp_path: Path) -> None:
    """RF-3 / caso límite: fallo en publicación nueva nunca corrompe el bundle vigente."""
    champion_dir = tmp_path / "champion"
    modelo_ok, meta_ok = _modelo_y_meta("20261206_100000")
    publicar_bundle_champion(modelo_ok, meta_ok, champion_dir, alias="champion")

    modelo_malo = _ModeloInvalidoCero()
    meta_malo = {**meta_ok, "version": "20261206_110000"}
    with pytest.raises(ValueError, match="positiva"):
        publicar_bundle_champion(modelo_malo, meta_malo, champion_dir, alias="champion")

    # El bundle anterior permanece intacto y válido, sin directorios staging residuales.
    _, meta_vigente, manifest_vigente = cargar_bundle_champion(
        champion_dir, alias_esperado="champion"
    )
    assert meta_vigente["version"] == "20261206_100000"
    assert manifest_vigente["version"] == "20261206_100000"
    assert [p.name for p in tmp_path.iterdir()] == ["champion"]


def test_validar_integridad_bundle_detecta_corrupcion_y_manipulacion(tmp_path: Path) -> None:
    """RF-3: detecta SHA-256 alterado, firma inconsistente, alias inválido o archivo faltante."""
    champion_dir = tmp_path / "champion"
    modelo, meta = _modelo_y_meta("20261206_120000")
    publicar_bundle_champion(modelo, meta, champion_dir, alias="champion")

    # 1. Alias inesperado.
    with pytest.raises(ValueError, match="Alias"):
        validar_integridad_bundle(champion_dir, alias_esperado="prod")

    # 2. Alteración en meta.json -> SHA-256 inválido.
    ruta_meta = champion_dir / ARCHIVO_META
    meta_original = ruta_meta.read_text(encoding="utf-8")
    meta_corrupto = json.loads(meta_original)
    meta_corrupto["horizonte_horas"] = 48
    ruta_meta.write_text(json.dumps(meta_corrupto, indent=2), encoding="utf-8")
    with pytest.raises(ValueError, match=r"SHA-256 de meta\.json"):
        validar_integridad_bundle(champion_dir)
    ruta_meta.write_text(meta_original, encoding="utf-8")

    # 3. Alteración en model.pkl -> SHA-256 inválido.
    ruta_modelo = champion_dir / ARCHIVO_MODELO
    bytes_originales = ruta_modelo.read_bytes()
    ruta_modelo.write_bytes(b"corrupto")
    with pytest.raises(ValueError, match=r"SHA-256 de model\.pkl"):
        validar_integridad_bundle(champion_dir)
    ruta_modelo.write_bytes(bytes_originales)

    # 4. Firma inconsistente si faltara archivo.
    (champion_dir / ARCHIVO_MANIFIESTO).unlink()
    with pytest.raises(FileNotFoundError, match=r"manifest\.json"):
        validar_integridad_bundle(champion_dir)
