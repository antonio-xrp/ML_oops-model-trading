# HANDOFF.md — mo_trading

> Foto viva de estado para abrir sesiones limpias entre fases (sobrescribir con `/handoff`, no acumular histórico).

## Objetivo activo
**Fase 1 · Spec 002 (`002-features-paridad-gaps`):** **Bloques 1–3 completados (`[x]`)**; siguiente paso: **Bloque 4** (`labeling/volatility_target.py`, `tests/test_labeling.py`, `cli.py`, `tests/test_cli.py`) y luego `/sdd validate 002-features-paridad-gaps`.

## Estado verificado (2026-12-04)
- **Fase 0 y Spec 001 (`001-ingesta-validacion-datos`):** cerradas (`implementada`, `CUMPLIDA`).
  - `data/raw/btcusdt_1h.parquet`: `78,115` velas (`2018-01-01` → `2026-12-04T20:00Z`), `27` huecos `> 1h` (`122h` faltantes, máx. `34h`), `3` velas `volume == 0`, SHA-256 `e5611ee6145b92750a9d8e89dc9e186a1ad6c663ac66f6ab026433b563f8259c`.
- **Spec 002 (`specs/002-features-paridad-gaps/`):** `spec.md` **`aprobada`**, `plan.md` aprobado (**Bloques 1–3 `[x]`**, **Bloque 4 `[ ]`**).
  - **Bloque 1 (`[x]`):** `notebooks/04_validacion_features_gaps_spec002.ipynb` ejecutado sobre datos reales (`27` saltos multi-hora → `0`, hueco `34h` `+0.060542` → `NaN`, dataset supervisado `76,195` filas `-1.52%` vs `-19.26%` estricto, `vol_1m = 0` NaN, `3` velas `volume == 0` → `vol_rel = 0.0`, `0` infinitos, `max_abs_diff = 0.00e+00`, invarianza causal `OK`, veredicto `APTO PARA PROMOVER A src/`).
  - **Bloque 2 (`[x]`):** `config/config.yaml`, `src/mo_trading/config.py` y `tests/test_config.py` actualizados (`ventanas_volatilidad_horas`, `ventana_volumen_horas: 20`, `cobertura_minima: 0.9`, `horizonte_horas >= 2`, validador de coherencia con `nombres`).
  - **Bloque 3 (`[x]`):** `src/mo_trading/features/volatility.py` desacoplado de `labeling/` (`validar_serie_horaria`, `_retornos_log_en_malla`, `calcular_retornos_log_horarios`, `construir_features_volatilidad`) y `tests/test_feature.py` ampliado (`28` tests cubriendo `RF-1..RF-5`).
- **Verificación real recién ejecutada:** `uv run pytest -q` (`99 passed`), `uv run ruff check .` (`All checks passed!`) y `uv run ruff format --check .` (`39 files already formatted`).
- **Working tree sin commit:** cambios de Bloques 1–3 listos en `config/config.yaml`, `src/mo_trading/config.py`, `src/mo_trading/features/volatility.py`, `tests/test_config.py`, `tests/test_feature.py`, `specs/002-features-paridad-gaps/plan.md`, `notebooks/04_validacion_features_gaps_spec002.ipynb`, `HANDOFF.md`.
- **Hallazgo técnico vigente (`pandas 3.1`):** Parquet carga índice en `datetime64[us, UTC]`; para alineación a `1h` usar `.as_unit("ns").asi8 % 3_600_000_000_000 == 0` y `pd.date_range(t0, t_end, freq="1h")` preservando unidad/tz.

## Decisiones vigentes
- **Spec 002 aprobada:**
  - Dependencia unidireccional `labeling → features` (`features/volatility.py` nunca importa `labeling/`).
  - Retorno horario único compartido sobre malla `1h` UTC: si falta `t - 1h`, el retorno en `t` es `NaN` (no se normalizan saltos multi-hora ni se imputan precios en crudos).
  - Features (`vol_6h`, `vol_1d`, `vol_1w`, `vol_1m`, `vol_rel`): ventanas calendario `(t - W, t]`, warm-up calendario completo (`t >= t_0 + W` y `t >= t_0 + (W_vol - 1)h`), `cobertura_minima = 0.90`, `vol_rel = NaN` si media móvil es `0`.
  - Target (`std_futura`): `100%` estricto en `(t, t + H]`.
- **SDD actualizado:** `.agents/skills/sdd/SKILL.md` exige celda final de resumen conciso y veredicto en cada notebook de validación.
- **Deuda diferida a Spec 003:** `gap_holdout=24` en `training/splits.py`, percentiles de régimen sobre `365d`, métricas `MAE/RMSE/QLIKE/R²` y regeneración limpia de dataset/modelo.

## Archivos activos (rutas exactas)
- `specs/002-features-paridad-gaps/spec.md` (`aprobada`), `specs/002-features-paridad-gaps/plan.md` (Bloques 1–3 `[x]`, Bloque 4 `[ ]`)
- `notebooks/04_validacion_features_gaps_spec002.ipynb` (validado)
- `src/mo_trading/labeling/volatility_target.py`, `tests/test_labeling.py`, `src/mo_trading/cli.py`, `tests/test_cli.py` — foco inmediato (**Bloque 4**)

## Próximo paso exacto
Ejecutar `/sdd implement 002-features-paridad-gaps Bloque 4` (`src/mo_trading/labeling/volatility_target.py`, `tests/test_labeling.py`, `src/mo_trading/cli.py`, `tests/test_cli.py`).
