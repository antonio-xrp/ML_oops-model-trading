# Spec 002 — Paridad Train/Serve de Features y Tratamiento de Huecos Temporales

- **Estado:** implementada
- **Activo e intervalo:** `BTC/USDT`, velas `1h` · **Referencia:** [docs/constitucion.md](../../docs/constitucion.md)

## Contexto y objetivo
Actualmente el cálculo de features depende de una columna de retornos producida por el módulo de etiquetado futuro, lo que rompe el principio de paridad entre entrenamiento e inferencia. Además, los retornos logarítmicos y ventanas móviles se calculan por posición de fila y no por tiempo real: ante los huecos legítimos del histórico (`> 1h`, hasta `34h`), se mezclan saltos multi-hora como si fueran retornos de `1h` y las ventanas arrastran velas fuera de su horizonte calendario.

**Objetivo:** desacoplar completamente el cálculo causal de features del etiquetado futuro y definir un tratamiento matemático consistente, determinístico y configurable de los huecos `> 1h` en retornos, features y target sin imputar precios en los datos crudos.

## Requisitos funcionales (EARS)
- **RF-1 (Paridad train/serve e independencia causal):**
  - **EL SISTEMA** calcula las cinco features actuales (`vol_6h`, `vol_1d`, `vol_1w`, `vol_1m`, `vol_rel`) directamente a partir de una serie OHLCV horaria cerrada en UTC, sin depender del módulo de etiquetado ni de columnas generadas por este.
  - **CUANDO** se calculen las features sobre una serie truncada en `t` frente a la serie completa con datos posteriores a `t`, **EL SISTEMA** produce exactamente los mismos valores en `t` (invarianza causal estricta).
  - **EL SISTEMA** mantiene intacto el orden configurado de features y devuelve los resultados alineados exclusivamente a las marcas temporales reales presentes en la entrada, sin añadir filas sintéticas.
- **RF-2 (Validación de precondiciones de entrada):**
  - **SI** la serie de entrada está vacía, carece de las columnas requeridas (`close` para etiquetado; `close` y `volume` para features), presenta marcas temporales sin UTC, nulas, duplicadas, desordenadas o fuera de la malla exacta de `1h` en punto, o contiene precios `<= 0`, volúmenes `< 0`, nulos o infinitos, **ENTONCES EL SISTEMA** rechaza la operación con un error explícito.
  - **EL SISTEMA** no muta la serie de entrada original del llamador.
- **RF-3 (Definición única de retornos logarítmicos horarios ante huecos):**
  - **EL SISTEMA** comparte una única definición causal de retorno logarítmico horario entre features y target, evaluada sobre la malla temporal regular de `1h` en UTC sin imputar precios ni inventar velas.
  - **CUANDO** existan las velas de `t - 1h` y `t`, **EL SISTEMA** calcula el retorno horario como `ln(close[t] / close[t - 1h])`.
  - **CUANDO** falte la vela inmediata anterior (`t - 1h`) —inicio de serie o primera vela tras un hueco `> 1h`— **EL SISTEMA** marca el retorno horario en `t` como indefinido (`NaN`), evitando tratar saltos multi-hora como retornos de `1h`.
- **RF-4 (Ventanas móviles de volatilidad sobre tiempo real y cobertura mínima):**
  - **EL SISTEMA** calcula cada feature de volatilidad como la desviación estándar muestral de los retornos horarios válidos dentro de la ventana calendario `(t - W, t]`, donde `W` es la ventana en horas configurada para cada feature.
  - **SI** no han transcurrido al menos `W` horas desde la primera marca de la serie (`t < t_0 + W`, calentamiento inicial) o la cantidad de retornos horarios válidos en `(t - W, t]` es menor al umbral mínimo `max(2, techo(W * cobertura_minima))`, **ENTONCES EL SISTEMA** emite `NaN` para esa feature en `t`.
  - **CUANDO** la ventana cumpla el mínimo de observaciones válidas, **EL SISTEMA** calcula la desviación estándar únicamente con esos retornos válidos sin extender la ventana más allá de `W` horas hacia el pasado.
