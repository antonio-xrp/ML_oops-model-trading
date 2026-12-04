# HANDOFF.md — mo_trading

> Foto viva de estado para abrir sesiones limpias entre fases (sobrescribir con `/handoff`, no acumular histórico).

## Objetivo activo
Ejecutar la auditoría final **`/sdd validate 001-ingesta-validacion-datos`** para cerrar **Spec 001** y pasar a **Spec 002** (desacoplar `features/volatility.py` de `labeling/` y tratar huecos `> 1h`).

## Estado verificado (2026-12-04)
- **Spec 001 (`4 de 4` bloques implementados — pendiente solo `validate`):**
  - **Bloque 1 `[x]`:** `notebooks/03_validacion_ingesta_spec001.ipynb` verificado sobre `data/raw/btcusdt_1h.parquet`.
  - **Bloque 2 `[x]`:** `config/config.yaml` + `DataConfig` (`limite_por_request: 1000`, `max_reintentos: 3`, `backoff_base_segundos: 1.0`); `src/mo_trading/data/validation.py` (`382` líneas) + `tests/test_data_validation.py` (`285` líneas).
  - **Bloque 3 `[x]`:** `src/mo_trading/data/ingest.py` (`309` líneas) + `tests/test_data_ingest.py` (`300` líneas) con resiliencia CCXT `v4.5.91` (`NetworkError` con backoff vs `ExchangeError` sin reintento), cursor `ultimo_ts + 1` y persistencia atómica.
  - **Bloque 4 `[x]`:** `src/mo_trading/cli.py` + `tests/test_cli.py` integrados con resumen observable y códigos `0`/`1`; chequeo en frío sobre `data/raw/btcusdt_1h.parquet` → `aprobado` (`77,587` velas, `27` huecos máx. `34h`, `3` velas `volume == 0`, SHA-256 `3f1fbe87...25c90`).
- **Verificación actual:** `uv run pytest -q` (`66 passed`), `uv run ruff check .` (`All checks passed!`), `uv run ruff format --check .` (`37 files already formatted`).

## Decisiones vigentes
- Activo `BTC/USDT`, `1h`, horizonte `24h`, `binance`; sin nuevas dependencias MVP; `data/raw/` conserva huecos sin imputación.
- Próximas specs Fase 1: **Spec 002** (desacoplar `features/volatility.py` de `labeling/` + manejo matemático de los `27` huecos/`122h` faltantes) y **Spec 003** (`gap_holdout=24` en `training/splits.py` + reentrenamiento limpio).

## Archivos activos (rutas exactas)
- `specs/001-ingesta-validacion-datos/spec.md` (`aprobada`) y `plan.md` (`4/4 [x]`).
- `src/mo_trading/data/validation.py`, `src/mo_trading/data/ingest.py`, `src/mo_trading/cli.py`, `src/mo_trading/config.py`, `config/config.yaml`.
- `tests/test_data_validation.py`, `tests/test_data_ingest.py`, `tests/test_cli.py`, `tests/test_config.py`.

## Próximo paso exacto
Ejecutar `/sdd validate 001-ingesta-validacion-datos` para emitir veredicto final y cerrar Spec 001 como `implementada`.
