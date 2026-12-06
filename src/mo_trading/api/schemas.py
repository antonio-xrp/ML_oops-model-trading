from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class VelaOHLCVInput(BaseModel):
    """Vela OHLCV individual enviada en la serie histórica de `POST /predict`."""

    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


class PredictRequest(BaseModel):
    """Payload JSON para inferencia determinística en `POST /predict`."""

    velas: list[VelaOHLCVInput] = Field(min_length=1)


class HealthResponse(BaseModel):
    """Respuesta oficial de `GET /health`."""

    estado: Literal["ok", "degradado"]
    modelo_cargado: bool
    modelo_version: str | None
    activo: str


class ModelInfoResponse(BaseModel):
    """Metadatos del modelo `@champion` expuestos por `GET /model/info`."""

    nombre: str
    version: str
    alias: str
    horizonte_horas: int
    features: list[str]
    fecha_entrenamiento: str
    ventana_percentiles_dias: int


class PrediccionDetalle(BaseModel):
    """Bloque `prediccion` de la respuesta de inferencia."""

    vol_1h: float
    vol_24h: float
    vol_anualizada: float
    regimen: Literal["baja", "media", "alta"]
    percentil_regimen: float
    precio_referencia: float
    movimiento_1sigma_usdt: float


class ModeloResumen(BaseModel):
    """Bloque `modelo` con trazabilidad del `@champion` utilizado."""

    nombre: str
    version: str
    alias: str


class PredictResponse(BaseModel):
    """Respuesta oficial de `GET /predict/latest` y `POST /predict`."""

    activo: str
    timeframe: str
    horizonte_horas: int
    vela_referencia_utc: datetime
    generado_en_utc: datetime
    prediccion: PrediccionDetalle
    modelo: ModeloResumen
    features: dict[str, float] | None = None