- **RF-5 (Volumen relativo sobre tiempo real y protección ante volumen cero):**
  - **EL SISTEMA** calcula `vol_rel` en `t` como el cociente entre `volume[t]` y la media aritmética de los volúmenes presentes en la ventana calendario `(t - W_vol, t]` de longitud `W_vol` horas configurada.
  - **SI** la ventana aún no cubre `W_vol` horas desde la primera marca de la serie (`t < t_0 + (W_vol - 1)h`), la cantidad de velas presentes en `(t - W_vol, t]` es menor a `max(1, techo(W_vol * cobertura_minima))` o la media móvil de volumen resulta `0`, **ENTONCES EL SISTEMA** emite `NaN` en `t` (nunca infinito).
  - **CUANDO** `volume[t] == 0` pero la media móvil de la ventana es estrictamente positiva (`> 0`) y cumple la cobertura mínima, **EL SISTEMA** emite `0.0`.
- **RF-6 (Target futuro con integridad estricta):**
  - **EL SISTEMA** calcula el target (`std_futura`) en `t` como la desviación estándar muestral de los retornos horarios estrictamente futuros en la ventana calendario `(t, t + H]`, donde `H` es el horizonte configurado en horas (`24h`), sin incluir nunca el retorno de `t`.
  - **SI** falta cualquiera de los `H` retornos horarios en `(t, t + H]` —por fin de serie o por cualquier hueco `> 1h` dentro del horizonte futuro— **ENTONCES EL SISTEMA** asigna `NaN` a `std_futura` en `t` (cobertura `100%` estricta).
- **RF-7 (Configuración externalizada y ensamblaje del dataset supervisado):**
  - **EL SISTEMA** externaliza en configuración validada las ventanas en horas de las features de volatilidad (`W >= 2`), la ventana de volumen relativo (`W_vol >= 1`), el horizonte del target (`H >= 2`) y la fracción de cobertura mínima (`(0, 1]`, valor inicial `0.90`), sin literales codificados en la lógica.
  - **CUANDO** se ensamble el conjunto supervisado de entrenamiento, **EL SISTEMA** calcula features y target de forma independiente sobre la misma serie cruda, los alinea por marca temporal y descarta únicamente las filas con algún valor indefinido (`NaN`), manteniendo intactos los datos crudos.

## Casos límite no obvios
- **Equivalencia en serie sin huecos:** sobre una serie horaria continua sin huecos ni volúmenes nulos prolongados, los valores de retornos, features (pasado el calentamiento) y target coinciden exactamente con el cálculo estándar sobre las últimas `W` y próximas `H` horas.
- **Calentamiento inicial (*warm-up*) con cobertura `< 1`:** la tolerancia de cobertura aplica solo a huecos internos una vez cumplido el ancho calendario completo (`t >= t_0 + W` para volatilidad y `t >= t_0 + (W_vol - 1)h` para volumen); las series cortas (incluso `1` vela) no fallan y emiten `NaN` en ventanas sin historia suficiente.

## Fuera de alcance
Creación de nuevas features o cambios de nombre/contrato del vector actual, imputación de precios o velas en datos crudos, cambios en validación de ingesta (Spec 001), purga de hold-out, percentiles de régimen, métricas/entrenamiento o regeneración del modelo productivo (Spec 003), y capa de inferencia/API REST (Fase 3).

## Criterios de cierre
1. Validación previa sobre el histórico real de `BTC/USDT (1h)` (`27` huecos reales y `3` velas con `volume == 0`) demostrando cero retornos multi-hora contaminados, cuantificación exacta de filas retenidas vs descartadas y ausencia de infinitos o fugas futuras.
2. Verificación con pruebas automatizadas determinísticas de `RF-1` a `RF-7`, paridad train/serve (features calculables sin invocar etiquetado), invarianza causal ante huecos y cumplimiento de las verificaciones de calidad del proyecto.
