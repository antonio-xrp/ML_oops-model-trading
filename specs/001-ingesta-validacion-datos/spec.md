# Especificación 001 — Ingesta Incremental y Validación de Calidad de Datos OHLCV

- **Estado:** Aprobada (revisión QA completada)
- **Activo e intervalo:** `BTC/USDT`, velas de `1h`
- **Referencia de gobernanza:** [docs/constitucion.md](../../docs/constitucion.md) (v2.0)

---

## 1. Contexto y objetivo

El proyecto predice la volatilidad realizada futura (horizonte de 24 horas) de `BTC/USDT` a partir de series históricas de velas horarias (`1h`). Actualmente, el proceso de obtención de datos descarga nuevamente todo el histórico completo en cada ejecución y carece de controles formales de calidad antes de aceptar y almacenar los datos.

En el histórico real del mercado existen anomalías legítimas del exchange (huecos temporales por mantenimientos y velas puntuales con volumen igual a cero), mientras que una falla de origen, una interrupción de descarga o un error de escritura podría introducir datos corruptos, incompletos o velas aún abiertas sin ser detectados.

**Objetivo:** garantizar que los datos OHLCV obtenidos durante la ingesta de `BTC/USDT (1h)` se actualicen de forma incremental cuando ya exista un histórico local válido y superen una compuerta obligatoria de validación de calidad antes de ser aceptados y persistidos de forma segura, protegiendo el histórico previo frente a datos corruptos y visibilizando de forma reproducible las anomalías reales del mercado.

---

## 2. Alcance y responsabilidades

Esta especificación cubre únicamente el comportamiento de **obtención** y **validación de calidad** de los datos crudos OHLCV de `BTC/USDT (1h)`, con responsabilidades claramente separadas (Principio 6 de la Constitución):

- **Responsabilidad de ingesta:** validar la fecha inicial configurada, comprobar el estado del histórico local previo si existe, descargar las velas cerradas desde la fuente configurada (histórico completo en primera ejecución o únicamente velas estrictamente posteriores a la última marca guardada en modo incremental), descartar rutinariamente la vela en curso devuelta por la fuente y persistir de forma segura el resultado aprobado.
- **Responsabilidad de validación de calidad:** evaluar de forma independiente y determinística la integridad estructural, de dominio y temporal de cualquier conjunto OHLCV (incluida la defensa en profundidad frente a velas abiertas, duplicados o desalineación temporal), clasificando los hallazgos en errores bloqueantes y advertencias informativas.
- **Compuerta obligatoria previa al guardado:** en el flujo integrado, la validación se ejecuta tanto sobre el histórico local previo (antes de consultar la fuente en modo incremental) como sobre el histórico combinado resultante antes de aceptar o reemplazar el histórico almacenado.

---

## 3. Requisitos funcionales (RF) y criterios de aceptación (EARS)

### RF-1 — Validación previa de configuración e ingesta inicial/incremental de velas cerradas
El sistema debe validar la fecha inicial configurada, proteger el histórico local existente y obtener únicamente velas cerradas respetando los parámetros configurados (fuente, activo, intervalo y fecha inicial).

