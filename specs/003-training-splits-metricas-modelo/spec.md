# Spec 003 — Splits Temporales con Purga, Métricas, Calibración y Modelo Limpio

- **Estado:** implementada
- **Activo e intervalo:** `BTC/USDT`, velas `1h` · **Referencia:** [docs/constitucion.md](../../docs/constitucion.md)

## Contexto y objetivo
Tras corregir la ingesta (Spec 001) y desacoplar features y target ante huecos (Spec 002), el flujo de entrenamiento aún presenta cinco brechas críticas: la partición `hold-out` carece de purga temporal y descarta las marcas de tiempo; la evaluación omite `RMSE` y `QLIKE` y no bloquea modelos que fallen en `hold-out`; no se ha evaluado formalmente una transformación logarítmica/calibración del target; los percentiles de régimen se calculan sobre todo el histórico desde 2018 en lugar de la ventana reciente de `365` días del contrato; y el entrenamiento siempre exige descarga en vivo.

**Objetivo:** consolidar el flujo de validación temporal, métricas, puerta de aceptación, selección calibrada del modelo, metadatos de régimen recientes y entrenamiento reproducible para regenerar limpiamente el dataset procesado y el modelo productivo.

## Requisitos funcionales (EARS)
- **RF-1 (Particiones temporales con purga y marcas temporales intactas):**
  - **EL SISTEMA** divide el conjunto supervisado en orden estrictamente cronológico (sin mezclado) en desarrollo (`dev`) y evaluación final (`hold-out`), y construye ventanas expansivas *walk-forward* sobre `dev`, preservando las marcas temporales en `UTC` de cada observación.
  - **EL SISTEMA** aplica una purga temporal (`>= horizonte_horas`) tanto entre `dev` y `hold-out` (`gap_holdout`) como entre entrenamiento y prueba de cada ventana *walk-forward* (`gap_walkforward`), garantizando que ninguna ventana objetivo futura `(t, t + H]` de entrenamiento se solape con el bloque de evaluación.
  - **SI** alguna purga configurada es menor que `horizonte_horas` o las observaciones disponibles son insuficientes para construir `dev`, `hold-out` o todas las ventanas *walk-forward* tras la purga, **ENTONCES EL SISTEMA** rechaza la operación con un error explícito.
- **RF-2 (Métricas de evaluación frente al baseline `vol_1d`):**
  - **EL SISTEMA** calcula `MAE`, `RMSE`, `QLIKE` (sobre varianzas: media de `y² / ŷ² - ln(y² / ŷ²) - 1`) y `R²` tanto para el modelo como para el baseline de persistencia (`vol_1d`) en cada ventana *walk-forward* y en `hold-out`.
  - **SI** el target observado o alguna predicción contiene valores no finitos o `<= 0` al evaluar `QLIKE`, **ENTONCES EL SISTEMA** falla explícitamente en lugar de producir infinitos o métricas silenciosamente inválidas.
- **RF-3 (Puerta de aceptación en walk-forward y hold-out):**
  - **CUANDO** concluya *walk-forward* sobre `dev`, **EL SISTEMA** exige que el modelo obtenga menor `MAE` que `vol_1d` en al menos la fracción configurada de ventanas (`min_ventanas_positivas_frac`).
  - **CUANDO** el modelo apruebe *walk-forward*, **EL SISTEMA** lo entrena únicamente sobre `dev`, lo evalúa una sola vez sobre `hold-out` y exige superar al baseline `vol_1d` simultáneamente en `MAE` y `QLIKE` en `hold-out` (`RMSE` y `R²` se registran como diagnóstico).
  - **SI** el modelo incumple la puerta en *walk-forward* o en `hold-out`, **ENTONCES EL SISTEMA** marca la corrida como `rechazado` conservando sus métricas registradas, y no entrena, guarda ni registra un modelo final como válido.
- **RF-4 (Evaluación de log-target/calibración y positividad garantizada):**
  - Antes de promover la lógica de modelado, **EL SISTEMA** valida experimentalmente sobre `dev` (sin consultar `hold-out`) el enfoque lineal frente a variantes con transformación logarítmica del target (con y sin corrección de sesgo al retransformar) y ajuste de regularización, comparando `MAE`, `RMSE`, `QLIKE`, `R²` y calibración.
  - **EL SISTEMA** promueve la variante ganadora del experimento sobre `dev` y garantiza que toda predicción de volatilidad emitida sea finita y estrictamente positiva (`> 0`).
