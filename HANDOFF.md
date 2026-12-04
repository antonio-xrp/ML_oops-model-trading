# HANDOFF.md — mo_trading

> Foto viva de estado para abrir sesiones limpias entre fases (sobrescribir con `/handoff`, no acumular histórico).

## Objetivo activo
Iniciar **Fase 1 · Spec 002** (desacoplar `features/volatility.py` de `labeling/` para garantizar paridad train/serve y tratar matemáticamente los huecos `> 1h` en el cálculo de retornos y volatilidad).

## Estado verificado (2026-12-04)
- **Fase 0:** cerrada.
- **Spec 001 (`001-ingesta-validacion-datos`): CERRADA (`implementada`, veredicto `CUMPLIDA`).**
  - `4 de 4` bloques completados: notebook `03_validacion_ingesta_spec001.ipynb`, config externalizada (`limite_por_request: 1000`, `max_reintentos: 3`, `backoff_base_segundos: 1.0`), `src/mo_trading/data/validation.py` (`382` líneas), `src/mo_trading/data/ingest.py` (`309` líneas, resiliencia CCXT `v4.5.91` + persistencia atómica), integración CLI `mo-trading` (`0`/`1`) y suites sin red.
  - Verificación real: `uv run pytest -q` (`66 passed`), `uv run ruff check .` y `uv run ruff format --check .` (`37 files already formatted`) en verde.
  - Datos reales (`data/raw/btcusdt_1h.parquet`): `77,587` velas (`2018-01-01` → `2026-11-12` UTC), `aprobado` (`0` errores bloqueantes), **`27` huecos `> 1h` (`122` horas faltantes, máx. `34h`)**, `3` velas `volume == 0`, SHA-256 `3f1fbe87922621deb67d3f8d94c908343688dec98b4dd4439c216cab29025c90`.
- **Hallazgo técnico vigente (`pandas 3.1`):** Parquet carga índice en `datetime64[us, UTC]` y `Timestamp.as_unit("ms").value` sigue devolviendo `ns` (usar `as_unit("ns").value // 1_000_000` para ms).

## Decisiones vigentes
- Flujo `@sdd` Lean en 4 fases (`spec → plan → implement → validate`), `docs/constitucion.md` (`v2.0`, 10 principios con *Paridad train/serve*) y `GEMINI.md` minimalista.
- `data/raw/` conserva el histórico real sin imputar huecos; el manejo matemático de los `27` huecos (`122h`) al calcular log-retornos y ventanas rolling pertenece a **Spec 002**.
- Deuda diferida a **Spec 003**: añadir `gap_holdout=24` en `training/splits.py`, métricas completas (`MAE/RMSE/QLIKE/R²`), evaluar calibración/log-target y regenerar dataset/modelo limpio.

## Archivos activos (rutas exactas)
- `specs/001-ingesta-validacion-datos/spec.md` (`implementada`) y `plan.md` (`4/4 [x]`).
- `src/mo_trading/features/volatility.py` y `src/mo_trading/labeling/volatility_target.py` — foco principal de Spec 002.
- `tests/test_feature.py`, `tests/test_labeling.py`, `src/mo_trading/cli.py` — módulos impactados en Spec 002.

## Próximo paso exacto
En una sesión limpia, ejecutar `/sdd spec 002-features-paridad-gaps` para desacoplar `features/volatility.py` de `labeling/` (paridad train/serve) y definir el tratamiento de huecos `> 1h` en retornos, features y target.
