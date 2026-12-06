# mo_trading

Sistema de Machine Learning y ciclo MLOps en Python para predecir la **volatilidad realizada futura (24h)** de **BTC/USDT** a partir de velas horarias (`1h`), diseñado para operar en local mediante **CLI**, **API REST (FastAPI)** y **contenedor Docker**.

> **Solo magnitud, nunca dirección:** el modelo estima la desviación estándar esperada de los log-retornos horarios (`std_futura`) y sus métricas derivadas de riesgo (`vol_24h`, volatilidad anualizada, movimiento 1-sigma en USDT y régimen), sin emitir señales de compra o venta.

## Decisiones de Ingeniería y MLOps

- **Integridad temporal y cero *data leakage*:**
  - Proyección sobre malla horaria regular `1h` UTC en `features/volatility.py` sin cruzar huecos históricos del exchange y exigiendo cobertura mínima (`90%`).
  - Desacoplamiento total entre `features/` (variables causales estilo HAR-RV + volumen relativo) y `labeling/` (`std_futura` en `(t, t + 24h]`), imposibilitando que inferencia importe lógica futura.
  - Evaluación *walk-forward* y *hold-out* con purga temporal explícita (`gap = 24h >= horizonte_horas`) frente al baseline `vol_1d`.
- **Gobierno de modelos y paridad *train/serve*:**
  - Puerta de aceptación objetiva + política **Champion vs Challenger** (solo promueve si supera simultáneamente al `@champion` vigente en `MAE` y `QLIKE` sobre el mismo *hold-out*).
  - Registro versionado con firmas en MLflow (`mlflow.db`) y publicación atómica en `models/champion/` (`model.pkl`, `meta.json`, `manifest.json` verificados por `SHA-256`).
  - La API carga exclusivamente el bundle en disco y reutiliza la función exacta de features del entrenamiento, sin depender de `mlflow` ni de `labeling/` en runtime.
- **Serving resiliente y portátil:**
  - Caché en memoria acotado al menor entre `cache_ttl_segundos` (`300s`) y el siguiente cierre horario UTC, sin almacenar fallos ante errores del exchange o datos obsoletos (`503`).
  - Configuración única validada con Pydantic en `config/config.yaml` y sobreescribible vía `MO_TRADING_CONFIG`.

## Arquitectura

```text
config/config.yaml (+ MO_TRADING_CONFIG)
   │
   ▼
src/mo_trading/
├── cli.py                  # Entrypoint único `mo-trading` (info, ingest, train, models)
├── config.py               # Validación Pydantic y resolución portable de rutas
├── data/
│   ├── ingest.py           # Ingesta incremental paginada desde Binance (ccxt) con reintentos
│   └── validation.py       # Descarte de velas abiertas, validación OHLCV y reporte de huecos
├── features/
│   └── volatility.py       # Features causales compartidas (vol_6h, vol_1d, vol_1w, vol_1m, vol_rel)
├── labeling/
│   └── volatility_target.py# Target futuro `std_futura` (exclusivo de entrenamiento)
├── training/
│   ├── splits.py           # Splits walk-forward y hold-out con purga temporal (>= 24h)
│   ├── evaluate.py         # Métricas MAE, RMSE, QLIKE, R² y comparación vs baseline
│   ├── model.py            # Pipeline StandardScaler + Ridge con cota positiva (> 0)
│   ├── train.py            # Orquestación, firma MLflow, percentiles de régimen y registro
│   ├── registry.py         # Política Champion vs Challenger, listado y rollback seguro
│   └── bundle.py           # Publicación atómica y verificación SHA-256 del bundle activo
├── inference/
│   └── predictor.py        # Carga del bundle sin MLflow, régimen/percentil y caché horario
└── api/
    ├── schemas.py          # Contratos Pydantic de entrada/salida REST
    └── app.py              # Aplicación FastAPI (/health, /model/info, /predict/latest, /predict)
```

## Modelo `@champion` Vigente

