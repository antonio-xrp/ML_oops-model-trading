# Spec 004 — MLOps Core: Registro con Firmas, Champion vs Challenger, Bundle e Integración Continua

- **Estado:** implementada
- **Activo e intervalo:** `BTC/USDT`, velas `1h` · **Referencia:** [docs/constitucion.md](../../docs/constitucion.md)

## Contexto y objetivo
Con el flujo de entrenamiento y validación temporal consolidado en Fase 1, el sistema aún carece de gobierno de promociones: cada corrida aprobada registra una nueva versión sin firma de esquema ni comparación contra el modelo vigente en producción (`@champion`), no existe un bundle estable y verificado en disco para servir sin depender del servidor de tracking en runtime, no hay mecanismo seguro de *rollback* y falta verificación automática en CI.

**Objetivo:** incorporar firmas de esquema en el registro de modelos, una política automática *Champion vs Challenger*, un bundle determinístico atómico en disco con verificación de integridad, gestión manual/*rollback* de versiones aprobadas y un flujo automatizado de integración continua.

## Requisitos funcionales (EARS)
- **RF-1 (Firmas de esquema y registro versionado):**
  - **EL SISTEMA** registra junto a cada versión aprobada su firma explícita de entrada y salida (nombres, orden y tipo de las features esperadas, más tipo y positividad de la predicción) y sus metadatos trazables.
  - **SI** un modelo candidato incumple la puerta de aceptación (*walk-forward* o *hold-out*), **ENTONCES EL SISTEMA** conserva su corrida marcada como `rechazado` sin crear versión en el registro ni modificar `@champion` ni el bundle activo.
- **RF-2 (Política automática Champion vs Challenger):**
  - **CUANDO** un candidato supere la puerta de aceptación y no exista aún un `@champion` vigente, **EL SISTEMA** lo entrena sobre el conjunto completo, lo promueve automáticamente al alias `@champion` y genera el bundle activo.
  - **CUANDO** ya exista un `@champion` vigente con esquema compatible, **EL SISTEMA** evalúa tanto al `@champion` actual como al candidato entrenado sobre desarrollo exactamente sobre el mismo `hold-out` actual.
  - **SI** el candidato supera simultáneamente al `@champion` actual en `MAE` y `QLIKE` por al menos el margen mínimo configurado (`0` por defecto), **ENTONCES EL SISTEMA** entrena el candidato sobre el conjunto completo, actualiza `@champion` hacia la nueva versión y renueva el bundle activo; en caso contrario, registra la versión como aprobada no promovida (`no_promovido`) dejando intactos `@champion` y el bundle activo.
- **RF-3 (Bundle determinístico de inferencia en disco):**
  - **CUANDO** se promueva una versión a `@champion`, **EL SISTEMA** publica de forma atómica un bundle estable en disco con el artefacto del modelo, sus metadatos de contrato/régimen y un manifiesto de integridad (`nombre`, `version`, `alias`, firma de features, fecha de promoción y huellas `SHA-256` del artefacto y metadatos).
  - Antes de activar o sustituir el bundle, **EL SISTEMA** verifica su legibilidad, huellas `SHA-256`, compatibilidad con la firma y emisión de predicciones finitas `> 0`; ante cualquier fallo, preserva intacto el bundle previo.
  - **EL SISTEMA** garantiza que el bundle publicado sea completamente autocontenido para inferencia en Fase 3 sin requerir un servidor o base de datos de tracking activos en runtime.
- **RF-4 (Inspección, promoción manual y rollback seguro):**
  - **EL SISTEMA** permite listar las versiones aprobadas (identificando la versión `@champion` vigente) y promover o revertir manualmente `@champion` hacia una versión aprobada específica, re-sincronizando de forma atómica el bundle activo en disco.
  - **SI** se solicita promover o revertir a una versión inexistente, rechazada o cuyo artefacto/metadatos fallen la verificación de integridad, **ENTONCES EL SISTEMA** rechaza la operación explícitamente sin alterar `@champion` ni el bundle activo.
- **RF-5 (Integración continua automatizada y configuración externalizada):**
  - **EL SISTEMA** dispone de un flujo de integración continua ejecutado ante cambios en el repositorio que instala el entorno reproducible y valida estilo, formato, pruebas automatizadas (sin red ni descargas en vivo) y carga de configuración/CLI.
  - **EL SISTEMA** externaliza en configuración validada el alias productivo, el margen mínimo de mejora *Champion vs Challenger* y la ruta del bundle activo, sin literales codificados en la lógica.

## Casos límite no obvios
- **Empate exacto entre `@champion` y candidato:** la política exige mejora estricta; en empate se conserva al `@champion` vigente para evitar rotación innecesaria.
- **Incompatibilidad de esquema respecto al `@champion` vigente:** si las features del `@champion` previo difieren de las actuales, el sistema reporta la incompatibilidad explícitamente y detiene la promoción automática sin sobrescribir silenciosamente, dejando la versión registrada disponible para promoción manual trazada si el cambio fue intencional.
- **Fallo en escritura o corrupción parcial del bundle:** la actualización atómica evita dejar artefacto, metadatos y manifiesto desfasados entre sí.
- **Rollback idempotente:** promover una versión que ya ostenta `@champion` re-valida y sincroniza su bundle sin error.

## Fuera de alcance
Cambios en ingesta (Spec 001), cálculo de features/target (Spec 002), nuevas familias de modelos o búsqueda de hiperparámetros, servicio de inferencia y API REST (`FastAPI`, Fase 3), `Dockerfile` (Fase 3) y monitoreo online `T+24h` o despliegue en VPS.

## Criterios de cierre
1. Pruebas automatizadas determinísticas sin conexión a red cubriendo `RF-1` a `RF-5` y todos los casos límite (*bootstrap*, victoria, derrota, empate, incompatibilidad de esquema, integridad `SHA-256`, rollback e independencia del bundle respecto al tracking).
2. Flujo de CI validado y todas las verificaciones de calidad del proyecto en verde.
3. Promoción inicial verificada del modelo limpio actual de Fase 1 como `@champion` con su bundle determinístico validado en disco (previa confirmación antes de escribir en el registro o directorio de modelos).
