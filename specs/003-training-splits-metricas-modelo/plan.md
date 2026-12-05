# Plan 003 — Splits Temporales con Purga, Métricas, Calibración y Modelo Limpio

- **Spec:** [spec.md](spec.md) (`aprobada`) · **Constitución:** [docs/constitucion.md](../../docs/constitucion.md)

## Archivos y separación lógica pura vs E/S
Sin nuevas dependencias en `pyproject.toml`. Requerirá confirmación previa del usuario antes de modificar `config/config.yaml` (Bloque 2) y antes de regenerar `data/processed/dataset_volatilidad.parquet`, `models/` y `mlflow.db` (Bloque 5).

- **`notebooks/05_validacion_training_spec003.ipynb` *(nuevo — exploración previa)*:** valida sobre `data/raw/btcusdt_1h.parquet` (`76,195` filas supervisadas de Spec 002) que `min(std_futura) > 0` y `min(vol_1d) > 0`, verifica cero solapamiento en splits con purga `24h`, compara **solo sobre `dev`** modelo lineal vs `log` vs `log_smearing` y grilla de `alpha` en `MAE/RMSE/QLIKE/R²` y calibración por quintiles, contrasta percentiles `365d` vs histórico completo y cierra con celda final de resumen y veredicto para promover a `src/`.
- **`config/config.yaml` y `src/mo_trading/config.py` *(modificar)*:** `TrainingConfig` añade `modelo_nombre` (`"volatilidad_btc_ridge"`) y `target_transform: Literal["none", "log", "log_smearing"]` (valor por defecto y `ridge_alpha` según veredicto de Bloque 1); `Config` añade validador cruzado exigiendo `gap_walkforward >= target.horizonte_horas` y `gap_holdout >= target.horizonte_horas` (`RF-1, RF-7`).
- **`src/mo_trading/training/splits.py` *(modificar — núcleo puro)*:** preserva `DatetimeIndex` UTC (elimina `reset_index(drop=True)`). `hold_out_split(data, frac_holdout, gap_horas)` y `walk_forward_splits(X, n_splits, gap_horas)` purgan por marca temporal real (`t_train <= t_eval_inicio - gap_horas`) y lanzan `ValueError` si `gap_horas < 0`, el índice es inválido o alguna partición/fold queda vacía (`RF-1`).
- **`src/mo_trading/training/model.py` *(modificar — núcleo puro)*:** `construir_pipeline(cfg_training=None, *, alpha=None, target_transform=None)` construye `StandardScaler + Ridge` con soporte para la transformación ganadora (wrapper serializable `BaseEstimator`/`RegressorMixin` con corrección de sesgo *smearing* ajustada en `fit` si aplica) garantizando predicciones finitas y `> 0` (`RF-4`).
- **`src/mo_trading/training/evaluate.py` y `baselines.py` *(modificar — núcleo puro)*:** añade `calcular_qlike(y_true, y_pred)` (rechaza no finitos o `<= 0`), `calcular_metricas_volatilidad` (`MAE/RMSE/QLIKE/R²`), `evaluar_contra_baseline` (reutilizando `baseline_naive`), `walk_forward_evaluacion` (puerta `MAE < MAE_baseline` en `>= min_ventanas_positivas_frac`) y `evaluar_holdout` (puerta bloqueante `MAE < MAE_baseline` y `QLIKE < QLIKE_baseline`) (`RF-2, RF-3`).
- **`src/mo_trading/training/train.py` *(modificar — helpers puros + borde MLflow/disco)*:** helpers puros con `referencia_utc` inyectable: `calcular_huella_dataset_supervisado` (SHA-256 sobre índice `ns` + columnas `float64`), `calcular_percentiles_regimen(y, ventana_dias)` (`p33`, `p66`, rejilla `p0..p100`, `cobertura_efectiva_dias`) y `construir_metadata`. Orquestador `entrenar_y_registrar(dev, holdout, data, feats, cfg=None, *, huella_raw=None, referencia_utc=None)` aplica doble compuerta (`walk_forward` → `holdout`), registra corridas rechazadas con todas sus métricas sin guardar modelo, y al aprobar persiste artefacto local y registro MLflow bajo `cfg.training.modelo_nombre` (`RF-3, RF-5, RF-6`).
- **`src/mo_trading/cli.py` *(modificar — borde CLI)*:** añade flag `--sin-ingesta` en `mo-trading train` (`ejecutar_train(cfg, omitir_ingesta=False, referencia_utc=None)`) validando el parquet local existente con `validar_ohlcv` de Spec 001 y propagando `gap_holdout`, `cfg` y `huella_raw` (`RF-7`).

