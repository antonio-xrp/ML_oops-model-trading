# HANDOFF.md — mo_trading

> Foto viva de estado para abrir sesiones limpias entre fases (sobrescribir con `/handoff`, no acumular histórico).

## Objetivo activo
Completar **Fase 1 · Spec 001** (ingesta incremental, resiliencia CCXT y validación OHLCV de `BTC/USDT 1h`) con el flujo `@sdd` Lean.

## Estado verificado (2026-12-04)
- **Spec 001 (`3 de 4` bloques completados):**
  - **Bloque 1 `[x]`:** `notebooks/03_validacion_ingesta_spec001.ipynb` verificado sobre `data/raw/btcusdt_1h.parquet` (`77,587` velas, `0` errores bloqueantes, `27` huecos máx. `34h`, `3` velas `volume == 0`, SHA-256 `3f1fbe87...25c90`).
  - **Bloque 2 `[x]`:** `config/config.yaml` + `DataConfig` (`limite_por_request: 1000`, `max_reintentos: 3`, `backoff_base_segundos: 1.0`); `src/mo_trading/data/validation.py` (`382` líneas) + `tests/test_data_validation.py` (`285` líneas).
  - **Bloque 3 `[x]`:** `src/mo_trading/data/ingest.py` (`309` líneas) + `tests/test_data_ingest.py` (`300` líneas) con `ClienteExchange` (Protocol), resiliencia `ccxt.NetworkError` (backoff exponencial) vs fallo inmediato en `ccxt.ExchangeError`, cursor `ultimo_ts + 1` con avance estricto, persistencia atómica y tests 100% sin red.
- **Verificación actual:** `uv run pytest -q` (`62 passed`), `uv run ruff check .` (`All checks passed!`), `uv run ruff format --check .` (`37 files already formatted`).
- **Hallazgo `pandas 3.1`:** `Timestamp.as_unit("ms").value` sigue devolviendo nanosegundos; usar `as_unit("ns").value // 1_000_000` para obtener milisegundos exactos.

## Decisiones vigentes
- Activo `BTC/USDT`, `1h`, horizonte `24h`, `binance`; sin nuevas dependencias MVP.
- Deuda diferida a specs siguientes: desacoplar `features/volatility.py` de `labeling/` (Spec 002) y añadir `gap_holdout=24` en `training/splits.py` + reentrenar modelo limpio (Spec 003).

## Archivos activos (rutas exactas)
- `specs/001-ingesta-validacion-datos/spec.md` y `plan.md` — spec aprobada y checklist (`Bloques 1–3 [x]`, `Bloque 4 [ ]`).
- `src/mo_trading/data/validation.py`, `src/mo_trading/data/ingest.py` y sus tests — completos.
- `src/mo_trading/cli.py` y `tests/test_cli.py` — Bloque 4 pendiente.

## Próximo paso exacto
Ejecutar `/sdd implement 001-ingesta-validacion-datos Bloque 4` (integrar `ejecutar_ingesta_validada` + códigos de salida `0`/`1` en `src/mo_trading/cli.py` + `tests/test_cli.py` y verificación en frío sobre `data/raw/btcusdt_1h.parquet`), luego `/sdd validate 001-ingesta-validacion-datos`.
