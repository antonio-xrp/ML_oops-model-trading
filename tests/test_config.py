from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from mo_trading.config import DEFAULT_CONFIG_PATH, ENV_CONFIG_VAR, PROJECT_ROOT, cargar_config


def test_cargar_config_por_defecto() -> None:
    """La configuración principal debe cargar y validar todos los bloques requeridos."""
    cfg = cargar_config()

    assert cfg.data.exchange_id == "binance"
    assert cfg.data.symbol == "BTC/USDT"
    assert cfg.data.timeframe == "1h"
    assert cfg.data.max_gap_horas == 1
    assert cfg.data.limite_por_request == 1000
    assert cfg.data.max_reintentos == 3
    assert cfg.data.backoff_base_segundos == 1.0
    assert cfg.target.horizonte_horas == 24
    assert cfg.training.modelo_nombre == "volatilidad_btc_ridge"
    assert cfg.training.alias_champion == "champion"
    assert cfg.training.margen_mejora_champion == 0.0
    assert cfg.training.champion_dir == Path("models/champion")
    assert cfg.champion_dir_abs == PROJECT_ROOT / "models/champion"
    assert cfg.training.target_transform == "none"
    assert cfg.training.min_prediccion == 1.0e-6
    assert cfg.training.gap_walkforward == 24
    assert cfg.training.gap_holdout == 24
    assert cfg.training.ventana_percentiles_dias == 365
    assert cfg.inference.min_velas_requeridas >= 720
    assert cfg.features.nombres == ["vol_6h", "vol_1d", "vol_1w", "vol_1m", "vol_rel"]
    assert cfg.features.ventanas_volatilidad_horas == {
        "vol_6h": 6,
        "vol_1d": 24,
        "vol_1w": 168,
        "vol_1m": 720,
    }
    assert cfg.features.ventana_volumen_horas == 20
    assert cfg.features.cobertura_minima == 0.9


def test_rutas_absolutas_se_resuelven_contra_project_root() -> None:
    """Las rutas relativas del YAML deben anclarse a PROJECT_ROOT."""
    cfg = cargar_config()

    assert cfg.data.raw_path_abs == PROJECT_ROOT / cfg.data.raw_path
    assert cfg.data.processed_path_abs == PROJECT_ROOT / cfg.data.processed_path
    assert cfg.models_dir_abs == PROJECT_ROOT / cfg.models_dir
    assert cfg.mlflow.tracking_uri_abs == f"sqlite:///{PROJECT_ROOT / 'mlflow.db'}"


def test_cargar_config_desde_variable_entorno(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MO_TRADING_CONFIG debe permitir sobreescribir la ruta del archivo de configuración."""
    with DEFAULT_CONFIG_PATH.open(encoding="utf-8") as fh:
        datos = yaml.safe_load(fh)
    datos["data"]["symbol"] = "BTC/USDT"
    datos["training"]["ridge_alpha"] = 2.5

    archivo_custom = tmp_path / "custom_config.yaml"
    with archivo_custom.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(datos, fh)

    monkeypatch.setenv(ENV_CONFIG_VAR, str(archivo_custom))
    cfg = cargar_config()

    assert cfg.training.ridge_alpha == 2.5


def test_cargar_config_archivo_inexistente_lanza_error(tmp_path: Path) -> None:
    """Debe fallar explícitamente si la ruta indicada no existe."""
    with pytest.raises(FileNotFoundError):
        cargar_config(tmp_path / "no_existe.yaml")


@pytest.mark.parametrize(
    ("seccion", "clave", "valor_invalido"),
    [
        ("target", "horizonte_horas", 0),
        ("target", "horizonte_horas", 1),
        ("training", "holdout_frac", 1.0),
        ("training", "gap_holdout", -1),
        ("training", "gap_holdout", 23),
        ("training", "gap_walkforward", 23),
        ("training", "modelo_nombre", ""),
        ("training", "alias_champion", ""),
        ("training", "margen_mejora_champion", -0.01),
        ("training", "target_transform", "sqrt"),
        ("training", "min_prediccion", 0.0),
        ("training", "ridge_alpha", 0.0),
        ("data", "max_gap_horas", 0),
        ("data", "limite_por_request", 0),
        ("data", "limite_por_request", 1001),
        ("data", "max_reintentos", -1),
        ("data", "backoff_base_segundos", -0.1),
        ("inference", "min_velas_requeridas", 0),
        ("features", "nombres", []),
        ("features", "nombres", ["vol_6h", "vol_6h", "vol_1d", "vol_1w", "vol_1m", "vol_rel"]),
        ("features", "nombres", ["vol_6h", "vol_1d", "vol_1w", "vol_rel"]),
        (
            "features",
            "ventanas_volatilidad_horas",
            {"vol_6h": 1, "vol_1d": 24, "vol_1w": 168, "vol_1m": 720},
        ),
        ("features", "ventana_volumen_horas", 0),
        ("features", "cobertura_minima", 0.0),
        ("features", "cobertura_minima", 1.01),
    ],
)
def test_config_rechaza_parametros_invalidos(
    tmp_path: Path, seccion: str, clave: str, valor_invalido: object
) -> None:
    """Pydantic debe rechazar parámetros fuera de dominio."""
    with DEFAULT_CONFIG_PATH.open(encoding="utf-8") as fh:
        datos = yaml.safe_load(fh)
    datos[seccion][clave] = valor_invalido

    archivo_invalido = tmp_path / "invalido.yaml"
    with archivo_invalido.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(datos, fh)

    with pytest.raises(ValidationError):
        cargar_config(archivo_invalido)