- **Si** la fecha inicial configurada (`desde`) tiene formato inválido o es posterior al inicio de la última vela cerrada disponible (`desde + intervalo > referencia_utc`), **entonces el sistema debe** detener el proceso con estado `rechazado` (error explícito) antes de consultar la fuente externa y sin alterar el histórico previo.
- **Cuando** no exista un histórico local previo, **el sistema debe** descargar todas las velas cerradas desde la fecha inicial configurada hasta la última vela cerrada disponible, considerando una vela como cerrada si y solo si `marca_temporal + intervalo <= referencia_utc`.
- **Cuando** exista un histórico local previo, **el sistema debe** validar su legibilidad e integridad bloqueante (RF-2 y RF-3) antes de consultar la fuente externa; **si** el histórico local resulta ilegible o incumple alguna regla bloqueante, **entonces el sistema debe** considerarlo corrupto, detener el proceso con estado `rechazado` (error explícito) y abstenerse de consultar la fuente o sobrescribirlo automáticamente.
- **Cuando** exista un histórico local válido, **el sistema debe** actualizar únicamente hacia adelante solicitando a partir de `última_marca_local + intervalo` y conservar del lote recibido solo registros con marca temporal estrictamente posterior a `última_marca_local`, sin sobrescribir historia ya cerrada ni deduplicar silenciosamente marcas repetidas que provengan dentro del mismo lote nuevo.
- **Si** el inicio del histórico local válido difiere de la fecha inicial configurada (`desde`), **entonces el sistema debe** emitir una advertencia explícita en el resumen sin eliminar registros previos ni ejecutar descargas retroactivas automáticas.
- **Mientras** la fuente externa devuelva una vela en curso (`marca_temporal + intervalo > referencia_utc`), **el sistema debe** descartar dicha vela en la etapa de ingesta antes de pasar los datos a la compuerta de validación.
- **Cuando** la ejecución incremental concluya sin error de comunicación pero sin nuevas velas cerradas disponibles, **el sistema debe** mantener el histórico previo intacto sin reescribirlo y finalizar exitosamente con estado `sin_cambios` y `0` velas nuevas incorporadas.

### RF-2 — Validación bloqueante de integridad estructural y de dominio
El sistema debe impedir el ingreso o conservación de datos malformados o financieramente imposibles.

- **Cuando** se evalúe un conjunto de datos OHLCV (ya sea histórico local previo, descarga inicial o histórico combinado resultante), **el sistema debe** verificar que contenga al menos `1` vela, marcas temporales explícitamente en zona horaria UTC y exactamente los cinco campos obligatorios (`open`, `high`, `low`, `close`, `volume`) en formato numérico válido.
- **Si** faltan campos obligatorios, existen campos adicionales inesperados o las marcas temporales carecen de zona horaria explícita o pertenecen a una zona distinta de UTC, **entonces el sistema debe** registrar un error bloqueante y rechazar el conjunto de datos.
- **Si** existen valores nulos o infinitos en cualquier campo OHLCV, **entonces el sistema debe** registrar un error bloqueante y rechazar el conjunto de datos.
- **Si** algún precio (`open`, `high`, `low`, `close`) es menor o igual a cero, **entonces el sistema debe** registrar un error bloqueante y rechazar el conjunto de datos.
- **Si** alguna vela incumple la consistencia OHLC (`high < max(open, close, low)` o `low > min(open, close, high)`), **entonces el sistema debe** registrar un error bloqueante y rechazar el conjunto de datos.
- **Si** alguna vela presenta volumen estrictamente negativo (`volume < 0`), **entonces el sistema debe** registrar un error bloqueante y rechazar el conjunto de datos.
- **Cuando** una vela presente rango nulo (`open == high == low == close`) con volumen estrictamente positivo (`volume > 0`), **el sistema debe** aceptarla como válida sin error ni advertencia.

### RF-3 — Validación bloqueante de integridad temporal (defensa en profundidad)
El sistema debe garantizar una serie cronológica alineada, estrictamente ordenada y libre de duplicados o velas abiertas/futuras, tanto en el flujo integrado como al validar datos de forma aislada.

- **Si** existen marcas temporales duplicadas (incluidos duplicados devueltos dentro de un mismo lote nuevo) o que no respeten un orden cronológico estrictamente creciente, **entonces el sistema debe** registrar un error bloqueante y rechazar el conjunto de datos.
- **Si** alguna marca temporal no está alineada a la malla exacta del intervalo configurado (para `1h`: horas exactas en UTC con minutos, segundos y subsegundos en `0`), **entonces el sistema debe** registrar un error bloqueante y rechazar el conjunto de datos (lo cual impide también intervalos sub-horarios).
- **Si** existe alguna marca temporal correspondiente a una vela abierta o futura respecto al instante de referencia en UTC (`marca_temporal + intervalo > referencia_utc`), **entonces el sistema debe** registrar un error bloqueante y rechazar el conjunto de datos como control independiente de defensa en profundidad.

