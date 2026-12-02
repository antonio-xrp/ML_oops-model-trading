# Constitución — mo_trading (v2.0)

Principios innegociables del proyecto. Todo plan, cambio, experimento e implementación DEBE cumplirlos.

1. **Integridad temporal**: prohibido introducir data leakage. Las features solo pueden utilizar información disponible al momento de la predicción; el target puede utilizar información futura para construir la variable objetivo.

2. **Validación temporal**: las divisiones de entrenamiento y evaluación deben respetar el orden cronológico. Prohibido utilizar `shuffle` o permitir contaminación entre conjuntos — incluida la contaminación indirecta cuando el horizonte del target cae dentro del periodo de evaluación. Debe aplicarse purga/gap (`>= horizonte_horas`) en walk-forward y hold-out.

3. **Reproducibilidad**: todo experimento y modelo debe poder identificarse mediante sus datos (rango temporal/hash), configuración, parámetros y resultados.

4. **Evaluación objetiva**: ningún modelo se considera válido únicamente por sus métricas de entrenamiento. Debe evaluarse frente al baseline (`vol_1d`) y cumplir los criterios de aceptación establecidos tanto en walk-forward como en hold-out.

5. **Trazabilidad y promoción segura**: distinguir modelos aceptados y rechazados. Si un modelo falla la puerta de aceptación, conservar las métricas de evaluación en MLflow marcándolo como `rechazado`, sin guardarlo ni registrarlo como válido. Un modelo nuevo solo reemplaza a producción (`@champion`) si supera los criterios de aceptación y la política Champion vs Challenger.

6. **Separación de responsabilidades y paridad train/serve**: mantener diferenciadas las etapas de ingesta, validación de datos, etiquetado, generación de features, entrenamiento, inferencia, API y monitoreo. `features/` nunca puede depender de `labeling/`. Entrenamiento e inferencia deben invocar exactamente las mismas funciones de features y pipeline. La API en runtime no depende de un servidor MLflow activo.

7. **Calidad verificable e incremental**: todo comportamiento crítico debe contar con pruebas automatizadas reproducibles. Después de cada paso o proceso implementado se deben ejecutar los tests y verificaciones de linting correspondientes antes de avanzar al siguiente paso.

8. **Configuración externalizada**: ningún parámetro del sistema (activo, exchange, horizontes, umbrales, hiperparámetros, rutas) se codifica como literal en `src/`. Vive en configuración versionada (`config/config.yaml`), validada con Pydantic y sobreescribible vía variable de entorno para portabilidad local → VPS.

9. **Simplicidad proporcional**: toda dependencia o herramienta de infraestructura nueva (modelos, orquestación, almacenamiento, despliegue) debe justificar qué problema actual resuelve que la opción más simple no resuelve.

10. **Observabilidad post-despliegue**: en predicción de volatilidad a 24h, la verdad observada llega automáticamente 24 horas después. El desempeño en producción debe monitorearse contra la volatilidad realizada real (T+24h) y contra cambios de distribución (drift), no solo con métricas offline.

## Gobernanza

- **Versión:** `v2.0` (evolución desde v1.0 para incorporar paridad train/serve, inferencia/API, política Champion vs Challenger, validación incremental por paso y observabilidad post-despliegue).
- Esta constitución tiene precedencia sobre cualquier plan o tarea que la contradiga. Si un cambio viola un principio, se corrige el cambio antes de implementarlo.
- Modificar un principio exige evidencia técnica del proyecto y actualización del número de versión.
