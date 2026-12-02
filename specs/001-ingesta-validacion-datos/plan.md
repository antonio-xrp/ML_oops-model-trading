# Plan Técnico 001 — Ingesta Incremental y Validación de Calidad de Datos OHLCV

- **Especificación origen:** [spec.md](spec.md) (`Aprobada — revisión QA completada`)
- **Constitución aplicable:** [docs/constitucion.md](../../docs/constitucion.md) (`v2.0`)
- **Estado del plan:** Borrador (pendiente de aprobación antes de implementar)

---

## 1. Principio de diseño: núcleo puro + borde delgado de E/S

Para cumplir estrictamente el **Principio 6** (separación de responsabilidades), el **Principio 3** (determinismo y reproducibilidad) y el **Principio 7** (pruebas automatizadas reproducibles sin red), el diseño divide la funcionalidad en dos capas claras:

1. **Núcleo de lógica pura (`src/mo_trading/data/validation.py`):** funciones determinísticas, sin red, sin acceso a disco y con instante de referencia `referencia_utc` inyectable. Toda regla de negocio de `RF-1` a `RF-6` vive aquí.
2. **Borde de E/S y orquestación (`src/mo_trading/data/ingest.py` y `src/mo_trading/cli.py`):** lectura/escritura atómica del histórico local, paginación hacia el exchange (`ccxt`) y salida por consola con códigos de retorno.

No se añaden nuevas dependencias a `pyproject.toml` (**Principio 9: simplicidad proporcional**) ni se requieren cambios estructurales en `config/config.yaml` (que ya externaliza `exchange_id`, `symbol`, `timeframe`, `desde`, `raw_path` y `max_gap_horas`, cumpliendo el **Principio 8**).

---

## 2. Archivos a crear o modificar y sus responsabilidades

| Acción | Archivo | Responsabilidad | RF y criterios cubiertos |
| :--- | :--- | :--- | :--- |
| `[NEW]` | `notebooks/03_validacion_ingesta_spec001.ipynb` | Exploración previa controlada sobre el histórico real (`data/raw/btcusdt_1h.parquet`) para constatar las reglas de validación, confirmar `0` errores bloqueantes y verificar detección real de huecos y velas con `volume == 0` antes de promover la lógica. Registro histórico de solo lectura tras la promoción. | **Criterio de finalización 1** (Sección 7), verificación empírica de **RF-2, RF-3, RF-4, RF-6**. |
| `[NEW]` | `src/mo_trading/data/validation.py` | Módulo puro de validación de calidad OHLCV y utilidades determinísticas: modelos tipados de resultado (`HuecoTemporal`, `ResumenAdvertencias`, `ResultadoValidacion`), validación temprana de `desde`, evaluación acumulada de errores bloqueantes (estructura, dominio y temporal), detección de advertencias no bloqueantes (huecos, volumen `0`, tramo incremental, discrepancia de `desde`), cálculo de huella determinística (hash) y formateo del resumen observable. | **RF-1** (validación de `desde`, filtro de velas cerradas, combinación incremental pura), **RF-2**, **RF-3**, **RF-4**, **RF-6**. |
| `[MODIFY]` | `src/mo_trading/data/ingest.py` | Orquestación de ingesta inicial e incremental con compuerta de validación: carga y validación previa del histórico local existente, descarga paginada desde `ccxt` con manejo todo-o-nada ante cortes de red, descarte de velas abiertas en ingesta, combinación incremental, validación del histórico combinado, creación automática del directorio destino, persistencia atómica (escritura en archivo temporal en el mismo directorio + reemplazo atómico) y devolución de `ResultadoIngesta` tipado (`aprobado`, `sin_cambios` o `rechazado`). Limpieza del bloque `__main__` obsoleto que escribía fuera de `data/raw/`. | **RF-1**, **RF-4** (advertencias del tramo incremental), **RF-5**, **RF-6**. |
| `[MODIFY]` | `src/mo_trading/cli.py` | Integrar `ejecutar_ingest` (y el paso 1 de `ejecutar_train`) con `ejecutar_ingesta_validada`, imprimir el resumen observable generado por `formatear_resumen_ingesta` y devolver código de salida `0` ante `aprobado`/`sin_cambios` o distinto de `0` ante `rechazado` (deteniendo `train` si la ingesta es rechazada). | **RF-1**, **RF-5**, **RF-6**. |
| `[NEW]` | `tests/test_data_validation.py` | Suite unitaria pura (sin red ni disco) que verifica cada regla de validación, cada error bloqueante y advertencia, acumulación múltiple de errores, borde exacto de vela cerrada, alineación horaria, caso de `1` vela, rango nulo, determinismo del hash y formateo del resumen. | **RF-1**, **RF-2**, **RF-3**, **RF-4**, **RF-6** (Principio 7). |
| `[NEW]` | `tests/test_data_ingest.py` | Suite de integración local (sin red, usando `tmp_path` y cliente de exchange simulado) que verifica descarga inicial, actualización incremental, idempotencia (`sin_cambios`), histórico local corrupto, duplicados dentro del lote nuevo, discrepancia de `desde`, interrupción parcial de paginación, persistencia atómica ante fallo de escritura y errores de E/S. | **RF-1**, **RF-4**, **RF-5**, **RF-6** (Principio 7). |
| `[MODIFY]` | `tests/test_cli.py` | Ampliar pruebas del CLI para verificar códigos de salida (`0` en `aprobado`/`sin_cambios`, `!= 0` en `rechazado`), impresión del resumen observable y bloqueo de `train` cuando falla la ingesta. | **RF-5**, **RF-6** (Principio 7). |
| `[MODIFY]` | `MEMORY.md` | *(Al cierre de la implementación)* Registrar cierre de `spec 001`, métricas verificadas del histórico real y actualización de deuda resuelta. | Gobernanza (Principio 3). |