### RF-4 — Detección no bloqueante de anomalías reales del mercado
El sistema debe visibilizar anomalías reales del histórico del exchange sin rechazar datos auténticos ni fabricar observaciones artificiales.

- **Cuando** el conjunto evaluado contenga al menos `2` velas y existan intervalos entre velas consecutivas estrictamente mayores al umbral de separación normal configurado (en el MVP configurado en `1h`), **el sistema debe** conservar el histórico sin imputar ni inventar precios y registrar una advertencia no bloqueante indicando cantidad total de huecos, duración máxima detectada y cada salto identificado por el par `(marca_anterior, marca_posterior)` junto con su duración.
- **Cuando** el conjunto evaluado contenga exactamente `1` vela válida, **el sistema debe** completar la verificación de continuidad sin error y reportar `0` huecos detectados.
- **Cuando** existan velas con volumen igual a cero (`volume == 0`, con o sin cambio de precio), **el sistema debe** conservar dichas velas y registrar una advertencia no bloqueante indicando la cantidad de registros afectados.
- **Cuando** se ejecute una actualización incremental con nuevas velas cerradas, **el sistema debe** evaluar las advertencias sobre el histórico combinado resultante e indicar además si aparecieron nuevos huecos o nuevas velas con volumen igual a cero en el tramo recién incorporado.

### RF-5 — Protección del histórico y persistencia segura ante aprobación o rechazo
El sistema debe evitar que una ejecución fallida, incompleta o interrumpida corrompa el histórico válido almacenado.

- **Si** se detecta uno o más errores bloqueantes durante la validación del histórico combinado resultante (o durante la descarga), **entonces el sistema debe** detener la actualización con estado `rechazado` (código de salida distinto de `0`), reportar el listado completo de errores detectados y mantener intacto sin sobrescribir el histórico válido anterior.
- **Cuando** el histórico combinado resultante supere todas las reglas bloqueantes (RF-2 y RF-3) y existan velas nuevas por guardar, **el sistema debe** crear automáticamente el directorio destino si no existe, persistir de forma segura (atómica) el histórico actualizado reemplazando el archivo previo únicamente tras completar la escritura sin errores, y finalizar exitosamente con estado `aprobado` (código de salida `0`).
- **Si** ocurre un error de acceso, permisos o entrada/salida durante la escritura, **entonces el sistema debe** preservar intacto el histórico previo válido y finalizar con estado `rechazado` (error explícito, código distinto de `0`).

### RF-6 — Resumen observable y reproducible para el operador
El sistema debe informar de manera clara, completa y reproducible el resultado de cada ejecución.

- **Cuando** finalice una ingesta validada (en cualquiera de sus estados: `aprobado`, `sin_cambios` o `rechazado`), **el sistema debe** emitir un resumen claro en la salida del proceso que incluya:
  - Estado final (`aprobado`, `sin_cambios` o `rechazado`).
  - Parámetros efectivos aplicados (`fuente`, `activo`, `intervalo` y `fecha inicial configurada`).
  - Rango temporal cubierto, cantidad total de velas y cantidad de velas nuevas incorporadas (cuando exista histórico disponible).
  - Huella determinística (hash) del conjunto de datos validado cuando el estado sea `aprobado` o `sin_cambios`.
  - Listado completo de errores bloqueantes detectados cuando el estado sea `rechazado`.
  - Resumen de advertencias no bloqueantes: conteo total de huecos, duración máxima, muestra acotada o detalle de huecos nuevos identificados por `(marca_anterior, marca_posterior)` y duración, conteo de velas con volumen igual a `0`, indicación de nuevas advertencias en el tramo incremental y eventual discrepancia de fecha inicial `desde`.

---

