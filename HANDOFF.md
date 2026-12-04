# HANDOFF.md — mo_trading

> Foto viva de estado para abrir sesiones limpias entre fases (sobrescribir con `/handoff`, no acumular histórico).

## Objetivo activo
Completar **Fase 1 · Spec 001** (ingesta incremental, resiliencia CCXT y validación OHLCV de `BTC/USDT 1h`) con el flujo `@sdd` Lean.

## Estado verificado (2026-12-04)
- **Spec 001 (`2 de 4` bloques completados):**
  - **Bloque 1 `[x]`:** `notebooks/03_validacion_ingesta_spec001.ipynb` verificado sobre `data/raw/btcusdt_1h.parquet` (`77,587` velas, `0` errores bloqueantes, `27` huecos máx. `34h`, `3` velas `volume == 0`, SHA-256 `3f1fbe87...25c90`).
  - **Bloque 2 `[x]`:** externalizados `limite_por_request: 1000`, `max_reintentos: 3`, `backoff_base_segundos: 1.0` en `config/config.yaml` + `DataConfig`; implementado núcleo puro completo en `src/mo_trading/data/validation.py` (`382` líneas) + `tests/test_data_validation.py` (`285` líneas).
- **Verificación actual:** `uv run pytest -q` (`54 passed`), `uv run ruff check .` (`All checks passed!`), `uv run ruff format --check .` (`36 files already formatted`).
- **Hallazgos CCXT `v4.5.91` (Context7 MCP):** `binance.fetch_ohlcv` retorna `[open_time_ms, O, H, L, C, V]` (`maxLimit=1000`, incluye vela abierta); reintentar con backoff solo en `ccxt.NetworkError`, fallar rápido en `ccxt.ExchangeError`, validar `has["fetchOHLCV"]`/`parse8601` y exigir avance estricto `ultimo_ts + 1 > since`.

## Decisiones vigentes
- Activo `BTC/USDT`, `1h`, horizonte `24h`, `binance`; sin nuevas dependencias MVP; `ResultadoIngesta` ya vive en `validation.py` para evitar imports circulares con `ingest.py`.
- Deuda diferida a specs siguientes: desacoplar `features/volatility.py` de `labeling/` (Spec 002) y añadir `gap_holdout=24` en `training/splits.py` + reentrenar modelo limpio (Spec 003).

## Archivos activos (rutas exactas)
- `specs/001-ingesta-validacion-datos/spec.md` y `plan.md` — spec aprobada y checklist (`Bloques 1–2 [x]`, `Bloques 3–4 [ ]`).
- `src/mo_trading/data/validation.py` y `tests/test_data_validation.py` — núcleo puro completo.
- `src/mo_trading/data/ingest.py` y `tests/test_data_ingest.py` *(por crear)* — Bloque 3.
- `src/mo_trading/cli.py` y `tests/test_cli.py` — Bloque 4.

## Próximo paso exacto
Ejecutar `/sdd implement 001-ingesta-validacion-datos Bloque 3` (borde de E/S, resiliencia `ccxt.NetworkError` vs `ExchangeError`, persistencia atómica e ingesta incremental en `src/mo_trading/data/ingest.py` + `tests/test_data_ingest.py`).