---

## 3. Funciones puras de lógica necesarias

Todas las funciones siguientes viven en `src/mo_trading/data/validation.py` (salvo los adaptadores de E/S listados en la Sección 4), no realizan E/S ni acceden al reloj global directamente (reciben `referencia_utc` explícitamente para garantizar determinismo) y utilizan tipos concretos sin `Any`.

| Función pura | Entradas / Salida (conceptual) | Responsabilidad exacta | RF cubiertos |
| :--- | :--- | :--- | :--- |
| `parsear_intervalo(timeframe)` | `str` → `Timedelta` | Convierte el intervalo configurado (p. ej. `"1h"`) en una duración exacta válida, rechazando formatos no soportados. Evita literales fijos de duración. | **RF-1, RF-3, RF-4** (Principio 8) |
| `parsear_y_validar_desde(desde, intervalo, referencia_utc)` | `(str, Timedelta, Timestamp)` → `Timestamp` o error | Valida que `desde` sea una fecha ISO 8601 UTC válida y que cumpla `desde + intervalo <= referencia_utc`. | **RF-1** (caso límite fecha `desde` inválida o futura) |
| `filtrar_velas_cerradas(df, intervalo, referencia_utc)` | `(DataFrame, Timedelta, Timestamp)` → `DataFrame` | Conserva exclusivamente las velas cuya frontera de cierre cumple `marca_temporal + intervalo <= referencia_utc`. Usada en la etapa de ingesta para descartar rutinariamente la vela en curso. | **RF-1** (separación de responsabilidades con RF-3) |
| `combinar_historico_incremental(historico_local, lote_nuevo)` | `(DataFrame, DataFrame)` → `(DataFrame, int)` | Filtra del `lote_nuevo` únicamente marcas estrictamente posteriores a `historico_local.index.max()` (preservando intacta toda historia previa) y concatena ambos conjuntos **sin deduplicar marcas repetidas internas del `lote_nuevo`**, devolviendo el combinado y el conteo de velas nuevas. | **RF-1, RF-3** (evita ocultar duplicados del origen) |
| `validar_estructura_y_dominio(df)` | `DataFrame` → `list[str]` (errores) | Evalúa **todas** las reglas bloqueantes de estructura y dominio acumulando todos los errores: no vacío (`>= 1` vela), índice temporal explícitamente `tz-aware` en `UTC`, conjunto exacto de columnas `{"open", "high", "low", "close", "volume"}` (ni faltantes ni extra), tipos numéricos válidos, ausencia de `NaN`/`inf`, precios `> 0`, consistencia OHLC (`high >= max(open, close, low)` y `low <= min(open, close, high)`), volumen `>= 0`. Acepta velas con `O == H == L == C` y `volume > 0` sin error ni advertencia. | **RF-2** |
| `validar_integridad_temporal(df, intervalo, referencia_utc)` | `(DataFrame, Timedelta, Timestamp)` → `list[str]` (errores) | Evalúa **todas** las reglas bloqueantes temporales (defensa en profundidad independiente): ausencia de timestamps duplicados, orden estrictamente creciente, alineación exacta a la malla del intervalo (para `1h`: minutos, segundos y microsegundos en `0`, rechazando así cualquier salto `< 1h`), y ausencia de velas abiertas o futuras (`marca_temporal + intervalo > referencia_utc`). | **RF-3** (Principio 1) |
| `detectar_anomalias_mercado(df, max_gap_horas, marca_corte_incremental=None)` | `(DataFrame, int, Timestamp \| None)` → `ResumenAdvertencias` | Si `len(df) == 1`, reporta `0` huecos sin fallar. Si `len(df) >= 2`, identifica cada salto consecutivo estrictamente mayor a `max_gap_horas` como `HuecoTemporal(marca_anterior, marca_posterior, duracion_horas)`, calcula total y duración máxima, cuenta velas con `volume == 0`, y cuando existe `marca_corte_incremental`, distingue además cuántos huecos y velas con volumen `0` corresponden al tramo recién incorporado (incluida la unión). Nunca modifica ni imputa datos. | **RF-4** (Principios 1, 3, 8) |
| `verificar_discrepancia_desde(df, desde_utc, intervalo)` | `(DataFrame, Timestamp, Timedelta)` → `str \| None` | Comprueba si la primera marca temporal del histórico difiere de `desde_utc` configurada y genera el mensaje de advertencia informativa sin alterar registros. | **RF-1, RF-6** |
| `validar_ohlcv(df, intervalo, max_gap_horas, referencia_utc, marca_corte_incremental=None, desde_utc=None)` | Parámetros anteriores → `ResultadoValidacion` | Función pura integradora: ejecuta `validar_estructura_y_dominio` y `validar_integridad_temporal` (si hay errores estructurales graves que impidan evaluar reglas dependientes, continúa con todas las evaluables para reportar la lista completa), ejecuta `detectar_anomalias_mercado` y `verificar_discrepancia_desde` si la estructura base lo permite, y retorna `ResultadoValidacion(aprobado, errores, advertencias)`. | **RF-2, RF-3, RF-4, RF-5** |
| `calcular_huella_dataset(df)` | `DataFrame` → `str` (hex SHA-256) | Serializa de forma canónica y determinística los timestamps UTC (en nanosegundos/milisegundos enteros) y los valores `float64` en orden fijo `["open", "high", "low", "close", "volume"]` para emitir una huella SHA-256 idéntica ante los mismos datos, independiente de metadatos de archivo Parquet o sistema operativo. | **RF-6** (Principio 3) |
| `formatear_resumen_ingesta(resultado, max_huecos_mostrados=5)` | `ResultadoIngesta` → `str` | Construye el resumen textual legible para el operador: estado final (`aprobado`/`sin_cambios`/`rechazado`), parámetros efectivos (`fuente`, `activo`, `intervalo`, `desde`), rango temporal, total de velas, velas nuevas, huella determinística (en `aprobado`/`sin_cambios`), lista completa de errores bloqueantes (en `rechazado`), y resumen de advertencias (totales, duración máxima, huecos nuevos o muestra acotada de los más recientes/mayores, conteo de volumen `0`, advertencia de tramo incremental y eventual discrepancia de `desde`). | **RF-6** |