## 4. Requisitos no funcionales

- **Configuración externalizada:** todos los parámetros operativos (fuente, activo, intervalo, fecha inicial, umbral de separación normal para huecos y ubicaciones de almacenamiento) deben provenir de la configuración centralizada validada, sin valores literales fijos (Principio 8 de la Constitución).
- **Determinismo y reproducibilidad:** ante exactamente los mismos datos de entrada e instante de referencia en UTC (permitiendo fijar dicha referencia en pruebas automatizadas), las validaciones y la huella determinística (hash) deben producir siempre exactamente los mismos resultados (Principio 3).
- **Referencia temporal conservadora:** la referencia oficial en ejecución es el reloj del sistema en UTC; ante un pequeño desfase atrasado del reloj local respecto a la fuente, la ingesta excluye de forma segura la vela aún considerada abierta hasta la siguiente ejecución.
- **Idempotencia:** ejecutar la ingesta repetidamente cuando no existan nuevas velas cerradas mantiene el histórico intacto, preserva exactamente la misma huella (hash) y finaliza con estado `sin_cambios` y código `0`.
- **Verificabilidad automatizada:** todas las reglas bloqueantes, advertencias, modo inicial e incremental, manejo de errores de red/escritura y cálculo de huella deben verificarse mediante pruebas automatizadas reproducibles sin requerir conexión a red (Principio 7).
- **Fidelidad de los datos crudos:** el proceso nunca altera precios reales ni introduce observaciones sintéticas en el histórico crudo (Principios 1 y 3).
- **Simplicidad proporcional:** la solución se limita a cubrir la calidad, incrementalidad y seguridad de la ingesta del MVP sin introducir reportes persistentes adicionales ni infraestructura innecesaria (Principio 9).

---

## 5. Casos límite y tratamiento de errores

| Caso límite / escenario | Comportamiento esperado |
| --- | --- |
| **Fecha `desde` inválida o en el futuro** (`desde + intervalo > referencia_utc`) | Se detiene antes de consultar la fuente con estado `rechazado` (código `!= 0`) y error explícito; el histórico previo no se altera. |
| **Histórico local ausente** en primera ejecución | Descarga completa desde `desde`; si la fuente retorna `0` velas cerradas se trata como fallo (`rechazado`, código `!= 0`). |
| **Histórico local existente corrupto** (ilegible o falla RF-2/RF-3) | Se detecta antes de consultar la fuente; finaliza en `rechazado` (código `!= 0`) detallando errores, sin sobrescribir automáticamente. |
| **Descarga incremental sin nuevas velas cerradas** (sin error de red; lista vacía o solo vela abierta descartada) | Estado `sin_cambios`, `0` velas nuevas, histórico previo intacto sin reescribir, salida exitosa (`0`). |
| **Falla de comunicación o interrupción parcial durante descarga paginada** (red, timeout, límite de tasa) | Comportamiento todo o nada: se descartan lotes parciales, estado `rechazado` (código `!= 0`) y el histórico previo permanece intacto. |
| **Error de lectura/escritura en sistema de archivos** (permisos, disco lleno, corte en escritura) | Si el directorio destino no existe se crea automáticamente; ante error de E/S o escritura interrumpida el histórico previo queda intacto (persistencia atómica) y finaliza en `rechazado` (código `!= 0`). |
| **Múltiples errores bloqueantes simultáneos** | Se evalúan todas las reglas aplicables y se reporta la lista completa de errores, no solo el primero. |
| **Duplicados dentro del lote nuevo** vs. **borde ya existente** | En modo incremental se descartan marcas `<= última_marca_local`, pero nunca se deduplican marcas repetidas dentro del lote nuevo (RF-3 las rechaza). |
| **Discrepancia entre inicio del histórico local y `desde` configurada** | Actualiza solo hacia adelante y emite advertencia explícita en RF-6 sin borrar datos previos ni hacer backfill automático. |
| **Conjunto con exactamente `1` vela válida** | Se considera válido si cumple RF-2 y RF-3; reporta `0` huecos sin fallar. |
| **Velas con rango nulo (`O == H == L == C`) y `volume > 0`** | Válidas sin error ni advertencia. |
| **Velas con `volume == 0`** (con o sin cambio de precio) | Se conservan tal cual y se contabilizan como advertencia no bloqueante (RF-4). |
| **Huecos históricos de mantenimiento** (`> umbral configurado`) | Se conservan sin imputar y se reportan como advertencia con conteo, duración máxima y pares `(marca_anterior, marca_posterior)` con duración. |
| **Timestamps desalineados o intervalos `< 1h`** | Rechazados como error bloqueante por alineación horaria (RF-3). |
| **Vela en curso (abierta) devuelta por la fuente** | Descartada en ingesta (RF-1); si llegara a la etapa de validación se rechaza como error bloqueante (RF-3). |
| **Desfase menor de reloj local atrasado (`clock skew`)** | La vela recién cerrada en el exchange se excluye de forma conservadora hasta la siguiente ejecución, sin provocar corrupción ni rechazo falso. |

