from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import timedelta

import pandas as pd
from fastapi import FastAPI, HTTPException, Query

from mo_trading import __version__
from mo_trading.api.schemas import (
    HealthResponse,
    ModelInfoResponse,
    ModeloResumen,
    PrediccionDetalle,
    PredictRequest,
    PredictResponse,
    VelaOHLCVInput,
)
from mo_trading.config import Config, cargar_config
from mo_trading.inference.predictor import (
    ErrorDatosServicio,
    ErrorModeloNoDisponible,
    ErrorValidacionInferencia,
    ResultadoPrediccion,
    ServicioInferencia,
)


def _velas_a_dataframe(velas: list[VelaOHLCVInput]) -> pd.DataFrame:
    """Convierte la lista validada de velas en DataFrame OHLCV indexado en UTC."""
    marcas: list[pd.Timestamp] = []
    filas: list[dict[str, float]] = []
    for vela in velas:
        if vela.timestamp.tzinfo is None or vela.timestamp.utcoffset() != timedelta(0):
            raise ErrorValidacionInferencia(
                "Cada vela debe incluir una marca temporal explícita en UTC."
            )
        marcas.append(pd.Timestamp(vela.timestamp).tz_convert("UTC"))
        filas.append(
            {
                "open": float(vela.open),
                "high": float(vela.high),
                "low": float(vela.low),
                "close": float(vela.close),
                "volume": float(vela.volume),
            }
        )

    indice = pd.DatetimeIndex(marcas, tz="UTC", name="datetime")
    return pd.DataFrame(filas, index=indice, dtype="float64")


def _a_predict_response(res: ResultadoPrediccion, incluir_features: bool) -> PredictResponse:
    return PredictResponse(
        activo=res.activo,
        timeframe=res.timeframe,
        horizonte_horas=res.horizonte_horas,
        vela_referencia_utc=res.vela_referencia_utc.to_pydatetime(),
        generado_en_utc=res.generado_en_utc.to_pydatetime(),
        prediccion=PrediccionDetalle(
            vol_1h=res.vol_1h,
            vol_24h=res.vol_24h,
            vol_anualizada=res.vol_anualizada,
            regimen=res.regimen,
            percentil_regimen=res.percentil_regimen,
            precio_referencia=res.precio_referencia,
            movimiento_1sigma_usdt=res.movimiento_1sigma_usdt,
        ),
        modelo=ModeloResumen(
            nombre=res.modelo_nombre,
            version=res.modelo_version,
            alias=res.modelo_alias,
        ),
        features=dict(res.features) if incluir_features else None,
    )


def crear_app(
    cfg: Config | None = None,
    *,
    servicio: ServicioInferencia | None = None,
    proveedor_ahora: Callable[[], pd.Timestamp] | None = None,
) -> FastAPI:
    """Construye la aplicación FastAPI desacoplada de MLflow y configurable por entorno."""
    cfg_ef = cargar_config() if cfg is None else cfg

    @asynccontextmanager
    async def lifespan(app_inst: FastAPI) -> AsyncIterator[None]:
        if getattr(app_inst.state, "servicio", None) is None:
            app_inst.state.servicio = ServicioInferencia(
                cfg_ef,
                proveedor_ahora=proveedor_ahora,
            )
        yield

    app = FastAPI(
        title="mo_trading API",
        version=__version__,
        description="Servicio REST para predicción de volatilidad realizada (24h) de BTC/USDT.",
        lifespan=lifespan,
    )
    app.state.servicio = servicio

    def _servicio() -> ServicioInferencia:
        inst = getattr(app.state, "servicio", None)
        if inst is None:
            inst = ServicioInferencia(cfg_ef, proveedor_ahora=proveedor_ahora)
            app.state.servicio = inst
        return inst

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        srv = _servicio()
        if srv.modelo_cargado:
            version = str(srv.bundle.meta["version"])
            return HealthResponse(
                estado="ok",
                modelo_cargado=True,
                modelo_version=version,
                activo=srv.cfg.data.symbol,
            )
        return HealthResponse(
            estado="degradado",
            modelo_cargado=False,
            modelo_version=None,
            activo=srv.cfg.data.symbol,
        )

    @app.get("/model/info", response_model=ModelInfoResponse)
    def model_info() -> ModelInfoResponse:
        srv = _servicio()
        try:
            return ModelInfoResponse(**srv.info_modelo())
        except ErrorModeloNoDisponible as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get(
        "/predict/latest",
        response_model=PredictResponse,
        response_model_exclude_none=True,
    )
    def predict_latest(
        incluir_features: bool = Query(default=False),
    ) -> PredictResponse:
        srv = _servicio()
        try:
            res = srv.predecir_latest()
        except (ErrorModeloNoDisponible, ErrorDatosServicio) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return _a_predict_response(res, incluir_features=incluir_features)

    @app.post(
        "/predict",
        response_model=PredictResponse,
        response_model_exclude_none=True,
    )
    def predict(
        payload: PredictRequest,
        incluir_features: bool = Query(default=False),
    ) -> PredictResponse:
        srv = _servicio()
        try:
            df = _velas_a_dataframe(payload.velas)
            res = srv.predecir_serie(df)
        except ErrorModeloNoDisponible as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except ErrorValidacionInferencia as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _a_predict_response(res, incluir_features=incluir_features)

    return app
