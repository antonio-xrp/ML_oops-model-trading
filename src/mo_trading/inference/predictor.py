from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, timedelta
from threading import Lock
from typing import Any, Literal

import ccxt
import numpy as np
import pandas as pd

from mo_trading.config import CONFIG, Config
from mo_trading.data.ingest import ClienteExchange, descargar_ohlcv
from mo_trading.data.validation import parsear_intervalo, validar_ohlcv
from mo_trading.features.volatility import construir_features_volatilidad
from mo_trading.training.bundle import cargar_bundle_champion

RegimenVolatilidad = Literal["baja", "media", "alta"]
_HORAS_POR_ANIO = 8760.0


class ErrorModeloNoDisponible(RuntimeError):
    """Indica ausencia o invalidez del bundle @champion en disco (HTTP 503)."""


class ErrorDatosServicio(RuntimeError):
    """Indica fallo de fuente externa, datos insuficientes u obsolescencia (HTTP 503)."""


class ErrorValidacionInferencia(ValueError):
    """Indica entrada OHLCV inválida o incapacidad de calcular features válidas (HTTP 422)."""


@dataclass(frozen=True)
class BundleModelo:
    """Artefactos cargados y verificados del modelo @champion activo."""

    modelo: Any
    meta: dict[str, Any]
    manifest: dict[str, Any]


@dataclass(frozen=True)
class ResultadoPrediccion:
    """Resultado completo y tipado de una inferencia de volatilidad a 24h."""

    activo: str
    timeframe: str
    horizonte_horas: int
    vela_referencia_utc: pd.Timestamp
    generado_en_utc: pd.Timestamp
    vol_1h: float
    vol_24h: float
    vol_anualizada: float
    regimen: RegimenVolatilidad
    percentil_regimen: float
    precio_referencia: float
    movimiento_1sigma_usdt: float
    modelo_nombre: str
    modelo_version: str
    modelo_alias: str
    features: dict[str, float]


@dataclass(frozen=True)
class _EntradaCache:
    resultado: ResultadoPrediccion
    ultima_cerrada_esperada: pd.Timestamp
    expira_en_utc: pd.Timestamp


def _asegurar_utc(marca: pd.Timestamp | None, nombre: str = "referencia_utc") -> pd.Timestamp:
    if marca is None:
        return pd.Timestamp.now(tz="UTC")
    ts = pd.Timestamp(marca)
    if pd.isna(ts) or ts.tzinfo is None or ts.utcoffset() != timedelta(0):
        raise ValueError(f"'{nombre}' debe estar explícitamente en UTC (recibido: {marca!r}).")
    return ts.tz_convert("UTC")