---

## 4. Frontera de E/S y orquestación (`src/mo_trading/data/ingest.py`)

Manteniendo la capa de E/S mínima y testeable mediante inyección de dependencias (sin red en tests):

| Componente de E/S | Responsabilidad | RF cubiertos |
| :--- | :--- | :--- |
| `cargar_historico_local(ruta)` | Lee el archivo Parquet existente si existe; captura archivos corruptos/ilegibles o errores de permisos devolviendo un error explícito tipado sin tocar disco. | **RF-1, RF-5** |
| `descargar_ohlcv(...)` | Pagina solicitudes contra el exchange (`ccxt`, aceptando opcionalmente un cliente inyectado para tests) desde `since` hasta `referencia_utc`. Comportamiento todo-o-nada: si falla cualquier página, propaga error sin devolver datos truncados. **No** elimina duplicados internos del lote recibido (para que RF-3 pueda detectarlos). Aplica `filtrar_velas_cerradas` antes de retornar. | **RF-1, RF-3, RF-5** |
| `guardar_parquet_atomico(df, ruta)` | Crea automáticamente `ruta.parent` si no existe, escribe primero en un archivo temporal en el mismo directorio y realiza reemplazo atómico hacia `ruta` solo tras finalizar la escritura sin errores; ante fallo de E/S elimina el temporal y deja intacto `ruta`. | **RF-5** (casos límite 3.3 y 3.9) |
| `ejecutar_ingesta_validada(cfg, referencia_utc=None, cliente_exchange=None)` | Orquesta el flujo completo: (1) `parsear_intervalo` y `parsear_y_validar_desde`; (2) si existe `raw_path_abs`, carga y valida con `validar_ohlcv` (si falla → `rechazado` sin llamar al exchange); (3) descarga inicial o incremental; (4) en descarga inicial con `0` velas cerradas → `rechazado`; en incremental con `0` velas nuevas sin error → `sin_cambios` (sin reescribir) con huella del histórico válido; (5) combina con `combinar_historico_incremental`, valida el histórico combinado con `validar_ohlcv` (pasando `marca_corte_incremental` y `desde_utc`); (6) si `rechazado` → no sobrescribe; si `aprobado` → `guardar_parquet_atomico`, calcula huella con `calcular_huella_dataset` y devuelve `ResultadoIngesta`. | **RF-1, RF-2, RF-3, RF-4, RF-5, RF-6** |

