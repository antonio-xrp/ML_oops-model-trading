# Plan 005 — Inferencia, API REST y Contenedor Local

- **Spec:** [spec.md](spec.md) (`aprobada`) · **Constitución:** [docs/constitucion.md](../../docs/constitucion.md) · **Contrato:** [docs/api_contract.md](../../docs/api_contract.md)

## Archivos y separación lógica pura vs E/S
Requerirá confirmación explícita previa del usuario antes de modificar `pyproject.toml` (`uv.lock`) para agregar `fastapi`, `uvicorn` y `httpx` (dev). No requiere modificar `config/config.yaml` ni `docs/api_contract.md`.

- **`pyproject.toml` y `uv.lock` *(modificar)*:** agrega `fastapi` y `uvicorn` en dependencias principales, y `httpx` en `dependency-groups.dev` para `TestClient` (`RF-4, RF-5`).
- **`src/mo_trading/inference/predictor.py` *(nuevo — núcleo puro + borde bundle/exchange)*:**
  - **Lógica pura:** `clasificar_regimen(vol_1h, meta)` (usa `percentiles` `[p33, p66]` y `percentiles_rejilla` del bundle para devolver régimen y percentil `0–100`), `calcular_expiracion_cache(referencia_utc, ttl_segundos, intervalo)` (acota el caché a `min(ahora + ttl, proximo_cierre_utc)`), y `predecir_desde_ohlcv(df, bundle, cfg, *, referencia_utc=None)` (reutiliza `validar_ohlcv` de `data/validation.py` y `construir_features_volatilidad` de `features/volatility.py`, exige `>= min_velas_requeridas`, valida finitud de la última fila, acota `vol_1h >= min_prediccion` y deriva `vol_24h`, `vol_anualizada` y `movimiento_1sigma_usdt`) (`RF-2, RF-3, RF-4`).
  - **Borde E/S:** `ServicioInferencia` carga `@champion` vía `cargar_bundle_champion` sin importar MLflow (conservando estado degradado si falla), consulta el exchange reutilizando `descargar_ohlcv` de `data/ingest.py` (con `cliente_exchange` inyectable), filtra velas abiertas, rechaza datos obsoletos si la última vela cerrada supera `data.max_gap_horas` de retraso respecto al último cierre esperado, y mantiene caché en memoria thread-safe solo para lecturas válidas (`RF-1, RF-3, RF-5`).
- **`src/mo_trading/api/schemas.py` *(nuevo — contratos Pydantic)*:** modelos `VelaOHLCVInput`, `PredictRequest`, `HealthResponse`, `ModelInfoResponse`, `PrediccionDetalle`, `ModeloResumen` y `PredictResponse` (`features` opcional excluido cuando es `None`, `RF-4`).
- **`src/mo_trading/api/app.py` *(nuevo — capa HTTP FastAPI)*:** factory `crear_app(cfg=None, *, servicio=None, proveedor_ahora=None)` con `lifespan` y endpoints `GET /health`, `GET /model/info`, `GET /predict/latest` y `POST /predict`, mapeando fallos de validación a `422` y ausencia de modelo / errores de exchange / obsolescencia a `503` (`RF-1, RF-3, RF-4`).
- **`Dockerfile` y `.dockerignore` *(nuevos — empaquetado local)*:** imagen Python 3.13 con `uv sync --frozen --no-dev`, copia código, `config/config.yaml` y `models/champion/`, y arranca `uvicorn --factory mo_trading.api.app:crear_app --host 0.0.0.0 --port 8000` respetando `MO_TRADING_CONFIG` (`RF-5`).

## Interfaz externa y decisiones clave
- **Contrato REST (`docs/api_contract.md`):** `GET /health` siempre responde `200` (`estado="ok"` o `"degradado"` con `modelo_cargado=false`, `modelo_version=null`); `/model/info`, `/predict/latest` y `/predict` soportan `?incluir_features=true|false` (en predicción) y devuelven `422` o `503` según corresponda. Sin cambios a la CLI `mo-trading`.
- **Reutilizar `validar_ohlcv` y `descargar_ohlcv` en vez de reimplementar:** evita duplicar validación OHLCV y paginación/reintentos `ccxt`; los huecos internos quedan como advertencias no bloqueantes siempre que la última vela produzca features finitas.
- **Factory `crear_app` + `proveedor_ahora` inyectable en lugar de app global acoplada al reloj:** garantiza pruebas determinísticas sin red ni parches globales y permite `MO_TRADING_CONFIG` en runtime y Docker.

## Bloques de ejecución

- [x] **Bloque 1 — Dependencias API y motor de inferencia (`inference/predictor.py`)** *(confirmar antes de editar `pyproject.toml`)*
  - **Archivos:** `pyproject.toml`, `uv.lock`, `src/mo_trading/inference/__init__.py`, `src/mo_trading/inference/predictor.py`, `tests/test_inference.py` · **RF:** `RF-1, RF-2, RF-3, RF-5`.
  - **Hecho cuando:** `fastapi`, `uvicorn` y `httpx` (dev) están sincronizados; `predictor.py` carga `@champion` sin MLflow, iguala cálculo de features de entrenamiento, expira caché tanto por TTL como por cierre horario UTC sin cachear fallos, y `tests/test_inference.py` + `ruff` pasan en verde.

- [x] **Bloque 2 — Esquemas Pydantic y aplicación FastAPI (`api/schemas.py`, `api/app.py`)**
  - **Archivos:** `src/mo_trading/api/__init__.py`, `src/mo_trading/api/schemas.py`, `src/mo_trading/api/app.py`, `tests/test_api.py` · **RF:** `RF-1, RF-3, RF-4, RF-5`.
  - **Hecho cuando:** los 4 endpoints cumplen `docs/api_contract.md` (`200`, `422`, `503`, estado degradado en `/health`, `?incluir_features=true`), `tests/test_api.py` verifica todo sin red con `TestClient`, y `uv run pytest -q` + `ruff` pasan en verde.

- [x] **Bloque 3 — Contenedor Docker local y verificación integral de cierre**
  - **Archivos:** `Dockerfile`, `.dockerignore` · **RF:** `RF-5`, Criterios 1–3.
  - **Hecho cuando:** `docker build` y arranque local del contenedor verifican `/health`, `/model/info` y `POST /predict` con `@champion` (y `MO_TRADING_CONFIG`), y `uv run pytest -q`, `uv run ruff check .` y `uv run ruff format --check .` pasan en verde.