- **RF-5 (Percentiles de régimen en ventana reciente y metadatos trazables):**
  - **CUANDO** un modelo sea aprobado y reentrenado sobre el conjunto supervisado completo, **EL SISTEMA** calcula los umbrales de régimen (`p33` y `p66`) y una rejilla compacta de percentiles (`p0` a `p100`) sobre las observaciones de `std_futura` comprendidas en los últimos `ventana_percentiles_dias` días calendario (`365` días respecto a la última marca temporal disponible).
  - **EL SISTEMA** guarda en los metadatos del artefacto: nombre canónico alineado al contrato (`volatilidad_btc_ridge`), versión, features ordenadas, horizonte, `ventana_percentiles_dias`, cobertura efectiva en días, `p33`/`p66`, rejilla `p0..p100`, fecha de entrenamiento en `UTC`, cantidad de observaciones e identidad del dataset (rango temporal y huella `SHA-256`).
- **RF-6 (Trazabilidad completa de corridas):**
  - **EL SISTEMA** registra en cada ejecución (aprobada o rechazada) los parámetros efectivos (regularización, purgas, transformación del target, horizonte y ventana de percentiles), la identidad del dataset (rango temporal y `SHA-256`), las métricas de modelo y baseline por ventana *walk-forward* y en `hold-out`, y el estado final (`aprobado` o `rechazado`).
- **RF-7 (Entrenamiento reproducible sin descarga en vivo y configuración externalizada):**
  - **EL SISTEMA** permite ejecutar el entrenamiento directamente sobre los datos crudos locales previamente validados sin conectarse al exchange, conservando también la opción de ejecutar actualización incremental previa cuando se solicite.
  - **EL SISTEMA** externaliza todos los parámetros de división, purga, evaluación, regularización, transformación del modelo y ventana de percentiles en configuración validada, sin literales en la lógica.

## Casos límite no obvios
- **Huecos en la frontera `dev` → `hold-out`:** aunque falten horas intermedias por huecos descartados en Spec 002, la purga garantiza separación temporal efectiva `>= gap_holdout` horas y cero solapamiento de horizontes futuros `(t, t + H]`.
- **Rechazo en `hold-out` tras aprobar *walk-forward*:** las métricas de ambas etapas quedan registradas bajo estado `rechazado` sin generar artefactos de modelo en disco ni registrar modelo como válido.
- **Historia menor a `ventana_percentiles_dias`:** si el conjunto cubre menos de `365` días (p. ej., pruebas sintéticas), los percentiles se calculan con la historia disponible dejando registrada la cobertura efectiva en días.
- **Predicciones no positivas o extremas:** el modelo promovido nunca debe emitir volatilidades `<= 0` ni valores no finitos; cualquier violación al evaluar `QLIKE` detiene el flujo explícitamente.

## Fuera de alcance
Cambios en ingesta incremental o validación cruda (Spec 001), cálculo de features o target (Spec 002), nuevas familias de modelos o nuevas features, alias productivo `@champion`, política automática *Champion vs Challenger* y CI (Fase 2), capa de inferencia/API REST (Fase 3) y monitoreo online `T+24h` (Fase 4).

## Criterios de cierre
1. Validación previa en cuaderno sobre el histórico limpio de `BTC/USDT (1h)` verificando purgas sin fuga, métricas `MAE/RMSE/QLIKE/R²` vs `vol_1d`, comparativa en `dev` (lineal vs log-target/calibración), percentiles de `365` días y celda final de resumen conciso con veredicto de promoción.
2. Pruebas automatizadas determinísticas cubriendo `RF-1` a `RF-7` y todos los casos límite, junto con las verificaciones de calidad del proyecto en verde.
3. Regeneración limpia del dataset procesado y generación de un nuevo modelo validado y trazable tras confirmación explícita del usuario antes de sobrescribir archivos locales o registros.
