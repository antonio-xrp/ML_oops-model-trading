# HANDOFF.md — mo_trading

> Foto viva de estado para abrir sesiones limpias entre fases (sobrescribir con `/handoff`, no acumular histórico).

## Objetivo activo
Completar **Fase 1 · Spec 001** (ingesta incremental y validación OHLCV de `BTC/USDT 1h`).

## Estado verificado (2026-12-02)
- **Fase 0:** cerrada. **Spec 001 (`T1`–`T3`):** completadas (`82 passed`, `ruff check .` y `ruff format --check .` en verde).
- **Datos reales (`data/raw/btcusdt_1h.parquet`):** 77,587 velas (`2018-01-01` → `2026-11-12` UTC), `0` errores bloqueantes, `27` huecos `> 1h` (máx `34h`), `3` velas con `volume == 0`.
- **Hallazgo `pandas 3.1`:** el Parquet carga con índice `datetime64[us, UTC]`; normalizar siempre con `.as_unit("ns")` para alineación horaria y hash SHA-256.
- **Gobernanza y skills reformulados (estilo Gemini 4 Neon):** `AGENTS.md` → `GEMINI.md` minimalista; `MEMORY.md` → `HANDOFF.md` + `/handoff`; 10 skills SDD consolidados en `.agents/skills/sdd/` + `references/*.md`; `docs/constitucion.md` (`v2.0`) sin cambios.

## Decisiones vigentes
- Activo `BTC/USDT`, `1h`, horizonte `24h`, `binance`; dependencias mínimas MVP (FastAPI entra en Fase 3).
- Contrato API cerrado en `docs/api_contract.md` (percentiles de régimen sobre ventana reciente 365d).
- Deuda diferida a specs posteriores: desacoplar `features/volatility.py` de `labeling/` (Spec 002), añadir `gap_holdout=24` en `training/splits.py` (Spec 003) y regenerar modelo limpio.

## Archivos activos (rutas exactas)
- `GEMINI.md` — reglas mínimas del proyecto.
- `.agents/skills/handoff/SKILL.md` y `.agents/skills/sdd/SKILL.md` (`references/*.md`) — únicos 2 skills del proyecto.
- `specs/001-ingesta-validacion-datos/spec.md`, `plan.md`, `tasks.md` — spec aprobada (`T1`–`T3` hechas, `T4`–`T10` pendientes).
- `src/mo_trading/data/validation.py` y `tests/test_data_validation.py` — núcleo puro en progreso.
- `src/mo_trading/data/ingest.py` y `src/mo_trading/cli.py` — próximos módulos a modificar (`T6`–`T9`).

## Próximo paso exacto
Ejecutar `/sdd implement 001-ingesta-validacion-datos T4` (`detectar_anomalias_mercado` y `validar_ohlcv` en `src/mo_trading/data/validation.py`).
