from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "config.yaml"


class DataConfig(BaseModel):
    raw_path: Path
    processed_path: Path
    symbol: str
    timeframe: str
    desde: str

    @property
    def raw_path_abs(self) -> Path:
        return PROJECT_ROOT / self.raw_path

    @property
    def processed_path_abs(self) -> Path:
        return PROJECT_ROOT / self.processed_path


class TargetConfig(BaseModel):
    horizonte_horas: int = Field(gt=0)


class FeaturesConfig(BaseModel):
    nombres: list[str]


class TrainingConfig(BaseModel):
    ridge_alpha: float = Field(gt=0)
    n_splits_walkforward: int = Field(gt=1)
    gap_walkforward: int = Field(ge=0)
    holdout_frac: float = Field(gt=0, lt=1)
    min_ventanas_positivas_frac: float = Field(gt=0, le=1)


class MLflowConfig(BaseModel):
    tracking_uri: str
    experiment_name: str

    @property
    def tracking_uri_abs(self) -> str:
        # convierte sqlite:///mlflow.db (relativo) en una ruta absoluta anclada a PROJECT_ROOT
        if self.tracking_uri.startswith("sqlite:///") and not self.tracking_uri.startswith("sqlite:////"):
            rel_path = self.tracking_uri.replace("sqlite:///", "")
            return f"sqlite:///{PROJECT_ROOT / rel_path}"
        return self.tracking_uri


class Config(BaseModel):
    data: DataConfig
    models_dir: Path
    target: TargetConfig
    features: FeaturesConfig
    training: TrainingConfig
    mlflow: MLflowConfig

    @property
    def models_dir_abs(self) -> Path:
        return PROJECT_ROOT / self.models_dir



def cargar_config(path: Path | str | None = None) -> Config:
    """Carga y valida la configuración del proyecto desde un archivo YAML."""
    ruta = Path(path) if path else DEFAULT_CONFIG_PATH
    if not ruta.exists():
        raise FileNotFoundError(f"No se encontró el archivo de configuración: {ruta}")
    with ruta.open() as f:
        datos = yaml.safe_load(f)
    return Config(**datos)


CONFIG = cargar_config()