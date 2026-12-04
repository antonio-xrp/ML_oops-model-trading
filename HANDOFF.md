# HANDOFF.md — mo_trading

> Foto viva de estado para abrir sesiones limpias entre fases (sobrescribir con `/handoff`, no acumular histórico).

## Objetivo activo
Iniciar **Fase 1 · Spec 002** (desacoplar `features/volatility.py` de `labeling/` para paridad train/serve y tratar matemáticamente los huecos `> 1h` en el cálculo de retornos, features y target).

## Estado verificado (2026-12-04)
- **Fase 0:** cerrada.
- **Spec 001 (`001-ingesta-validacion-datos`): CERRADA (`implementada`, veredicto `CUMPLIDA`) y refactorizada.**
  - `src/mo_trading/data/validation.py` (`364` líneas, validación vectorial NumPy) y `src/mo_trading/data/ingest.py` (`278` líneas, resiliencia CCXT `v4.5.91`, `_resultado(...)` único y persistencia atómica), `src/mo_trading/cli.py`, `config/config.yaml` (`limite_por_request: 1000`, `max_reintentos: 3`, `backoff_base_segundos: 1.0`).
  - Verificación real: `uv run pytest -q` (`66 passed`), `uv run ruff check .` y `uv run ruff format --check .` (`37 files already formatted`) en verde.
  - **Ingesta en vivo probada con éxito:** `data/raw/btcusdt_1h.parquet` actualizado a **`78,115` velas** (`2018-01-01` → `2026-12-04T20:00Z`), `aprobado` (`0` errores bloqueantes, `16.8 ms`), `27` huecos `> 1h` (`122h` faltantes, máx. `34h`), `3` velas `volume == 0`, SHA-256 `e5611ee6145b92750a9d8e89dc9e186a1ad6c663ac66f6ab026433b563f8259c`.
- **Hallazgo técnico vigente (`pandas 3.1`):** Parquet carga índice en `datetime64[us, UTC]` y `Timestamp.as_unit("ms").value` sigue devolviendo `ns` (usar `as_unit("ns").value // 1_000_000` para ms).

## Decisiones vigentes
- Flujo `@sdd` Lean en 4 fases (`spec → plan → implement → validate`), `docs/constitucion.md` (`v2.0`, 10 principios con *Paridad train/serve*) y `GEMINI.md` minimalista (`12` líneas, criterio DRY y código proporcional al problema).
- `data/raw/` conserva el histórico real sin imputar huecos; el manejo matemático de los `27` huecos (`122h`) al calcular log-retornos y ventanas rolling pertenece a **Spec 002**.
- Deuda diferida a **Spec 003**: añadir `gap_holdout=24` en `training/splits.py`, percentiles de régimen sobre ventana reciente de `365d` (`docs/api_contract.md`), métricas `MAE/RMSE/QLIKE/R²` y regeneración limpia de dataset/modelo.

## Archivos activos (rutas exactas)
- `GEMINI.md`, `docs/constitucion.md`, `specs/001-ingesta-validacion-datos/{spec,plan}.md` (`implementada`).
- `src/mo_trading/features/volatility.py` y `src/mo_trading/labeling/volatility_target.py` — foco principal de Spec 002.
- `tests/test_feature.py`, `tests/test_labeling.py`, `src/mo_trading/cli.py` — módulos impactados en Spec 002.

## Próximo paso exacto
En una sesión limpia, ejecutar `/sdd spec 002-features-paridad-gaps` para desacoplar `features/volatility.py` de `labeling/` (paridad train/serve) y definir el tratamiento de huecos `> 1h` en retornos, features y target.
