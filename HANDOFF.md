# HANDOFF.md — mo_trading

> Foto viva de estado para abrir sesiones limpias entre fases (sobrescribir con `/handoff`, no acumular histórico).

## Objetivo activo
Completar **Fase 1 · Spec 001** (ingesta incremental, resiliencia CCXT y validación OHLCV de `BTC/USDT 1h`) con el flujo `@sdd` Lean.

## Estado verificado (2026-12-04)
- **Spec 001 aprobada y planificada:** `specs/001-ingesta-validacion-datos/spec.md` (`46` líneas, `aprobada`) y `plan.md` (`36` líneas, 4 bloques cohesivos).
- **Bloque 1 completado (`1 de 4`):** `notebooks/03_validacion_ingesta_spec001.ipynb` ejecutado sobre `data/raw/btcusdt_1h.parquet` (`77,587` velas, `2018-01-01` → `2026-11-12` UTC): `aprobado` (`0` errores bloqueantes `RF-4`/`RF-5`), `27` huecos `> 1h` (máx. `34h`), `3` velas `volume == 0`, SHA-256 `3f1fbe87...25c90` idéntico en `us`/`ns`.
- **Verificación actual:** `uv run pytest -q` (`18 passed`), `uv run ruff check .` y `uv run ruff format --check .` (`34 files already formatted`) en verde.
- **Hallazgos CCXT `v4.5.91` (Context7 MCP):** `binance.fetch_ohlcv` retorna `[open_time_ms, O, H, L, C, V]` (`maxLimit=1000`, incluye vela abierta); reintentar con backoff solo en `ccxt.NetworkError`, fallar rápido en `ccxt.ExchangeError`, validar `has["fetchOHLCV"]`/`parse8601` y exigir avance estricto `ultimo_ts + 1 > since`.

## Decisiones vigentes
- **Confirmado por el usuario:** agregar en `config/config.yaml` (`data:`) y `DataConfig` los campos `limite_por_request: 1000`, `max_reintentos: 3`, `backoff_base_segundos: 1.0`.
- Activo `BTC/USDT`, `1h`, horizonte `24h`, `binance`; sin nuevas dependencias MVP; `validation.py` compacto (~180–220 líneas) + tests concisos parametrizados derivados de `spec.md`.
- Deuda diferida a specs siguientes: desacoplar `features/volatility.py` de `labeling/` (Spec 002) y añadir `gap_holdout=24` en `training/splits.py` + reentrenar modelo limpio (Spec 003).

## Archivos activos (rutas exactas)
- `specs/001-ingesta-validacion-datos/spec.md` y `plan.md` — spec aprobada y checklist de 4 bloques (`Bloque 1 [x]`, `Bloques 2–4 [ ]`).
- `notebooks/03_validacion_ingesta_spec001.ipynb` — exploración ejecutada (solo lectura tras promoción).
- `config/config.yaml`, `src/mo_trading/config.py`, `tests/test_config.py` — próximos a actualizar en Bloque 2.
- `src/mo_trading/data/ingest.py` y `src/mo_trading/cli.py` — próximos en Bloques 3 y 4.

## Próximo paso exacto
Ejecutar `/sdd implement 001-ingesta-validacion-datos Bloque 2` (campos en `config/config.yaml` + `DataConfig` y núcleo puro compacto `src/mo_trading/data/validation.py` + `tests/test_data_validation.py`).
