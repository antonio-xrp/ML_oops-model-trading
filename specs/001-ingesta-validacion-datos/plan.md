# Plan 001 — Ingesta Incremental, Resiliencia CCXT y Validación OHLCV

- **Spec:** [spec.md](spec.md) (`aprobada`) · **Constitución:** [docs/constitucion.md](../../docs/constitucion.md)

## Archivos y separación lógica pura vs E/S
Sin nuevas dependencias en `pyproject.toml`. Requiere confirmar 3 campos nuevos en `config/config.yaml` (`data.limite_por_request: 1000`, `data.max_reintentos: 3`, `data.backoff_base_segundos: 1.0`) para evitar literales en `src/`.

- **`notebooks/03_validacion_ingesta_spec001.ipynb` *(nuevo)*:** validación empírica previa de `RF-4..RF-6` sobre `data/raw/btcusdt_1h.parquet` (confirmando `0` errores bloqueantes, huecos reales y `volume == 0`).
- **`config/config.yaml` y `src/mo_trading/config.py` *(modificar)*:** externalizar y validar con Pydantic `limite_por_request` (`1..1000`), `max_reintentos` (`>= 0`) y `backoff_base_segundos` (`>= 0.0`) en `DataConfig`.
- **`src/mo_trading/data/validation.py` *(nuevo — núcleo puro)*:** sin red ni disco, con `referencia_utc` inyectable y diseño conciso (~180–220 líneas). Contiene dataclasses (`HuecoTemporal`, `ResumenAdvertencias`, `ResultadoValidacion`), `parsear_intervalo`, `parsear_y_validar_desde`, `filtrar_velas_cerradas`, `combinar_historico_incremental`, `validar_ohlcv` (acumulando `RF-4` + `RF-5` y reportando `RF-6` + discrepancia de `desde` sin mutar el DataFrame), `calcular_huella_dataset` (SHA-256 normalizando índice con `.as_unit("ns")` por `pandas 3.1`) y `formatear_resumen_ingesta` (`RF-7`).
- **`src/mo_trading/data/ingest.py` *(modificar — borde de E/S)*:** `cargar_historico_local`, `guardar_parquet_atomico` (archivo temporal en el mismo directorio + `os.replace`, borrando el temporal si falla), `descargar_ohlcv` (con `cliente_exchange` y `sleep_fn` inyectables; elimina `__main__` obsoleto y hardcodes) y `ejecutar_ingesta_validada` retornando `ResultadoIngesta`.
- **`src/mo_trading/cli.py` *(modificar — interfaz externa)*:** `ejecutar_ingest` y `ejecutar_train` imprimen `formatear_resumen_ingesta(resultado)` y retornan `int` (`0` en `aprobado`/`sin_cambios`, `1` en `rechazado`); `train` aborta con código `1` si la ingesta falla.

## Decisiones clave (trade-offs reales)
- **Paginación explícita en vez de `params={"paginate": True}` de `ccxt 4.5.91`:** el paginador automático de CCXT fija `paginationCalls=10` por defecto (insuficiente para 8 años ≈ 78 lotes) y oculta el control de reintentos y avance estricto.
- **Contrato real `ccxt 4.5.91` (`binance.fetch_ohlcv`):** retorna `list[list]` `[open_time_ms, O, H, L, C, V]` (`maxLimit=1000` en spot) incluyendo la vela abierta. Se valida `exchange_id` y `has["fetchOHLCV"]`, se valida `parse8601` no nulo, se avanza el cursor con `ultimo_ts + 1` exigiendo `nuevo_since > since`, se reintenta con backoff exponencial (`backoff_base * 2**intento`) **solo** ante `ccxt.NetworkError`, y se falla rápido sin reintento ante `ccxt.ExchangeError`. No se deduplican marcas repetidas internas del lote para que `RF-5` las bloquee.
- **Única `referencia_utc` y `sleep_fn` inyectable:** elimina el doble reloj del `ingest.py` actual y permite tests instantáneos de reintentos/backoff y fronteras de vela cerrada sin red.
- **Persistencia atómica (`tmp` + `os.replace`) en vez de `to_parquet` directo:** garantiza histórico previo intacto ante fallos de E/S o interrupción.

## Bloques de ejecución

- [x] **Bloque 1 — Exploración previa sobre el histórico real**
  - **Archivos:** `notebooks/03_validacion_ingesta_spec001.ipynb` · **RF:** Criterio 1, verificación empírica `RF-4..RF-6`.
  - **Hecho cuando:** el notebook se ejecuta sobre `data/raw/btcusdt_1h.parquet`, confirma `0` errores bloqueantes y muestra el conteo real de huecos `> 1h` (duración máxima y pares) y velas con `volume == 0`.

- [ ] **Bloque 2 — Configuración externalizada y núcleo puro de validación**
  - **Archivos:** `config/config.yaml`, `src/mo_trading/config.py`, `tests/test_config.py`, `src/mo_trading/data/validation.py`, `tests/test_data_validation.py` · **RF:** `RF-1, RF-2, RF-4, RF-5, RF-6, RF-7`.
  - **Hecho cuando:** `DataConfig` valida los 3 parámetros nuevos y `validation.py` + tests concisos parametrizados cubren `desde` válido/inválido/futuro, velas cerradas, combinación incremental, cada regla bloqueante de `RF-4`/`RF-5` (incluyendo acumulación múltiple y rango nulo con `volume > 0`), anomalías de `RF-6` (`1` vela, huecos, `volume == 0`, tramo incremental), SHA-256 determinístico en `us`/`ms`/`ns` y los 3 estados del resumen; `uv run pytest -q`, `uv run ruff check .` y `uv run ruff format --check .` pasan en verde.

- [ ] **Bloque 3 — Borde de E/S, resiliencia CCXT e ingesta incremental**
  - **Archivos:** `src/mo_trading/data/ingest.py`, `tests/test_data_ingest.py` · **RF:** `RF-1, RF-2, RF-3, RF-5, RF-6, RF-7`.
  - **Hecho cuando:** `cargar_historico_local`, `guardar_parquet_atomico`, `descargar_ohlcv` y `ejecutar_ingesta_validada` están cubiertos en `tests/test_data_ingest.py` (con `tmp_path`, `FakeExchange` y `sleep_fn` sin red) para: inicial exitosa, inicial vacía, incremental, `sin_cambios` sin reescribir disco, histórico corrupto (`0` llamadas), `exchange` sin `fetchOHLCV`, reintento exitoso en `ccxt.NetworkError`, agotamiento de reintentos todo-o-nada, fallo inmediato sin reintento en `ccxt.ExchangeError`, cursor estancado, duplicados internos en lote nuevo, fallo de escritura atómica y discrepancia/`desde` inválida; `uv run pytest -q` y `uv run ruff` en verde.

- [ ] **Bloque 4 — Integración CLI y verificación en frío**
  - **Archivos:** `src/mo_trading/cli.py`, `tests/test_cli.py` · **RF:** `RF-1, RF-7`, Criterios 1–2.
  - **Hecho cuando:** `mo-trading ingest` y `train` imprimen el resumen y retornan códigos `0`/`1` (verificado en `tests/test_cli.py`, incluyendo aborto de `train` ante rechazo), una ejecución en frío de `validar_ohlcv` sobre `data/raw/btcusdt_1h.parquet` emite `aprobado`, y `uv run pytest -q`, `uv run ruff check .` y `uv run ruff format --check .` pasan al 100%.
