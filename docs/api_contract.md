# Contrato de la API — mo_trading

Especificación oficial del servicio REST (a implementar en Fase 3 con FastAPI) para consultar predicciones de volatilidad realizada futura (24h) de **BTC/USDT**.

## Principios del Contrato

- **Solo magnitud, nunca dirección:** la API no emite señales de compra/venta.
- **Unidades explícitas:** las volatilidades se devuelven como fracciones decimales (p. ej. `0.02018` equivale a `2.018%`).
- **Trazabilidad completa:** cada predicción incluye la vela cerrada de referencia y la versión del modelo `@champion` que la generó.
- **Features internas ocultas por defecto:** opcionales solo con `?incluir_features=true` para diagnóstico.

## Endpoints

### `GET /health`
Verifica disponibilidad del servicio, estado del modelo cargado y frescura de datos.

```json
{
  "estado": "ok",
  "modelo_cargado": true,
  "modelo_version": "20261201_120000",
  "activo": "BTC/USDT"
}
```

### `GET /model/info`
Expone metadatos del modelo `@champion` activo en producción.

```json
{
  "nombre": "volatilidad_btc_ridge",
  "version": "20261201_120000",
  "alias": "champion",
  "horizonte_horas": 24,
  "features": ["vol_6h", "vol_1d", "vol_1w", "vol_1m", "vol_rel"],
  "fecha_entrenamiento": "2026-12-01T12:00:00Z",
  "ventana_percentiles_dias": 365
}
```

### `GET /predict/latest`
Obtiene las últimas velas horarias cerradas de `BTC/USDT` (con caché acotado al cierre de vela), calcula las features causales y retorna la predicción de volatilidad para las próximas 24 horas.

**Query params opcionales:**
- `incluir_features` (`bool`, default `false`): adjunta el vector de features calculado para auditoría.

**Respuesta `200 OK`:**

```json
{
  "activo": "BTC/USDT",
  "timeframe": "1h",
  "horizonte_horas": 24,
  "vela_referencia_utc": "2026-12-01T14:00:00Z",
  "generado_en_utc": "2026-12-01T15:01:08Z",
  "prediccion": {
    "vol_1h": 0.00412,
    "vol_24h": 0.02018,
    "vol_anualizada": 0.3856,
    "regimen": "media",
    "percentil_regimen": 54.2,
    "precio_referencia": 96420.5,
    "movimiento_1sigma_usdt": 1945.77
  },
  "modelo": {
    "nombre": "volatilidad_btc_ridge",
    "version": "20261201_120000",
    "alias": "champion"
  }
}
```

### `POST /predict`
Recibe explícitamente una serie histórica OHLCV en JSON (mínimo `inference.min_velas_requeridas` velas cerradas) y devuelve exactamente el mismo esquema de respuesta que `GET /predict/latest`. Útil para pruebas determinísticas, backtesting externo o consumidores con feed propio.

## Definición Matemática de Campos de `prediccion`

| Campo | Fórmula / Origen | Uso principal |
| --- | --- | --- |
| `vol_1h` | Salida directa del modelo (`std` horaria predicha de log-retornos) | Auditoría y monitoreo online contra `std_futura` a T+24h |
| `vol_24h` | `vol_1h * sqrt(24)` | Movimiento 1-sigma esperado en 24h (sizing, stop-loss) |
| `vol_anualizada` | `vol_1h * sqrt(8760)` (mercado cripto 24/7 = 365 × 24h) | Comparación con benchmarks de volatilidad (ej. DVOL) |
| `regimen` | `baja` (`<= p33`), `media` (`p33–p66`), `alta` (`> p66`) | Reglas de negocio / filtros de estrategia |
| `percentil_regimen` | Rango percentil (`0–100`) sobre ventana reciente (`365` días) | Sensibilidad continua dentro del régimen |
| `precio_referencia` | Precio `close` de `vela_referencia_utc` | Referencia de mercado en el momento de inferencia |
| `movimiento_1sigma_usdt` | `precio_referencia * vol_24h` | Magnitud esperada 1-sigma expresada en USDT |

## Códigos de Error Esperados

| Código HTTP | Escenario |
| --- | --- |
| `422 Unprocessable Entity` | Payload inválido en `POST /predict`, velas insuficientes (`< min_velas_requeridas`) o valores NaN/no positivos. |
| `503 Service Unavailable` | Error al consultar el exchange en `GET /predict/latest`, datos obsoletos o ausencia de modelo `@champion` cargado. |
