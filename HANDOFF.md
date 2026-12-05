# HANDOFF.md — mo_trading

> Foto viva de estado para abrir sesiones limpias entre fases (sobrescribir con `/handoff`, no acumular histórico).

## Objetivo activo
Iniciar **Fase 2 — MLOps Core (`004-mlops-champion-challenger-bundle-ci`)**: MLflow Registry con firmas de esquema y alias `@champion`, política automática *Champion vs Challenger*, bundle determinístico de inferencia en disco (desacoplado de MLflow en runtime) y CI con GitHub Actions (`docs/architecture.md`).

## Estado verificado (2026-12-05)
- **Fase 0 y Fase 1 COMPLETADAS** (Specs `001`, `002` y `003` cerradas: `implementada`, `CUMPLIDA`):
  - **Datos crudos:** `data/raw/btcusdt_1h.parquet` (`78,115` velas, `2018-01-01` → `2026-12-04T20:00Z`, `27` huecos `> 1h`, `3` velas `volume == 0`, SHA-256 `e5611ee6145b92750a9d8e89dc9e186a1ad6c663ac66f6ab026433b563f8259c`).
  - **Dataset procesado limpio:** `data/processed/dataset_volatilidad.parquet` (`76,195` filas × `6` cols, `2018-01-31T00:00Z` → `2026-12-03T20:00Z`, `0` NaN/infs, SHA-256 `8c0daf11b731b12873e747f63df1274538885ccbcf901c4f7a261ced0680538b`).
  - **Spec 003 (`003-training-splits-metricas-modelo`):** cerrada (`5/5` bloques `[x]`, `notebooks/05_validacion_training_spec003.ipynb` validado).
    - **Modelo productivo limpio:** `models/volatilidad_btc_ridge_20261205_211250.{pkl,_meta.json}` (MLflow `volatilidad_btc_ridge` v4, run `32f6cf701e9b458f94eccd51adb09701`, `estado=aprobado`).
    - **Métricas verificadas vs baseline `vol_1d`:** WF (`5/5`, `gap=24h`) `MAE=0.001975` vs `0.002340`, `QLIKE=0.4622` vs `0.8484`, `R²=+0.2667`; Hold-out (`15,239` filas, `gap=24h`) `MAE=0.001360` vs `0.001627` (`-16.4%`), `QLIKE=0.3577` vs `0.8197` (`-56.4%`), `RMSE=0.001824` vs `0.002202`, `R²=+0.2625`.
    - **Régimen `365d`:** `p33=0.003009`, `p66=0.004592`, rejilla `p0..p100` (`101` valores, cobertura `365.00d`).
  - **Calidad verificada:** `uv run pytest -q --tb=short` (`159 passed`), `uv run ruff check .` (`All checks passed!`), `uv run ruff format --check .` (`45 files already formatted`).
- **Hallazgos técnicos vigentes:**
  - `pandas 3.1`: Parquet carga índice en `datetime64[us, UTC]`; normalizar con `.as_unit("ns").asi8` para aritmética temporal y SHA-256 exactos.
  - `MLflow 3.18`: serializa modelos sklearn en `skops` por defecto y exige `skops_trusted_types=["mo_trading.training.model.ModeloVolatilidad"]`.

## Decisiones vigentes
- Modelo default `Ridge` lineal (`target_transform="none"`, `ridge_alpha=1.0`, `min_prediccion=1e-6`) validado en `dev`; doble compuerta bloqueante (`WF` en `MAE` y `hold-out` en `MAE` + `QLIKE`).
- Entrenamiento reproducible offline disponible vía `uv run mo-trading train --sin-ingesta` (validando el crudo local con `validar_ohlcv`).
- Gobernanza: flujo `@sdd` Lean (`spec → plan → implement → validate`), `docs/constitucion.md` (`v2.0`) y confirmaciones previas de `GEMINI.md`.

## Archivos activos (rutas exactas)
- `GEMINI.md`, `docs/constitucion.md`, `docs/architecture.md`, `docs/api_contract.md`
- `specs/003-training-splits-metricas-modelo/{spec,plan}.md` (`implementada`)
- `config/config.yaml`, `src/mo_trading/{config,cli}.py`, `src/mo_trading/training/{splits,model,baselines,evaluate,train}.py`
- `models/volatilidad_btc_ridge_20261205_211250.{pkl,_meta.json}`, `mlflow.db`

## Próximo paso exacto
En una sesión limpia, ejecutar `/sdd spec 004-mlops-champion-challenger-bundle-ci` para especificar Fase 2 (MLflow Registry con firmas y alias `@champion`, política Champion vs Challenger, bundle determinístico de inferencia y CI en GitHub Actions).