---

## 5. Estrategia de tests (100% sin red, determinísticos y por capas)

Todas las pruebas fijan un `referencia_utc` constante (p. ej. `2026-01-10T15:30:00Z`), usan generadores sintéticos de DataFrames OHLCV limpios con mutaciones controladas, `tmp_path` para sistema de archivos y un doble de prueba (`FakeExchange`) para simular respuestas paginadas o errores del exchange.

### A. Pruebas unitarias puras — `tests/test_data_validation.py`
1. **Validación de `desde` (`RF-1`):** formato ISO 8601 válido; formato inválido rechazado; `desde` futura (`desde + 1h > referencia_utc`) rechazada; frontera exacta `desde + 1h == referencia_utc` aceptada.
2. **Estructura y dominio (`RF-2`):**
   - Dataset válido base pasa con `0` errores y `0` advertencias.
   - Dataset vacío (`0` filas) → rechazado.
   - Columna faltante y columna extra inesperada → rechazado.
   - Índice `tz-naive` e índice en zona distinta de UTC (ej. `America/New_York`) → rechazado.
   - Valores `NaN`, `+inf`, `-inf` en cualquier columna → rechazado.
   - Precios `== 0` y `< 0` en `open`, `high`, `low`, `close` → rechazado.
   - Inconsistencias OHLC (`high < close`, `high < open`, `low > open`, `low > close`, `high < low`) → rechazado.
   - `volume < 0` → rechazado.
   - Vela con rango nulo (`O == H == L == C`) y `volume > 0` → aprobada sin advertencias.
   - Múltiples errores simultáneos (p. ej. precio negativo + `NaN` + `volume < 0` + duplicado) → todos presentes en `resultado.errores`.
3. **Integridad temporal y defensa en profundidad (`RF-3`):**
   - Timestamps duplicados → rechazado.
   - Timestamps desordenados (no estrictamente crecientes) → rechazado.
   - Timestamps desalineados (ej. `14:30:00Z` o intervalo `< 1h`) → rechazado.
   - Frontera de cierre exacta: vela con `marca + 1h == referencia_utc` → aprobada; vela con `marca + 1h > referencia_utc` (abierta o futura) → rechazada.
   - `filtrar_velas_cerradas` descarta la vela abierta y conserva exactamente hasta `marca + 1h <= referencia_utc`.
