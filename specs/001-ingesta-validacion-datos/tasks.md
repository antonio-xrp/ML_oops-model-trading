# Tareas 001 — Ingesta Incremental y Validación de Calidad de Datos OHLCV

- **Especificación:** [spec.md](spec.md)
- **Plan técnico:** [plan.md](plan.md)
- **Constitución:** [docs/constitucion.md](../../docs/constitucion.md) (`v2.0`)
- **Regla transversal (Principio 7):** ninguna tarea se marca completada sin ejecutar y pasar su validación automatizada (`pytest` + `ruff`).

---

## Bloque 1 — Exploración previa sobre el histórico real

- [x] **T1 — Exploración de reglas sobre el histórico real en notebook** *(~20 min)*
  - **Archivos:** `notebooks/03_validacion_ingesta_spec001.ipynb`
  - **RF / Criterios que cubre:** Criterio de finalización 1 (Sección 7), verificación empírica de `RF-2`, `RF-3`, `RF-4`, `RF-6`.
  - **Hecho cuando:** el notebook se ejecuta de principio a fin sobre `data/raw/btcusdt_1h.parquet`, confirma `0` errores bloqueantes según `RF-2` y `RF-3`, y muestra explícitamente el conteo de huecos reales (`> 1h`), su duración máxima con pares `(marca_anterior, marca_posterior)` y el conteo de velas con `volume == 0`.

---

## Bloque 2 — Núcleo puro de validación (`src/mo_trading/data/validation.py`)

- [x] **T2 — Modelos tipados y funciones puras de tiempo y combinación incremental** *(~25 min)*
  - **Archivos:** `src/mo_trading/data/validation.py`, `tests/test_data_validation.py`
  - **Alcance:** definir `HuecoTemporal`, `ResumenAdvertencias`, `ResultadoValidacion`, `parsear_intervalo`, `parsear_y_validar_desde`, `filtrar_velas_cerradas`, `combinar_historico_incremental` y `verificar_discrepancia_desde` (sin `Any` ni E/S).
  - **RF que cubre:** `RF-1`, `RF-3`, `RF-6` (Principios 1, 6, 8).
  - **Hecho cuando:** `uv run pytest tests/test_data_validation.py -v` pasa cubriendo `desde` válido/inválido/futuro, borde exacto de vela cerrada (`<= referencia_utc`), combinación incremental sin sobrescribir historia ni deduplicar duplicados internos del lote y advertencia de discrepancia de `desde`, y `uv run ruff check src/mo_trading/data/validation.py tests/test_data_validation.py` pasa sin errores.

- [x] **T3 — Validaciones bloqueantes acumuladas de estructura, dominio e integridad temporal** *(~30 min)*
  - **Archivos:** `src/mo_trading/data/validation.py`, `tests/test_data_validation.py`
  - **Alcance:** implementar `validar_estructura_y_dominio` y `validar_integridad_temporal` acumulando la lista completa de errores sin detenerse en el primero (esquema exacto de 5 columnas OHLCV, UTC explícito, `NaN`/`inf`, precios `<= 0`, consistencia OHLC, `volume < 0`, aceptación de rango nulo con `volume > 0`, duplicados, orden creciente, alineación exacta `1h` y defensa en profundidad contra velas abiertas/futuras).
  - **RF que cubre:** `RF-2`, `RF-3` (Principios 1, 6).
  - **Hecho cuando:** `uv run pytest tests/test_data_validation.py -v` pasa verificando individualmente cada error bloqueante de `RF-2` y `RF-3`, el caso válido de rango nulo con `volume > 0` y un caso con múltiples errores simultáneos reportados en conjunto, y `uv run ruff check` pasa sin errores.

- [ ] **T4 — Detección de anomalías no bloqueantes e integrador `validar_ohlcv`** *(~25 min)*
  - **Archivos:** `src/mo_trading/data/validation.py`, `tests/test_data_validation.py`
  - **Alcance:** implementar `detectar_anomalias_mercado` (caso de `1` vela → `0` huecos; saltos `> max_gap_horas` como pares `(marca_anterior, marca_posterior, duracion)`; conteo de `volume == 0`; diferenciación de nuevas advertencias en `marca_corte_incremental`) y `validar_ohlcv` sin mutar el DataFrame de entrada.
  - **RF que cubre:** `RF-2`, `RF-3`, `RF-4`, `RF-5` (Principios 1, 3, 8).
  - **Hecho cuando:** `uv run pytest tests/test_data_validation.py -v` pasa verificando dataset de `1` vela, huecos configurables por `max_gap_horas`, `volume == 0` con y sin cambio de precio, detección de advertencias nuevas en tramo incremental e inmutabilidad del DataFrame original, y `uv run ruff check` pasa sin errores.

- [ ] **T5 — Huella determinística (SHA-256) y formateo del resumen observable** *(~20 min)*
  - **Archivos:** `src/mo_trading/data/validation.py`, `tests/test_data_validation.py`
  - **Alcance:** implementar `calcular_huella_dataset` (hash SHA-256 canónico independiente de metadatos de archivo) y `formatear_resumen_ingesta` (salida legible para `aprobado`, `sin_cambios` y `rechazado` con parámetros efectivos, rango, conteos, huella, errores y muestra acotada de advertencias).
  - **RF que cubre:** `RF-6` (Principio 3).
  - **Hecho cuando:** `uv run pytest tests/test_data_validation.py -v` confirma determinismo y sensibilidad de la huella ante un cambio de `0.01` o 1 vela adicional, y verifica todos los campos exigidos por `RF-6` en los tres estados finales, con `uv run ruff check` limpio.

