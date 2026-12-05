# HANDOFF.md — mo_trading

> Foto viva de estado para abrir sesiones limpias entre fases (sobrescribir con `/handoff`, no acumular histórico).

## Objetivo activo
Iniciar **Fase 1 · Spec 003 (`003-training-splits-metricas-modelo`)**: incorporar `gap_holdout=24` en `training/splits.py`, percentiles de régimen sobre ventana reciente de `365d` (`docs/api_contract.md`), métricas `MAE/RMSE/QLIKE/R²`, evaluación de calibración/log-target y regeneración limpia del dataset y modelo productivo.

## Estado verificado (2026-12-04)
- **Fase 0 y Spec 001 (`001-ingesta-validacion-datos`):** cerradas (`implementada`, `CUMPLIDA`).
  - `data/raw/btcusdt_1h.parquet`: `78,115` velas (`2018-01-01` → `2026-12-04T20:00Z`), `27` huecos `> 1h` (`122h` faltantes, máx. `34h`), `3` velas `volume == 0`, SHA-256 `e5611ee6145b92750a9d8e89dc9e186a1ad6c663ac66f6ab026433b563f8259c`.
- **Spec 002 (`002-features-paridad-gaps`): CERRADA (`implementada`, veredicto `CUMPLIDA`).**
  - `src/mo_trading/features/volatility.py` desacoplado de `labeling/` (`validar_serie_horaria`, `calcular_retornos_log_horarios`, `construir_features_volatilidad`), `src/mo_trading/labeling/volatility_target.py` (target `100%` estricto en `(t, t + H]`), `src/mo_trading/cli.py` (ensamblaje independiente en `ejecutar_train`), `config/config.yaml` y `src/mo_trading/config.py` (`ventanas_volatilidad_horas`, `ventana_volumen_horas: 20`, `cobertura_minima: 0.9`, `horizonte_horas >= 2`).
  - Notebook validado con resumen final: `notebooks/04_validacion_features_gaps_spec002.ipynb` (`27` saltos multi-hora → `0`, `76,195` filas supervisadas limpias, `0` infinitos, `vol_rel = 0.0` en `volume == 0`, invarianza causal `OK`).
  - Verificación real: `uv run pytest -q` (`112 passed`), `uv run ruff check .` (`All checks passed!`), `uv run ruff format --check .` (`39 files already formatted`), chequeo en frío de `src/` sobre `data/raw/btcusdt_1h.parquet` en verde.
- **Hallazgo técnico vigente (`pandas 3.1`):** Parquet carga índice en `datetime64[us, UTC]` y `Timestamp.as_unit("ms").value` devuelve `ns`; para aritmética temporal exacta usar `.as_unit("ns").asi8`.

## Decisiones vigentes
- Flujo `@sdd` Lean en 4 fases (`spec → plan → implement → validate`), `docs/constitucion.md` (`v2.0`) y regla transversal de cerrar cada notebook de validación con una celda final de resumen conciso y veredicto para promover a `src/`.
- Dependencia unidireccional `labeling → features` (`features/` nunca importa `labeling/`); datos crudos en `data/raw/` nunca se imputan (`NaN` solo en malla horaria temporal en memoria).
- **Foco inmediato (Spec 003):** cerrar las deudas restantes de Fase 1 en `src/mo_trading/training/` (`splits.py`, `evaluate.py`, `train.py`, `baselines.py`, `model.py`) y regenerar `data/processed/dataset_volatilidad.parquet` y modelo (pedir confirmación antes de sobrescribir `data/`, `models/` o `mlflow.db`).

## Archivos activos (rutas exactas)
- `GEMINI.md`, `docs/constitucion.md`, `docs/architecture.md`, `docs/api_contract.md`
- `specs/002-features-paridad-gaps/{spec,plan}.md` (`implementada`)
- `src/mo_trading/training/` (`splits.py`, `baselines.py`, `model.py`, `evaluate.py`, `train.py`) — foco principal de Spec 003
- `config/config.yaml`, `src/mo_trading/config.py`, `src/mo_trading/cli.py`, `tests/`

## Próximo paso exacto
En una sesión limpia, ejecutar `/sdd spec 003-training-splits-metricas-modelo` para especificar `gap_holdout=24`, percentiles de régimen sobre `365d`, métricas `MAE/RMSE/QLIKE/R²`, evaluación de calibración/log-target y regeneración limpia de dataset y modelo.
