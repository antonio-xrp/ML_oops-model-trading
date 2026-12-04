# Spec 001 — Ingesta Incremental, Resiliencia y Validación OHLCV

- **Estado:** implementada
- **Activo e intervalo:** `BTC/USDT`, velas `1h` · **Referencia:** [docs/constitucion.md](../../docs/constitucion.md)

## Contexto y objetivo
La obtención actual descarga todo el histórico desde cero en cada ejecución, carece de reintentos ante fallos transitorios de comunicación y no valida la calidad de las velas antes de guardarlas. El histórico real del mercado contiene anomalías legítimas (huecos por mantenimiento y velas con volumen cero), mientras que fallos de origen o escritura pueden introducir velas abiertas o datos corruptos.

**Objetivo:** actualizar de forma incremental, resiliente y segura el histórico OHLCV de `BTC/USDT (1h)`, protegiendo el histórico previo válido mediante una compuerta determinística de validación, persistencia atómica y trazabilidad reproducible.

## Requisitos funcionales (EARS)
- **RF-1 (Validación previa de configuración y fuente):**
  - **SI** la fecha inicial configurada (`desde`) tiene formato inválido (no ISO 8601 UTC) o es posterior al inicio de la última vela cerrada (`desde + intervalo > referencia_utc`), **ENTONCES EL SISTEMA** detiene la ejecución con estado `rechazado` antes de consultar la fuente y sin alterar el histórico previo.
  - **SI** la fuente configurada es inválida o no soporta consulta de velas históricas para el intervalo solicitado, **ENTONCES EL SISTEMA** finaliza de inmediato en `rechazado` sin reintentos.
- **RF-2 (Ingesta inicial, incremental y vela en curso):**
  - **CUANDO** no exista histórico local, **EL SISTEMA** descarga todas las velas cerradas (`marca + intervalo <= referencia_utc`) desde `desde`; si obtiene `0` velas cerradas, finaliza en `rechazado`.
  - **CUANDO** exista histórico local, **EL SISTEMA** valida primero su legibilidad y reglas bloqueantes (RF-4 y RF-5) antes de consultar la fuente; si resulta ilegible o inválido, finaliza en `rechazado` sin consultar la fuente ni sobrescribirlo.
  - **CUANDO** el histórico local sea válido, **EL SISTEMA** solicita solo velas posteriores a la última marca guardada, conserva únicamente marcas estrictamente posteriores sin sobrescribir historia ni deduplicar marcas repetidas dentro del lote nuevo, y advierte si el inicio local difiere de `desde` (sin backfill ni borrado).
  - **MIENTRAS** la fuente devuelva una vela en curso (`marca + intervalo > referencia_utc`), **EL SISTEMA** la descarta en la etapa de ingesta utilizando una única referencia temporal UTC para toda la ejecución.
  - **CUANDO** una ejecución incremental concluya sin error de red y sin nuevas velas cerradas, **EL SISTEMA** deja el histórico intacto sin reescribirlo y finaliza en `sin_cambios` (`0` velas nuevas, salida exitosa).
- **RF-3 (Resiliencia y paginación segura):**
  - **SI** ocurre un fallo transitorio de comunicación durante la descarga de un lote (timeout, límite de tasa, protección anti-abuso o indisponibilidad temporal), **ENTONCES EL SISTEMA** reintenta automáticamente con espera creciente hasta el máximo de intentos configurado; si se agotan, aborta todo-o-nada en `rechazado` preservando el histórico previo.
  - **SI** ocurre un error determinístico de la fuente (activo inválido, operación no soportada o rechazo permanente), **ENTONCES EL SISTEMA** falla de inmediato en `rechazado` sin reintentar.
  - **SI** la paginación recibe una respuesta cuyo cursor temporal no avanza estrictamente, **ENTONCES EL SISTEMA** detiene el bucle con estado `rechazado` para evitar bucles infinitos.
- **RF-4 (Validación bloqueante de estructura y dominio):**
  - **EL SISTEMA** exige al menos `1` vela, marcas temporales explícitas en UTC sin nulos, exactamente los cinco campos numéricos obligatorios (`open`, `high`, `low`, `close`, `volume`, sin faltantes, extra ni duplicados), sin valores nulos ni infinitos, precios estrictamente positivos (`> 0`), consistencia OHLC (`high >= max(open, close, low)` y `low <= min(open, close, high)`) y `volume >= 0`.
  - **CUANDO** una vela presente rango nulo (`open == high == low == close`) con `volume > 0`, **EL SISTEMA** la acepta sin error ni advertencia. Ante múltiples fallos simultáneos, reporta la lista completa de errores.
- **RF-5 (Validación bloqueante temporal — defensa en profundidad):**
  - **EL SISTEMA** rechaza marcas temporales duplicadas (incluidos duplicados internos del lote nuevo), orden no estrictamente creciente, marcas desalineadas a la malla exacta del intervalo (`1h` en punto UTC) y velas abiertas o futuras (`marca + intervalo > referencia_utc`).
- **RF-6 (Anomalías reales no bloqueantes):**
  - Sin imputar ni alterar precios, **EL SISTEMA** registra como advertencia: saltos entre velas consecutivas mayores al umbral normal configurado (conteo, duración máxima y pares `(marca_anterior, marca_posterior, duracion)`; con `1` vela reporta `0` huecos), conteo de velas con `volume == 0` y, en modo incremental, cuáles anomalías son nuevas en el tramo incorporado.
- **RF-7 (Persistencia atómica y resumen observable):**
  - **SI** se detecta cualquier error bloqueante, corte irrecuperable de descarga o fallo de E/S, **ENTONCES EL SISTEMA** finaliza en `rechazado` (código distinto de `0`) manteniendo intacto el histórico previo.
  - **CUANDO** el conjunto resultante apruebe y existan velas nuevas, **EL SISTEMA** crea el directorio destino si falta, persiste atómicamente el histórico y finaliza en `aprobado` (código `0`).
  - **CUANDO** finalice cualquier ejecución, **EL SISTEMA** emite un resumen con estado (`aprobado`, `sin_cambios` o `rechazado`), parámetros efectivos, rango temporal, velas totales/nuevas, huella determinística (hash) del conjunto validado (en `aprobado`/`sin_cambios`), errores completos (en `rechazado`) y resumen acotado de advertencias.

## Casos límite no obvios
- **Parámetros externalizados y determinismo:** todos los parámetros operativos (fuente, activo, intervalo, `desde`, umbral de huecos, límite por lote y política de reintentos) provienen de configuración externalizada; fijar la misma entrada y referencia UTC produce siempre el mismo resultado y la misma huella.
- **Idempotencia y desfase menor de reloj (*clock skew*):** reejecutar sin velas nuevas mantiene el archivo sin reescribir y conserva la misma huella (`sin_cambios`); ante reloj local levemente atrasado, la vela recién cerrada se excluye de forma conservadora hasta la siguiente ejecución.

## Fuera de alcance
Multi-activo, intervalos distintos de `1h`, detección de *outliers*, imputación de huecos en datos crudos, tratamiento de huecos en features/target (Spec 002), checkpoints intermedios de descarga, sincronización de reloj NTP, reportes persistentes aparte, ejecución programada o cambios en entrenamiento/API.

## Criterios de cierre
1. La validación en frío sobre el histórico real de `BTC/USDT (1h)` emite `aprobado` (`0` errores bloqueantes) y reporta los huecos reales, su duración máxima y las velas con volumen cero.
2. Todos los requisitos `RF-1` a `RF-7` y escenarios de error están verificados con pruebas automatizadas determinísticas sin conexión a red y pasan las verificaciones de calidad del proyecto.