---

## Bloque 3 — Borde de E/S e ingesta incremental (`src/mo_trading/data/ingest.py`)

- [ ] **T6 — Carga controlada del histórico local y persistencia atómica de Parquet** *(~20 min)*
  - **Archivos:** `src/mo_trading/data/ingest.py`, `tests/test_data_ingest.py`
  - **Alcance:** implementar `cargar_historico_local` (manejo de inexistencia, archivo ilegible o error de lectura) y `guardar_parquet_atomico` (creación automática de directorios padre, escritura temporal en mismo directorio y reemplazo atómico sin corromper el archivo previo ante fallos).
  - **RF que cubre:** `RF-1`, `RF-5` (casos límite 3.3 y 3.9).
  - **Hecho cuando:** `uv run pytest tests/test_data_ingest.py -v` verifica creación automática de directorio, detección de archivo corrupto/ilegible y preservación exacta del archivo previo ante fallo simulado de escritura (sin dejar temporales huérfanos), y `uv run ruff check` pasa sin errores.

- [ ] **T7 — Refactor de `descargar_ohlcv` con cliente inyectable, todo-o-nada y sin deduplicación interna** *(~25 min)*
  - **Archivos:** `src/mo_trading/data/ingest.py`, `tests/test_data_ingest.py`
  - **Alcance:** aceptar `referencia_utc` y cliente de exchange opcional para pruebas sin red, aplicar `filtrar_velas_cerradas`, propagar errores de paginación parcial sin retornar datos truncados, **no** deduplicar marcas repetidas dentro del lote descargado (para que `RF-3` las bloquee) y eliminar el bloque `__main__` obsoleto.
  - **RF que cubre:** `RF-1`, `RF-3`, `RF-5` (casos límite 1.6/2.3 y 3.2).
  - **Hecho cuando:** `uv run pytest tests/test_data_ingest.py -v` pasa usando un `FakeExchange` (sin red) validando descarga multipágina, descarte de vela abierta, propagación de error ante corte en página intermedia y preservación de duplicados internos para validación, con `uv run ruff check` limpio.

- [ ] **T8 — Orquestación completa `ejecutar_ingesta_validada` y `ResultadoIngesta`** *(~30 min)*
  - **Archivos:** `src/mo_trading/data/ingest.py`, `tests/test_data_ingest.py`
  - **Alcance:** implementar `ResultadoIngesta` y `ejecutar_ingesta_validada` conectando validación previa de `desde`, validación previa del histórico local (sin llamar al exchange si está corrupto), descarga inicial/incremental, estado idempotente `sin_cambios` sin reescribir disco, validación del histórico combinado con advertencias del tramo incremental, persistencia atómica al aprobar y protección total ante rechazo.
  - **RF que cubre:** `RF-1`, `RF-2`, `RF-3`, `RF-4`, `RF-5`, `RF-6`.
  - **Hecho cuando:** `uv run pytest tests/test_data_ingest.py -v` pasa cubriendo todos los escenarios de la Sección 5 de `spec.md` (inicial exitosa, inicial con 0 velas, incremental exitosa, idempotencia `sin_cambios` verificando `mtime`/huella, histórico corrupto con `0` llamadas al exchange, duplicados en lote nuevo, discrepancia de `desde`, `desde` futura/inválida, corte parcial de red y fallo de escritura), y `uv run ruff check` pasa sin errores.

---

## Bloque 4 — Integración CLI y cierre verificable

- [ ] **T9 — Integrar ingesta validada y códigos de salida en el CLI (`mo-trading`)** *(~20 min)*
  - **Archivos:** `src/mo_trading/cli.py`, `tests/test_cli.py`
  - **Alcance:** conectar `ejecutar_ingest` y el paso 1 de `ejecutar_train` con `ejecutar_ingesta_validada`, imprimir `formatear_resumen_ingesta(resultado)`, devolver código `0` para `aprobado`/`sin_cambios` y `1` para `rechazado`, e impedir que `train` continúe si la ingesta falla.
  - **RF que cubre:** `RF-1`, `RF-5`, `RF-6`.
  - **Hecho cuando:** `uv run pytest tests/test_cli.py -v` verifica códigos de salida `0` (`aprobado`, `sin_cambios`) y `1` (`rechazado`), presencia del resumen en salida estándar y aborto de `train` ante ingesta rechazada, y `uv run ruff check` pasa sin errores.

- [ ] **T10 — Validación final completa sobre el repositorio, histórico real y actualización de `HANDOFF.md`** *(~15 min)*
  - **Archivos:** `HANDOFF.md`
  - **RF / Criterios que cubre:** Criterios de finalización 1–4 de `spec.md`, Principios 3 y 7 de `docs/constitucion.md`.
  - **Hecho cuando:** `uv run pytest -q`, `uv run ruff check .` y `uv run ruff format --check .` pasan al 100%, una verificación en frío (sin red) con `validar_ohlcv` sobre `data/raw/btcusdt_1h.parquet` emite `aprobado` (`0` errores bloqueantes y advertencias esperadas de huecos/volumen `0`), `HANDOFF.md` queda actualizado (~45 líneas máx.) registrando el cierre de `spec 001` y `git status --short` solo muestra los archivos contemplados en `plan.md`.