## Interfaz externa y decisiones clave
- **CLI compatible hacia atrás (`mo-trading train [--sin-ingesta]`):** mantiene la ingesta previa por defecto (compatibilidad con tests existentes) y ofrece `--sin-ingesta` para ejecuciones reproducibles/offline verificadas contra `validar_ohlcv` en lugar de introducir un subcomando separado.
- **Purga por marca temporal real (`t_train <= t_eval_inicio - gap_horas`) en lugar de conteo fijo de filas:** ante huecos descartados en Spec 002, asegura el invariante exacto de no solapamiento `(t, t + H]` en `hold-out` y *walk-forward* preservando el `DatetimeIndex` UTC requerido para los percentiles `365d`.
- **Rejilla de percentiles `p0..p100` (101 valores) en `meta.json` en vez de guardar la serie completa de 365d:** habilita `percentil_regimen` continuo en Fase 3 con tamaño mínimo (~2 KB) sin acoplar la API al dataset histórico.
- **Nombre de artefacto local `{modelo_nombre}_{version}.{pkl,_meta.json}`:** alinea disco, `meta.json`, MLflow Registry y `docs/api_contract.md` (`volatilidad_btc_ridge`).

## Bloques de ejecución

- [x] **Bloque 1 — Validación empírica previa sobre histórico limpio**
  - **Archivos:** `notebooks/05_validacion_training_spec003.ipynb` · **RF:** `RF-1, RF-2, RF-4, RF-5`, Criterio 1.
  - **Hecho cuando:** el notebook corre limpio sobre `data/raw/btcusdt_1h.parquet`, verifica positividad de `std_futura` y `vol_1d`, cero fuga en purgas `24h`, tabla comparativa en `dev` (lineal vs `log` vs `log_smearing` y `alpha`), diagnóstico de calibración, contraste `365d` vs histórico y cierra con celda de resumen conciso y veredicto para promover a `src/`.

- [x] **Bloque 2 — Configuración validada, splits con purga y pipeline calibrado** *(confirmar antes de editar `config/config.yaml`)*
  - **Archivos:** `config/config.yaml`, `src/mo_trading/config.py`, `src/mo_trading/training/{splits,model}.py`, `tests/test_{config,splits,model}.py` · **RF:** `RF-1, RF-4, RF-7`.
  - **Hecho cuando:** `Config` rechaza `gap < horizonte_horas` y valida `modelo_nombre` y `target_transform`; `splits.py` purga por tiempo preservando `DatetimeIndex` UTC (incluso con huecos en la frontera); `model.py` implementa la variante ganadora de Bloque 1 con predicciones finitas `> 0` y serializable; `uv run pytest -q`, `uv run ruff check .` y `uv run ruff format --check .` pasan en verde.

- [x] **Bloque 3 — Métricas, doble compuerta, percentiles `365d` y trazabilidad MLflow**
  - **Archivos:** `src/mo_trading/training/{baselines,evaluate,train}.py`, `tests/test_{evaluate,training}.py` · **RF:** `RF-2, RF-3, RF-5, RF-6`.
  - **Hecho cuando:** `evaluate.py` calcula `MAE/RMSE/QLIKE/R²` vs `vol_1d`, rechaza valores `<= 0`/no finitos en `QLIKE` y evalúa compuertas `walk-forward` y `hold-out`; `train.py` calcula percentiles `365d` (`p33/p66`, rejilla `p0..p100`, cobertura real en historias `< 365d`), SHA-256 del dataset y bloquea guardado/registro tanto ante rechazo en *walk-forward* como en `hold-out` conservando métricas en MLflow; `uv run pytest -q` y `uv run ruff` en verde.

- [x] **Bloque 4 — Modo reproducible sin descarga en vivo e integración CLI**
  - **Archivos:** `src/mo_trading/cli.py`, `tests/test_cli.py` · **RF:** `RF-1, RF-6, RF-7`.
  - **Hecho cuando:** `mo-trading train --sin-ingesta` valida `raw_path` vía `validar_ohlcv` sin invocar `ccxt`, falla con código `1` si el crudo falta o es inválido, pasa `gap_holdout`, `cfg` y `huella_raw` al entrenamiento; tests de CLI (con y sin ingesta) más `uv run pytest -q` y `uv run ruff` en verde.

- [x] **Bloque 5 — Regeneración limpia de dataset procesado y modelo productivo** *(confirmar antes de sobrescribir `data/`, `models/`, `mlflow.db`)*
  - **Archivos/artefactos:** `data/processed/dataset_volatilidad.parquet`, `models/volatilidad_btc_ridge_*.{pkl,_meta.json}`, `mlflow.db` · **RF:** Criterio 3.
  - **Hecho cuando:** `uv run mo-trading train --sin-ingesta` completa en verde sobre `data/raw/btcusdt_1h.parquet`, supera ambas puertas (`walk-forward` y `hold-out`), genera el dataset limpio, artefacto local + `meta.json` trazable (percentiles `365d`, `p0..p100`, SHA-256) y corrida `aprobado` en MLflow; suite completa (`pytest`, `ruff check`, `ruff format --check`) en verde.
