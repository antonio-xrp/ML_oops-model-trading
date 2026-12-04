# HANDOFF.md — mo_trading

> Foto viva de estado para abrir sesiones limpias entre fases (sobrescribir con `/handoff`, no acumular histórico).

## Objetivo activo
**Fase 1 · Spec 002 (`002-features-paridad-gaps`):** `plan.md` listo (pendiente de aprobación) para ejecutar **Bloque 1** (validación empírica en notebook) y luego promover a `src/`.

## Estado verificado (2026-12-04)
- **Fase 0 y Spec 001 (`001-ingesta-validacion-datos`):** cerradas (`implementada`, `CUMPLIDA`).
  - `data/raw/btcusdt_1h.parquet`: `78,115` velas (`2018-01-01` → `2026-12-04T20:00Z`), `27` huecos `> 1h` (`122h` faltantes, máx. `34h`), `3` velas con `volume == 0`, SHA-256 `e5611ee6145b92750a9d8e89dc9e186a1ad6c663ac66f6ab026433b563f8259c`.
  - Última verificación previa: `uv run pytest -q` (`66 passed`), `uv run ruff check .` y `uv run ruff format --check .` en verde (sin cambios de código desde entonces).
- **Spec 002 (`specs/002-features-paridad-gaps/`):** `spec.md` **`aprobada`** (`RF-1` a `RF-7`) y `plan.md` generado (`4` bloques pendientes `[ ]`).
- **SDD actualizado:** `.agents/skills/sdd/SKILL.md` exige cerrar cada notebook de validación con una celda final de resumen conciso y veredicto para promover a `src/`.
- **Hallazgo técnico vigente (`pandas 3.1`):** Parquet carga índice en `datetime64[us, UTC]` y `Timestamp.as_unit("ms").value` devuelve `ns` (usar `as_unit("ns").value // 1_000_000` para ms).

## Decisiones vigentes
- **Spec 002 aprobada:**
  - Retorno horario único compartido sobre malla `1h` UTC: si falta `t - 1h`, el retorno en `t` es `NaN` (no se normalizan saltos multi-hora).
  - Features (`vol_6h`, `vol_1d`, `vol_1w`, `vol_1m`, `vol_rel`): ventanas sobre tiempo calendario `(t - W, t]`, warm-up calendario completo (`t >= t_0 + W` y `t >= t_0 + (W_vol - 1)h`), cobertura mínima configurable con valor inicial `0.90` (`0` filas perdidas en `vol_1m` sobre datos reales), `vol_rel = NaN` si media móvil de volumen es `0`.
  - Target (`std_futura`): `100%` estricto en `(t, t + H]` (`648` filas descartadas sobre datos reales, `< 0.83%`).
  - Ventanas, horizonte y cobertura mínima externalizados en `config/config.yaml` (pedir confirmación al editarlo en implementación).
  - Validar primero en `notebooks/` sobre `data/raw/btcusdt_1h.parquet` antes de promover la lógica a `src/`.
- **Deuda diferida a Spec 003:** `gap_holdout=24` en `training/splits.py`, percentiles de régimen sobre `365d`, métricas `MAE/RMSE/QLIKE/R²` y regeneración limpia de dataset/modelo.

## Archivos activos (rutas exactas)
- `specs/002-features-paridad-gaps/spec.md` (`aprobada`), `specs/002-features-paridad-gaps/plan.md` (`4` bloques `[ ]`)
- `config/config.yaml`, `src/mo_trading/config.py`
- `src/mo_trading/features/volatility.py`, `src/mo_trading/labeling/volatility_target.py`, `src/mo_trading/cli.py`
- `tests/test_feature.py`, `tests/test_labeling.py`, `tests/test_cli.py`, `tests/test_config.py`

## Próximo paso exacto
Aprobar `specs/002-features-paridad-gaps/plan.md` y ejecutar `/sdd implement 002-features-paridad-gaps Bloque 1` (`notebooks/04_validacion_features_gaps_spec002.ipynb`).