4. **Anomalías no bloqueantes (`RF-4`):**
   - Exactamente `1` vela válida → aprobada con `0` huecos.
   - Huecos `> max_gap_horas` (p. ej. 3h y 34h) → aprobada, sin modificar precios, reporta cantidad, duración máxima y pares `(marca_anterior, marca_posterior, duracion)`.
   - Respeto al parámetro externalizado `max_gap_horas` (cambiar umbral cambia detección sin tocar código).
   - Velas con `volume == 0` (con y sin cambio de precio) → aprobada con advertencia y conteo exacto.
   - Detección diferenciada del tramo incremental (`marca_corte_incremental`): distingue advertencias históricas antiguas frente a nuevas advertencias en el tramo recién añadido (incluido un hueco justo en la unión).
   - Discrepancia de `desde` → advertencia informativa sin alterar datos.
5. **Reproducibilidad y resumen (`RF-6`):**
   - `calcular_huella_dataset` es determinística (mismos datos → mismo hash; orden de columnas reordenado canónicamente si aplica; cambio de `0.01` en un precio o adición de 1 vela → hash distinto).
   - `formatear_resumen_ingesta` incluye estado, parámetros efectivos, rango, conteos, hash (en `aprobado`/`sin_cambios`), lista completa de errores (en `rechazado`) y resumen acotado de advertencias.

### B. Pruebas de integración local — `tests/test_data_ingest.py`
1. **Descarga inicial exitosa (`RF-1, RF-5, RF-6`):** directorio inexistente creado automáticamente, descarga paginada en múltiples lotes, descarte de vela abierta, archivo persistido válido, estado `aprobado` y huella válida.
2. **Descarga inicial con `0` velas cerradas (`RF-1, RF-5`):** estado `rechazado`, no crea archivo vacío.
3. **Actualización incremental exitosa (`RF-1, RF-4, RF-5, RF-6`):** parte de un Parquet válido en `tmp_path`, solicita desde `última_marca + 1h`, ignora borde `<= última_marca` sin sobrescribir historia previa, valida histórico combinado, persiste atómicamente y reporta velas nuevas y advertencias del tramo incremental.
4. **Idempotencia (`sin_cambios`) (`RF-1, RF-6`):** segunda ejecución sin nuevas velas cerradas (respuesta vacía o solo vela abierta) devuelve `sin_cambios`, `0` velas nuevas, misma huella y el archivo en disco no se reescribe (verificable por `mtime`/contenido).
5. **Histórico local corrupto (`RF-1, RF-5`):** tanto archivo Parquet ilegible (bytes corruptos) como archivo legible que falla RF-2/RF-3 detienen la ejecución en `rechazado` **sin invocar al exchange** (`llamadas == 0`) y sin modificar el archivo.
6. **Duplicados dentro del lote nuevo (`RF-1, RF-3, RF-5`):** el exchange simulado devuelve dos veces el mismo timestamp nuevo → no se deduplica silenciosamente → validación rechaza → histórico previo intacto.
7. **Interrupción parcial durante descarga paginada (`RF-5`):** falla en la página 2 de 3 → descarta lote 1 → `rechazado` → histórico previo intacto.
8. **Persistencia atómica ante fallo de escritura (`RF-5`):** se simula error de E/S durante escritura del temporal o reemplazo → el archivo previo válido conserva exactamente su contenido y huella originales, y el estado final es `rechazado`.
9. **Discrepancia de `desde` con histórico previo (`RF-1, RF-6`):** actualiza hacia adelante, preserva historia existente y emite advertencia de discrepancia.
10. **Fecha `desde` inválida o futura (`RF-1, RF-5`):** falla antes de llamar al exchange (`llamadas == 0`) y preserva histórico previo.

### C. Pruebas de CLI — `tests/test_cli.py`
1. `mo-trading ingest` retorna código `0` cuando el resultado es `aprobado` o `sin_cambios` e imprime el resumen observable (`RF-5, RF-6`).
2. `mo-trading ingest` retorna código distinto de `0` cuando el resultado es `rechazado` e imprime los errores (`RF-5, RF-6`).
3. `mo-trading train` detiene el pipeline con código distinto de `0` si la etapa de ingesta validada es rechazada (`RF-5`).

---

## 6. Matriz de trazabilidad (RF y Constitución)

