from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, model_validator

TargetTransform = Literal["none", "log", "log_smearing"]

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "config.yaml"
ENV_CONFIG_VAR = "MO_TRADING_CONFIG"


def _resolver_ruta(ruta: Path) -> Path:
    """Devuelve `ruta` absoluta; si es relativa, la ancla a `PROJECT_ROOT`."""
    return ruta if ruta.is_absolute() else PROJECT_ROOT / ruta


class DataConfig(BaseModel):
    exchange_id: str = Field(min_length=1)
    raw_path: Path
    processed_path: Path
    symbol: str = Field(min_length=1)
    timeframe: str = Field(min_length=1)
    desde: str = Field(min_length=1)
    max_gap_horas: int = Field(ge=1)
    limite_por_request: int = Field(ge=1, le=1000)
    max_reintentos: int = Field(ge=0)
    backoff_base_segundos: float = Field(ge=0.0)

    @property
    def raw_path_abs(self) -> Path:
        return _resolver_ruta(self.raw_path)

    @property
    def processed_path_abs(self) -> Path:
        return _resolver_ruta(self.processed_path)


class TargetConfig(BaseModel):
    horizonte_horas: int = Field(ge=2)


class FeaturesConfig(BaseModel):
    nombres: list[str] = Field(min_length=1)
    ventanas_volatilidad_horas: dict[str, int] = Field(min_length=1)
    ventana_volumen_horas: int = Field(ge=1)
    cobertura_minima: float = Field(gt=0.0, le=1.0)

    @model_validator(mode="after")
    def _validar_coherencia(self) -> FeaturesConfig:
        if len(set(self.nombres)) != len(self.nombres):
            raise ValueError("'features.nombres' no puede contener nombres duplicados.")
        for nombre, ventana in self.ventanas_volatilidad_horas.items():
            if ventana < 2:
                raise ValueError(
                    f"La ventana de volatilidad '{nombre}' debe ser >= 2h (recibido: {ventana})."
                )
        esperadas = set(self.ventanas_volatilidad_horas) | {"vol_rel"}
        if set(self.nombres) != esperadas:
            raise ValueError(
                "'features.nombres' debe coincidir exactamente con "
                f"ventanas_volatilidad_horas + 'vol_rel' (esperadas={sorted(esperadas)}, "
                f"recibidas={self.nombres})."
            )
        return self


class TrainingConfig(BaseModel):
    modelo_nombre: str = Field(min_length=1)
    alias_champion: str = Field(min_length=1)
    margen_mejora_champion: float = Field(ge=0.0)
    champion_dir: Path
    ridge_alpha: float = Field(gt=0)
    target_transform: TargetTransform
    min_prediccion: float = Field(gt=0.0)
    n_splits_walkforward: int = Field(gt=1)
    gap_walkforward: int = Field(ge=0)
    gap_holdout: int = Field(ge=0)
    holdout_frac: float = Field(gt=0, lt=1)
    min_ventanas_positivas_frac: float = Field(gt=0, le=1)
    ventana_percentiles_dias: int = Field(gt=0)


class InferenceConfig(BaseModel):
    min_velas_requeridas: int = Field(gt=0)
    cache_ttl_segundos: int = Field(ge=0)


class MLflowConfig(BaseModel):
    tracking_uri: str = Field(min_length=1)
    experiment_name: str = Field(min_length=1)

    @property
    def tracking_uri_abs(self) -> str:
        # Convierte sqlite:///mlflow.db (relativo) en ruta absoluta anclada a PROJECT_ROOT.
        if self.tracking_uri.startswith("sqlite:///") and not self.tracking_uri.startswith(
            "sqlite:////"
        ):
            rel_path = self.tracking_uri.replace("sqlite:///", "", 1)
            return f"sqlite:///{PROJECT_ROOT / rel_path}"
        return self.tracking_uri


class Config(BaseModel):
    data: DataConfig
    models_dir: Path
    target: TargetConfig
    features: FeaturesConfig
    training: TrainingConfig
    inference: InferenceConfig
    mlflow: MLflowConfig

    @model_validator(mode="after")
    def _validar_integridad_temporal(self) -> Config:
        horizonte = self.target.horizonte_horas
        if self.training.gap_walkforward < horizonte:
            raise ValueError(
                f"'training.gap_walkforward' ({self.training.gap_walkforward}) debe ser >= "
                f"'target.horizonte_horas' ({horizonte}) para evitar fuga temporal."
            )
        if self.training.gap_holdout < horizonte:
            raise ValueError(
                f"'training.gap_holdout' ({self.training.gap_holdout}) debe ser >= "
                f"'target.horizonte_horas' ({horizonte}) para evitar fuga temporal."
            )
        return self

    @property
    def models_dir_abs(self) -> Path:
        return _resolver_ruta(self.models_dir)

    @property
    def champion_dir_abs(self) -> Path:
        return _resolver_ruta(self.training.champion_dir)


def cargar_config(path: Path | str | None = None) -> Config:
    """Carga y valida la configuración del proyecto desde un archivo YAML.

    Si `path` es None, intenta leer la variable de entorno `MO_TRADING_CONFIG`
    y, en su defecto, usa `config/config.yaml`.
    """
    ruta_env = os.environ.get(ENV_CONFIG_VAR)
    if path is not None:
        ruta = Path(path)
    elif ruta_env:
        ruta = Path(ruta_env)
    else:
        ruta = DEFAULT_CONFIG_PATH

    if not ruta.exists():
        raise FileNotFoundError(f"No se encontró el archivo de configuración: {ruta}")

    with ruta.open(encoding="utf-8") as fh:
        datos = yaml.safe_load(fh)
    return Config(**datos)


CONFIG = cargar_config()
