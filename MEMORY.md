# MEMORY.md — mo_trading

## Estado Actual
- **Fase 0 completada (2026-12-01):** estructura base, dependencias mínimas MVP, configuración portable, CLI `mo-trading`, tests base (18/18 verdes) y gobernanza reconstruida desde cero.
- **Siguiente paso:** planificar y ejecutar **Fase 1** (consolidación del MVP ML: ingesta incremental + validación de gaps 1h, desacoplar `features/` de `labeling/`, gap de 24h en `hold_out_split`, evaluación con MAE/RMSE/QLIKE/R² y regeneración limpia de dataset/modelo).

## Decisiones Arquitectónicas Cerradas
- **Activo y fuente:** `BTC/USDT`, velas `1h`, horizonte `24h`, exchange `binance`.
- **Enfoque MVP:** minimalista (solo dependencias usadas; se retiraron `arch`, `lightgbm`, `ta-lib`, `httpx`). FastAPI/Uvicorn entran en Fase 3.
- **Contrato API (`GET /predict/latest` y `POST /predict`):** devuelve `vol_1h`, `vol_24h`, `vol_anualizada`, `regimen` (`baja|media|alta`), `percentil_regimen` (ventana reciente 365d), `precio_referencia`, `movimiento_1sigma_usdt` y bloque `modelo`. Documentado en `docs/api_contract.md`.
- **Despliegue:** local primero (Docker en Fase 3), portable a VPS mediante `MO_TRADING_CONFIG` y volúmenes.
- **Gobernanza:** `docs/constitucion.md` evolucionada a `v2.0`; regla obligatoria de validar con tests tras cada paso/proceso.

## Deuda Conocida a Resolver en Fase 1
- `data/raw/btcusdt_1h.parquet` actual tiene 27 gaps no-1h (hasta 34h) y 3 velas con volumen 0.
- `features/volatility.py` aún depende de `retorno_log` creado en `labeling/` (bloqueante para API).
- `training/splits.py:hold_out_split` aún no aplica `gap_holdout=24` y resetea el índice temporal.
- `models/` conserva los 5 modelos heredados hasta regenerar dataset y entrenar el primer modelo limpio en Fase 1.