- **Modelo:** `volatilidad_btc_ridge` (`v4`, artefacto `20261205_211250`, alias `@champion`)
- **Dataset:** `78,115` velas horarias raw (`btcusdt_1h.parquet`) → `76,195` filas supervisadas limpias (`2018-01-31` a `2026-12-03` UTC, `0` NaN/infs)
- **Métricas hold-out:** `MAE = 0.001360`, `QLIKE = 0.3577`
- **Artefactos activos:** `models/champion/{model.pkl, meta.json, manifest.json}`

## Stack Técnico

- **Lenguaje y entorno:** Python 3.13, `uv`
- **Datos y ML:** `ccxt`, `pandas`, `numpy`, `pyarrow`, `scikit-learn`, `joblib`
- **MLOps y configuración:** `mlflow`, `pydantic`, `pyyaml`
- **API y empaquetado:** `fastapi`, `uvicorn`, `Docker`
- **Calidad y CI:** `pytest`, `httpx`, `ruff`, GitHub Actions (`.github/workflows/ci.yml`)

## Inicio Rápido

### 1. Instalación y verificación (sin conexión a red)

```bash
# Instalar dependencias bloqueadas
uv sync

# Ejecutar suite completa de pruebas (184 tests unitarios, ML, CLI y API)
uv run pytest -v

# Verificar linting y formato
uv run ruff check .
uv run ruff format --check .
```

### 2. Comandos del CLI

| Comando | Descripción |
| --- | --- |
| `uv run mo-trading info` | Muestra configuración activa, features y rutas resueltas. |
| `uv run mo-trading ingest` | Descarga velas cerradas incrementales desde Binance y valida calidad OHLCV. |
| `uv run mo-trading train` | Ejecuta ingesta + features/target + walk-forward/hold-out + Champion vs Challenger. |
| `uv run mo-trading train --sin-ingesta` | Reentrena de forma reproducible sobre el histórico crudo local sin descargar datos. |
| `uv run mo-trading models list` | Lista las versiones aprobadas en MLflow identificando `@champion`. |
| `uv run mo-trading models promote --version <N>` | Promueve o revierte (`rollback`) `@champion` verificando integridad `SHA-256`. |

### 3. API REST en local

```bash
uv run uvicorn --factory mo_trading.api.app:crear_app --host 0.0.0.0 --port 8000
```

| Endpoint | Descripción | Códigos |
| --- | --- | --- |
| `GET /health` | Estado del servicio (`ok` o `degradado`), carga y versión del `@champion`. | `200` |
| `GET /model/info` | Metadatos del modelo activo (features, horizonte, fecha y ventana de percentiles). | `200`, `503` |
| `GET /predict/latest` | Predicción 24h con velas recientes de Binance y caché acotado al cierre horario (`?incluir_features=true`). | `200`, `503` |
| `POST /predict` | Inferencia determinística sobre una serie OHLCV en JSON (`>= 750` velas cerradas, `?incluir_features=true`). | `200`, `422`, `503` |

```bash
curl -s http://127.0.0.1:8000/health
curl -s http://127.0.0.1:8000/model/info
```

### 4. Ejecución con Docker

```bash
# Construir imagen local (incluye código, config.yaml y bundle models/champion)
docker build -t mo-trading-api:local .

# Arrancar el servicio en el puerto 8000
docker run --rm -p 8000:8000 mo-trading-api:local

# Opcional: inyectar configuración alternativa vía MO_TRADING_CONFIG
docker run --rm -p 8000:8000 \
  -v "$(pwd)/config/config.yaml:/app/config/custom.yaml:ro" \
  -e MO_TRADING_CONFIG=/app/config/custom.yaml \
  mo-trading-api:local
```

## Documentación y Especificaciones

- [Constitución del proyecto (v2.0)](docs/constitucion.md) — Principios innegociables de integridad temporal, paridad y MLOps.
- [Arquitectura y roadmap](docs/architecture.md) — Diseño modular y alcance completo (Fases 0–3).
- [Contrato oficial de la API](docs/api_contract.md) — Esquemas JSON, fórmulas matemáticas y códigos de error.
- [Especificaciones SDD](specs/) — Specs y planes aprobados/implementados por fase (`001` a `005`).