---

## 6. Fuera de alcance

Queda explícitamente fuera de esta especificación `001`:

- Soporte multi-activo, intervalos distintos de `1h`, consolidación desde múltiples exchanges o validación automática de cambios de activo/fuente sobre una misma ruta (se asume correspondencia fija 1-a-1 con `BTC/USDT`, `1h` y fuente configurada).
- Detección, filtrado o rechazo estadístico de valores atípicos extremos (`outliers`) de precio o volumen.
- Imputación, interpolación o relleno artificial de huecos temporales en el histórico crudo.
- Tratamiento de huecos temporales durante el cálculo de retornos, etiquetado o generación de features (pertenece a especificaciones posteriores).
- Reanudación por checkpoints intermedios de descargas paginadas interrumpidas.
- Sincronización de reloj contra servidores del exchange.
- Umbrales bloqueantes de frescura de datos o de duración máxima de huecos recientes para operación automatizada en producción.
- Orquestación o ejecución programada automática (por ejemplo, descargas automáticas cada hora) e inferencia en vivo para la API.
- Persistencia de reportes históricos de calidad en archivos o bases de datos separadas.
- Cambios en etiquetado, generación de features, divisiones temporales, entrenamiento, evaluación o despliegue.

---

## 7. Criterios de aceptación y finalización

Esta especificación se considerará completamente implementada y cerrada cuando se cumplan todas las condiciones siguientes:

1. **Verificación objetiva sobre el histórico real (exploración en notebook):** al evaluar el histórico real de `BTC/USDT (1h)` durante la revisión exploratoria previa a la promoción, la validación emite veredicto **`aprobado` (`0` errores bloqueantes)** y reporta explícitamente como advertencias no bloqueantes la cantidad de huecos temporales reales existentes, su duración máxima y la cantidad de velas con volumen igual a `0`.
2. **Cumplimiento íntegro de RF-1 a RF-6:** todos los requisitos funcionales y los escenarios de la Sección 5 operan conforme a esta especificación.
3. **Cobertura de pruebas automatizadas reproducibles (sin red):** existen pruebas automatizadas determinísticas que verifican cada error bloqueante (RF-2 y RF-3), cada advertencia no bloqueante (RF-4), el modo inicial e incremental, la idempotencia (`sin_cambios`), la persistencia atómica y protección del histórico previo ante fallo o rechazo (RF-5), el cálculo determinístico de huella y el contenido del resumen observable (RF-6).
4. **Calidad y gobernanza:** todas las pruebas y verificaciones de calidad del proyecto pasan sin errores después de cada paso implementado y se cumplen íntegramente los principios de [docs/constitucion.md](../../docs/constitucion.md).

---

## 8. Dudas abiertas (`[NECESITA ACLARACIÓN]`)

Ninguna duda abierta tras la revisión QA.
