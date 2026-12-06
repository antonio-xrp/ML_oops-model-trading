# HANDOFF.md — mo_trading

> Foto viva de estado para abrir sesiones limpias entre fases (sobrescribir con `/handoff`, no acumular histórico).

## Objetivo activo
Iniciar **Fase 3 (cierre del proyecto) — `005-inferencia-api-fastapi-docker`**: `src/mo_trading/inference/predictor.py` (carga del bundle `@champion`, caché acotado al cierre de vela y cálculo causal compartido), API REST FastAPI (`/health`, `/model/info`, `/predict/latest`, `/predict`) conforme a `docs/api_contract.md`, `tests/test_api.py` y `Dockerfile` ejecutable en local.

## Estado verificado (2026-12-06)
- **Fases 0, 1 y 2 COMPLETADAS** (Specs `001`, `002`, `003` y `004` cerradas: `implementada`, `CUMPLIDA`).
  - **Datos:** `data/raw/btcusdt_1h.parquet` (`78,115` velas, SHA-256 `e5611ee6...`) y `data/processed/dataset_volatilidad.parquet` (`76,195` filas limpias, `0` NaN/infs).
  - **Modelo `@champion` activo (Spec 004, `4/4` bloques `[x]`):** `volatilidad_btc_ridge` **v4** (`20261205_211250`, `MAE_holdout=0.001360`, `QLIKE_holdout=0.3577`), alias `@champion` en `mlflow.db` y bundle atómico verificado en `models/champion/` (`model.pkl`, `meta.json`, `manifest.json`, `SHA-256=bf614294...`), cargable sin MLflow en runtime.
  - **CI y CLI:** `.github/workflows/ci.yml` activo; CLI `mo-trading` (`info`, `ingest`, `train [--sin-ingesta]`, `models {list,promote}`).
  - **Calidad:** `171 passed` (`uv run pytest -q --tb=short`), `uv run ruff check .` (`All checks passed!`), `uv run ruff format --check .` (`51 files already formatted`).
- **Alcance vigente (`docs/architecture.md`):** proyecto de portafolio **solo local** que cierra en **Fase 3** (con `Dockerfile`, sin VPS ni Fase 4).

## Decisiones vigentes
- **Paridad train/serve (`docs/constitucion.md` #6):** `inference/` reutiliza exclusivamente `features/volatility.py` y carga `models/champion/` vía `cargar_bundle_champion` sin depender de `mlflow` ni `labeling/` en runtime.
- **Dependencias nuevas (`GEMINI.md`):** antes de agregar `fastapi` / `uvicorn` / `httpx` a `pyproject.toml` en Fase 3, pedir confirmación explícita al usuario (y antes de modificar `config/config.yaml` o `docs/api_contract.md`).

## Archivos activos (rutas exactas)
- `GEMINI.md`, `docs/constitucion.md`, `docs/architecture.md`, `docs/api_contract.md`
- `specs/004-mlops-champion-challenger-bundle-ci/{spec,plan}.md` (`implementada`)
- `models/champion/{model.pkl,meta.json,manifest.json}`, `config/config.yaml`
- `src/mo_trading/features/volatility.py`, `src/mo_trading/training/{bundle,registry,train}.py`, `src/mo_trading/cli.py`

## Próximo paso exacto
En una sesión limpia, ejecutar `/sdd spec 005-inferencia-api-fastapi-docker` para especificar el módulo de inferencia, endpoints FastAPI según `docs/api_contract.md`, tests sin red y `Dockerfile` local.