def _ultima_vela_cerrada_esperada(ref_utc: pd.Timestamp, intervalo: pd.Timedelta) -> pd.Timestamp:
    """Calcula la marca temporal de la última vela cerrada esperada en `ref_utc`."""
    intervalo_ns = int(intervalo.as_unit("ns").value)
    prev_ns = int((ref_utc - intervalo).as_unit("ns").value)
    cierre_previo_ns = (prev_ns // intervalo_ns) * intervalo_ns
    return pd.Timestamp(cierre_previo_ns, unit="ns", tz="UTC")


def calcular_expiracion_cache(
    referencia_utc: pd.Timestamp,
    ttl_segundos: int,
    intervalo: pd.Timedelta,
) -> pd.Timestamp:
    """Acota la expiración del caché al menor entre `ahora + ttl` y el próximo cierre horario."""
    ref_utc = _asegurar_utc(referencia_utc)
    if ttl_segundos < 0:
        raise ValueError(f"'ttl_segundos' debe ser >= 0 (recibido: {ttl_segundos}).")
    proximo_cierre = _ultima_vela_cerrada_esperada(ref_utc, intervalo) + 2 * intervalo
    return min(ref_utc + pd.Timedelta(seconds=ttl_segundos), proximo_cierre)


def clasificar_regimen(
    vol_1h: float,
    meta: Mapping[str, Any],
) -> tuple[RegimenVolatilidad, float]:
    """Clasifica el régimen (`baja`, `media`, `alta`) y su rango percentil `0-100`."""
    if not math.isfinite(vol_1h) or vol_1h <= 0.0:
        raise ValueError(f"'vol_1h' debe ser finito y > 0 (recibido: {vol_1h!r}).")

    percentiles = meta.get("percentiles")
    if not isinstance(percentiles, list) or len(percentiles) != 2:
        raise ValueError("Metadatos inválidos: se esperan exactamente 2 umbrales [p33, p66].")
    p33, p66 = float(percentiles[0]), float(percentiles[1])
    if not (math.isfinite(p33) and math.isfinite(p66)) or p33 > p66:
        raise ValueError(f"Umbrales de régimen inválidos: {[p33, p66]!r}.")

    if vol_1h <= p33:
        regimen: RegimenVolatilidad = "baja"
    elif vol_1h <= p66:
        regimen = "media"
    else:
        regimen = "alta"

    rejilla = meta.get("percentiles_rejilla")
    if isinstance(rejilla, list) and len(rejilla) >= 2:
        valores_rejilla = np.asarray(rejilla, dtype=np.float64)
        eje_pct = np.linspace(0.0, 100.0, len(valores_rejilla), dtype=np.float64)
        pct = float(np.interp(vol_1h, valores_rejilla, eje_pct))
    else:
        techo = max(p66 * 2.0, p66 + 1e-6)
        pct = float(np.interp(vol_1h, [0.0, p33, p66, techo], [0.0, 33.0, 66.0, 100.0]))

    return regimen, float(min(100.0, max(0.0, pct)))


def predecir_desde_ohlcv(
    df: pd.DataFrame,
    bundle: BundleModelo,
    cfg: Config | None = None,
    *,
    referencia_utc: pd.Timestamp | None = None,
) -> ResultadoPrediccion:
    """Valida la serie OHLCV cerrada, calcula features causales y genera la predicción."""
    cfg_ef = CONFIG if cfg is None else cfg
    ref_utc = _asegurar_utc(referencia_utc)
    intervalo = parsear_intervalo(cfg_ef.data.timeframe)

    validacion = validar_ohlcv(
        df,
        intervalo=intervalo,
        max_gap_horas=cfg_ef.data.max_gap_horas,
        referencia_utc=ref_utc,
    )
    if not validacion.aprobado:
        raise ErrorValidacionInferencia("; ".join(validacion.errores))

    min_velas = cfg_ef.inference.min_velas_requeridas
    if len(df) < min_velas:
        raise ErrorValidacionInferencia(
            f"Se requieren al menos {min_velas} velas cerradas (recibidas: {len(df)})."
        )

    try:
        features_df, _ = construir_features_volatilidad(df, cfg_ef.features)
    except ValueError as exc:
        raise ErrorValidacionInferencia(str(exc)) from exc

    feats_modelo = [str(nombre) for nombre in bundle.meta["features"]]
    faltantes = [nombre for nombre in feats_modelo if nombre not in features_df.columns]
    if faltantes:
        raise ErrorModeloNoDisponible(
            f"El modelo @champion requiere features ausentes en configuración: {faltantes}."
        )

    ultima_fila = features_df.iloc[[-1]][feats_modelo]
    valores_feats = ultima_fila.to_numpy(dtype=np.float64)[0]
    if not np.all(np.isfinite(valores_feats)):
        raise ErrorValidacionInferencia(
            "No fue posible calcular features finitas para la última vela cerrada "
            "(cobertura insuficiente o hueco reciente)."
        )

    pred_arr = np.asarray(bundle.modelo.predict(ultima_fila), dtype=np.float64)
    if pred_arr.shape != (1,) or not np.isfinite(pred_arr[0]):
        raise ErrorModeloNoDisponible("El modelo generó una predicción no finita.")

    vol_1h = max(float(pred_arr[0]), float(cfg_ef.training.min_prediccion))
    horizonte = int(bundle.meta.get("horizonte_horas", cfg_ef.target.horizonte_horas))
    vol_24h = vol_1h * math.sqrt(horizonte)
    vol_anualizada = vol_1h * math.sqrt(_HORAS_POR_ANIO)
    regimen, percentil = clasificar_regimen(vol_1h, bundle.meta)

    vela_ref = pd.Timestamp(df.index[-1]).tz_convert("UTC")
    precio_ref = float(df["close"].iloc[-1])
    movimiento_1sigma = precio_ref * vol_24h
    vector_feats = {
        nombre: float(val) for nombre, val in zip(feats_modelo, valores_feats, strict=True)
    }

    return ResultadoPrediccion(
        activo=cfg_ef.data.symbol,
        timeframe=cfg_ef.data.timeframe,
        horizonte_horas=horizonte,
        vela_referencia_utc=vela_ref,
        generado_en_utc=ref_utc,
        vol_1h=vol_1h,
        vol_24h=vol_24h,
        vol_anualizada=vol_anualizada,
        regimen=regimen,
        percentil_regimen=percentil,
        precio_referencia=precio_ref,
        movimiento_1sigma_usdt=movimiento_1sigma,
        modelo_nombre=str(bundle.meta["nombre"]),
        modelo_version=str(bundle.meta["version"]),
        modelo_alias=str(bundle.manifest["alias"]),
        features=vector_feats,
    )


class ServicioInferencia:
    """Servicio de inferencia desacoplado de MLflow con caché acotado al cierre de vela."""

    def __init__(
        self,
        cfg: Config | None = None,
        *,
        cliente_exchange: ClienteExchange | None = None,
        proveedor_ahora: Callable[[], pd.Timestamp] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        cargar_al_iniciar: bool = True,
    ) -> None:
        self.cfg = CONFIG if cfg is None else cfg
        self._cliente_exchange = cliente_exchange
        self._proveedor_ahora = proveedor_ahora
        self._sleep_fn = sleep_fn
        self._bundle: BundleModelo | None = None
        self._error_carga: str | None = None
        self._cache: _EntradaCache | None = None
        self._cache_lock = Lock()

        if cargar_al_iniciar:
            self.cargar_modelo()

    @property
    def modelo_cargado(self) -> bool:
        return self._bundle is not None

    @property
    def error_carga(self) -> str | None:
        return self._error_carga

    @property
    def bundle(self) -> BundleModelo:
        if self._bundle is None:
            detalle = f": {self._error_carga}" if self._error_carga else ""
            raise ErrorModeloNoDisponible(f"No hay modelo @champion cargado{detalle}")
        return self._bundle

    def _ahora_utc(self, referencia_utc: pd.Timestamp | None = None) -> pd.Timestamp:
        if referencia_utc is not None:
            return _asegurar_utc(referencia_utc)
        if self._proveedor_ahora is not None:
            return _asegurar_utc(self._proveedor_ahora())
        return pd.Timestamp.now(tz=UTC)

    def cargar_modelo(self) -> bool:
        """Intenta cargar y verificar el bundle @champion sin lanzar si falla."""
        try:
            modelo, meta, manifest = cargar_bundle_champion(
                self.cfg.champion_dir_abs,
                alias_esperado=self.cfg.training.alias_champion,
            )
        except (FileNotFoundError, ValueError, OSError) as exc:
            self._bundle = None
            self._error_carga = str(exc)
            with self._cache_lock:
                self._cache = None
            return False

        self._bundle = BundleModelo(modelo=modelo, meta=meta, manifest=manifest)
        self._error_carga = None
        with self._cache_lock:
            self._cache = None
        return True

    def info_modelo(self) -> dict[str, Any]:
        """Retorna metadatos del modelo @champion activo conforme al contrato."""
        bundle = self.bundle
        return {
            "nombre": str(bundle.meta["nombre"]),
            "version": str(bundle.meta["version"]),
            "alias": str(bundle.manifest["alias"]),
            "horizonte_horas": int(bundle.meta["horizonte_horas"]),
            "features": [str(f) for f in bundle.meta["features"]],
            "fecha_entrenamiento": str(bundle.meta["fecha_entrenamiento"]),
            "ventana_percentiles_dias": int(bundle.meta["ventana_percentiles_dias"]),
        }

    def predecir_serie(
        self,
        df: pd.DataFrame,
        *,
        referencia_utc: pd.Timestamp | None = None,
    ) -> ResultadoPrediccion:
        """Ejecuta inferencia determinística sobre un DataFrame OHLCV proporcionado."""
        bundle = self.bundle
        ref_utc = self._ahora_utc(referencia_utc)
        return predecir_desde_ohlcv(df, bundle, self.cfg, referencia_utc=ref_utc)

    def predecir_latest(
        self,
        *,
        referencia_utc: pd.Timestamp | None = None,
    ) -> ResultadoPrediccion:
        """Obtiene velas cerradas recientes (con caché TTL + cierre de vela) y predice."""
        bundle = self.bundle
        ref_utc = self._ahora_utc(referencia_utc)
        intervalo = parsear_intervalo(self.cfg.data.timeframe)
        ultima_esperada = _ultima_vela_cerrada_esperada(ref_utc, intervalo)

        with self._cache_lock:
            if (
                self._cache is not None
                and ref_utc < self._cache.expira_en_utc
                and self._cache.ultima_cerrada_esperada == ultima_esperada
            ):
                return self._cache.resultado

        margen_horas = self.cfg.inference.min_velas_requeridas + max(
            24, self.cfg.data.max_gap_horas * 24
        )
        desde_consulta = ultima_esperada - margen_horas * intervalo

        try:
            df = descargar_ohlcv(
                exchange_id=self.cfg.data.exchange_id,
                symbol=self.cfg.data.symbol,
                timeframe=self.cfg.data.timeframe,
                desde=desde_consulta,
                limite_por_request=self.cfg.data.limite_por_request,
                max_reintentos=self.cfg.data.max_reintentos,
                backoff_base_segundos=self.cfg.data.backoff_base_segundos,
                referencia_utc=ref_utc,
                cliente_exchange=self._cliente_exchange,
                sleep_fn=self._sleep_fn,
            )
        except (ValueError, RuntimeError, OSError, ccxt.BaseError) as exc:
            raise ErrorDatosServicio(f"Error al consultar el exchange: {exc}") from exc

        if len(df) < self.cfg.inference.min_velas_requeridas:
            raise ErrorDatosServicio(
                f"El exchange devolvió velas cerradas insuficientes: "
                f"{len(df)} < {self.cfg.inference.min_velas_requeridas}."
            )

        ultima_recibida = pd.Timestamp(df.index.max()).tz_convert("UTC")
        retraso = ultima_esperada - ultima_recibida
        if retraso > pd.Timedelta(hours=self.cfg.data.max_gap_horas):
            min_esperada = ultima_esperada - pd.Timedelta(hours=self.cfg.data.max_gap_horas)
            raise ErrorDatosServicio(
                f"Datos del exchange obsoletos: última vela cerrada {ultima_recibida.isoformat()} "
                f"(esperada >= {min_esperada.isoformat()})."
            )

        try:
            resultado = predecir_desde_ohlcv(df, bundle, self.cfg, referencia_utc=ref_utc)
        except ErrorValidacionInferencia as exc:
            raise ErrorDatosServicio(f"Serie del exchange inválida para inferencia: {exc}") from exc

        expira_en = calcular_expiracion_cache(
            ref_utc, self.cfg.inference.cache_ttl_segundos, intervalo
        )
        with self._cache_lock:
            self._cache = _EntradaCache(
                resultado=resultado,
                ultima_cerrada_esperada=ultima_esperada,
                expira_en_utc=expira_en,
            )
        return resultado
