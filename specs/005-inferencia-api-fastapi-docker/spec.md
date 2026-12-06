# Spec 005 — Inferencia, API REST y Contenedor Local

- **Estado:** implementada
- **Activo e intervalo:** `BTC/USDT`, velas `1h` · **Referencia:** [docs/constitucion.md](../../docs/constitucion.md), [docs/api_contract.md](../../docs/api_contract.md)

## Contexto y objetivo
Con el modelo `@champion` versionado y empaquetado de forma atómica en disco (Fase 2), el sistema todavía carece de una capa de servicio para consumir predicciones de volatilidad realizada a 24h sin depender del entorno de entrenamiento ni del servidor de tracking.

**Objetivo:** cerrar el alcance local del proyecto incorporando el motor de inferencia con paridad *train/serve*, la API REST oficial (`/health`, `/model/info`, `/predict/latest`, `/predict`), caché acotado al cierre de vela, pruebas automatizadas sin red y empaquetado ejecutable en contenedor local.

## Requisitos funcionales (EARS)
- **RF-1 (Carga verificada del bundle e independencia en runtime):**
  - **CUANDO** inicie el servicio, **EL SISTEMA** carga y verifica la integridad, metadatos y firma del bundle `@champion` directamente desde disco, sin depender de un servidor o base de datos de tracking ni del módulo de etiquetado.
  - **SI** el bundle `@champion` está ausente, incompleto o falla su verificación, **ENTONCES EL SISTEMA** no oculta el fallo ni sirve predicciones inválidas, devolviendo `503` en las rutas de predicción y metadatos del modelo, mientras `GET /health` responde `200` con estado `"degradado"`, modelo no cargado y versión nula.
- **RF-2 (Paridad de features, positividad y derivadas de régimen):**
  - **EL SISTEMA** transforma la serie OHLCV de entrada usando exactamente la misma lógica causal de features que en entrenamiento sobre velas horarias cerradas.
  - **CUANDO** emita una predicción, **EL SISTEMA** garantiza una volatilidad horaria finita acotada al mínimo positivo configurado, deriva la volatilidad a 24h, la volatilidad anualizada (base 24/7), el movimiento esperado 1-sigma en USDT respecto al último cierre, y calcula el régimen (`baja`, `media`, `alta`) junto con su rango percentil (`0–100`) a partir de los percentiles del bundle activo.
  - **SI** las features calculadas para la última vela cerrada contienen valores nulos o no finitos, **ENTONCES EL SISTEMA** rechaza la inferencia explícitamente.
- **RF-3 (Caché acotado al cierre de vela y endpoint en vivo `GET /predict/latest`):**
  - **CUANDO** se solicite `GET /predict/latest`, **EL SISTEMA** obtiene del exchange las últimas velas necesarias, descarta toda vela abierta, calcula la predicción y responde conforme al contrato oficial, omitiendo el vector de features salvo que se indique `incluir_features=true`.
  - **MIENTRAS** no transcurra el tiempo de vida configurado del caché ni se alcance el cierre horario UTC de la siguiente vela, **EL SISTEMA** reutiliza en memoria la última lectura/predicción válida para evitar consultas repetidas al exchange.
  - **SI** falla la consulta al exchange, las velas cerradas disponibles son insuficientes o la última vela cerrada supera la tolerancia máxima de retraso configurada respecto a la última vela cerrada esperada, **ENTONCES EL SISTEMA** responde `503` sin almacenar el error en caché.
- **RF-4 (Inferencia determinística `POST /predict`, salud e información de modelo):**
  - **CUANDO** se invoque `POST /predict`, **EL SISTEMA** valida estructura, cantidad mínima de velas cerradas, marcas horarias UTC estrictamente crecientes y alineadas a `1h` no futuras respecto a la hora UTC actual, precios positivos, consistencia OHLC y volumen no negativo (tolerando huecos internos siempre que la última vela produzca features finitas); ante incumplimiento responde `422`, y ante éxito devuelve exactamente el mismo esquema de respuesta que `GET /predict/latest` (incluyendo soporte opcional de `incluir_features=true`).
  - **EL SISTEMA** expone en `GET /health` exactamente el esquema del contrato (`estado`, `modelo_cargado`, `modelo_version`, `activo`), y en `GET /model/info` los metadatos del `@champion` activo.
- **RF-5 (Configuración externalizada, verificación sin red y contenedor local):**
  - **EL SISTEMA** lee rutas, activo, horizonte, tolerancia de retraso, umbrales de inferencia y parámetros de caché desde la configuración validada (sobreescribible vía variable de entorno), sin literales en lógica ni descarga en vivo en pruebas automatizadas.
  - **EL SISTEMA** cuenta con una definición de contenedor reproducible ejecutable localmente que arranca directamente el servidor HTTP (sin alterar la CLI) usando la configuración y el bundle `@champion` sin requerir tracking activo.

## Casos límite no obvios
- **Frontera de cierre horario con caché vigente:** si el tiempo de vida configurado aún no vence pero ya cerró una nueva vela horaria UTC, el caché expira al cierre de vela para no servir una hora desactualizada.
- **Cambio de parámetro `incluir_features` dentro de la ventana de caché:** consultar primero con `false` y luego con `true` (o viceversa) dentro del mismo intervalo válido no altera los valores predichos ni fuerza una re-consulta innecesaria al exchange.
- **Vela en curso devuelta por el exchange:** cualquier vela cuya marca temporal más el intervalo supere la hora UTC actual se descarta antes de calcular features y antes de seleccionar `vela_referencia_utc`.
- **Huecos históricos recientes en la serie:** incluso con el mínimo de velas requerido, un hueco reciente que impida alcanzar la cobertura mínima de alguna ventana produce features nulas y debe rechazarse (`422` en `POST /predict`, `503` en `GET /predict/latest`).
- **Misma serie con formato inválido o precios/volúmenes anómalos:** precios `<= 0`, volúmenes `< 0`, `high < low`, NaN/infinitos o timestamps duplicados/desordenados/no alineados a `1h` UTC deben rechazarse con `422` antes de inferir.

## Fuera de alcance
- Señales direccionales, ejecución de órdenes, gestión de portafolio, autenticación/rate-limiting externo, despliegue en VPS/nube, observabilidad online `T+24h` o detección automática de *drift* (Fase 4 descartada del alcance del proyecto) y reentrenamiento desde la API.

## Criterios de cierre
1. Pruebas automatizadas determinísticas sin conexión a red que cubran carga/corrupción del bundle, paridad de cálculo con entrenamiento, expiración de caché por TTL y por cierre de vela, respuestas y errores (`200`, `422`, `503`) de los 4 endpoints y fidelidad al contrato oficial.
2. Construcción y arranque verificado en local del contenedor sirviendo `/health`, `/model/info` y `/predict` con el `@champion` activo (previa confirmación antes de modificar dependencias o configuración).
3. Verificaciones completas de calidad del repositorio (pruebas unitarias/API, linting y formato) en verde.