| Requisito / Principio | Archivos | Funciones / Componentes | Pruebas que lo verifican |
| :--- | :--- | :--- | :--- |
| **RF-1** (Config `desde`, inicial/incremental, velas abiertas, `sin_cambios`, discrepancia `desde`) | `validation.py`, `ingest.py`, `cli.py` | `parsear_y_validar_desde`, `filtrar_velas_cerradas`, `combinar_historico_incremental`, `verificar_discrepancia_desde`, `ejecutar_ingesta_validada` | `test_data_validation.py`, `test_data_ingest.py` |
| **RF-2** (Estructura y dominio OHLCV) | `validation.py` | `validar_estructura_y_dominio`, `validar_ohlcv` | `test_data_validation.py` |
| **RF-3** (Integridad temporal y defensa en profundidad) | `validation.py` | `validar_integridad_temporal`, `validar_ohlcv` | `test_data_validation.py`, `test_data_ingest.py` (duplicados en lote) |
| **RF-4** (Huecos y `volume == 0` no bloqueantes + tramo incremental) | `validation.py`, `ingest.py` | `detectar_anomalias_mercado`, `validar_ohlcv` | `test_data_validation.py`, `test_data_ingest.py` |
| **RF-5** (Protección histórico previo, persistencia atómica, códigos de salida) | `ingest.py`, `cli.py` | `guardar_parquet_atomico`, `cargar_historico_local`, `ejecutar_ingesta_validada`, `ejecutar_ingest` | `test_data_ingest.py`, `test_cli.py` |
| **RF-6** (Resumen observable, parámetros efectivos y hash determinístico) | `validation.py`, `ingest.py`, `cli.py` | `calcular_huella_dataset`, `formatear_resumen_ingesta` | `test_data_validation.py`, `test_data_ingest.py`, `test_cli.py` |
| **Principio 1** (Integridad temporal) | `validation.py`, `ingest.py` | Alineación `1h` UTC, frontera `<= referencia_utc`, sin datos sintéticos | `test_data_validation.py` |
| **Principio 3** (Reproducibilidad) | `validation.py`, `ingest.py` | `calcular_huella_dataset`, parámetros efectivos en `ResultadoIngesta`, `referencia_utc` inyectable | `test_data_validation.py`, `test_data_ingest.py` |
| **Principio 6** (Separación de responsabilidades) | `validation.py`, `ingest.py`, `cli.py` | Núcleo puro en `validation.py` sin E/S separado de `ingest.py` y `cli.py` | Separación de `test_data_validation.py` vs `test_data_ingest.py` |
| **Principio 7** (Calidad verificable e incremental) | `tests/*`, `notebooks/03_*` | Compuerta `pytest` + `ruff` tras cada paso implementado | Todos los tests + verificación paso a paso |
| **Principio 8** (Configuración externalizada) | `config.py`, `validation.py`, `ingest.py` | Uso exclusivo de `CONFIG.data.*` (`exchange_id`, `symbol`, `timeframe`, `desde`, `raw_path`, `max_gap_horas`) | `test_config.py`, `test_data_validation.py` |
| **Principio 9** (Simplicidad proporcional) | `pyproject.toml`, `ingest.py` | Cero dependencias nuevas, sin archivos de reporte extra, sin sobre-ingeniería | Revisión de `pyproject.toml` y alcance |

---

## 7. Secuencia incremental de implementación (pendiente de aprobación)

Siguiendo el **Principio 7** (validación obligatoria tras cada paso) y tu flujo SDD:

1. **Paso 1 — Exploración en notebook:** crear `notebooks/03_validacion_ingesta_spec001.ipynb` y comprobar sobre el histórico real `data/raw/btcusdt_1h.parquet` que cumple el Criterio 1 de la Sección 7 (`0` errores bloqueantes; detección explícita de huecos reales, duración máxima y velas con `volume == 0`).
2. **Paso 2 — Núcleo puro de validación:** implementar `src/mo_trading/data/validation.py` + `tests/test_data_validation.py` → validar con `uv run pytest tests/test_data_validation.py -v` y `uv run ruff check`.
3. **Paso 3 — Ingesta incremental y persistencia atómica:** actualizar `src/mo_trading/data/ingest.py` + crear `tests/test_data_ingest.py` → validar con `uv run pytest tests/test_data_ingest.py -v` y `uv run ruff check`.
4. **Paso 4 — Integración CLI y cierre:** actualizar `src/mo_trading/cli.py` + `tests/test_cli.py`, ejecutar suite completa (`uv run pytest -v`, `uv run ruff check .`, `uv run ruff format --check .`) y actualizar `MEMORY.md`.
