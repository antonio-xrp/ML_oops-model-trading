# Constitución — mo_trading

Principios innegociables. Toda spec, plan, tarea e implementación DEBE cumplirlos.

1. **Integridad temporal**: prohibido introducir data leakage. Las features
   solo pueden utilizar información disponible al momento de la predicción;
   el target puede utilizar información futura para construir la variable
   objetivo.

2. **Validación temporal**: las divisiones de entrenamiento y evaluación
   deben respetar el orden cronológico. Prohibido utilizar `shuffle` o
   permitir contaminación entre conjuntos — incluida la contaminación
   indirecta cuando el resultado de una etiqueta (su horizonte o ventana
   futura) cae dentro del periodo de evaluación. Debe aplicarse purga y
   embargo donde corresponda.

3. **Reproducibilidad**: todo experimento debe poder identificarse mediante
   sus datos, configuración, parámetros y resultados.

4. **Evaluación objetiva**: ningún modelo se considera válido únicamente
   por sus métricas de entrenamiento. Debe evaluarse frente al baseline y
   cumplir los criterios de aceptación establecidos.

5. **Trazabilidad**: distinguir modelos aceptados y rechazados. Si un
   modelo falla la puerta de aceptación, conservar las métricas de
   evaluación, pero no registrarlo como modelo válido.

6. **Separación de responsabilidades**: mantener diferenciadas las etapas
   de ingesta, etiquetado, generación de features y entrenamiento.

7. **Calidad verificable**: todo comportamiento crítico debe contar con
   pruebas automatizadas. Los cambios en datos, features, target,
   validación o entrenamiento deben incluir o actualizar pruebas que
   detecten errores y prevengan regresiones. Las pruebas deben poder
   ejecutarse de forma reproducible.

8. **Configuración externalizada**: ningún parámetro del sistema
   (horizontes, umbrales, hiperparámetros) se codifica como literal en el
   código. Vive en configuración versionada y validada.

9. **Simplicidad proporcional**: toda herramienta de infraestructura nueva
   (orquestación, almacenamiento, despliegue) debe justificar qué problema
   actual resuelve que la opción más simple no resuelve.

## Gobernanza

Esta constitución tiene precedencia sobre cualquier spec, plan o tarea que
la contradiga. Una spec que viole un principio se corrige antes de
implementarse, no la constitución. Modificar un principio exige evidencia
del proyecto (no conveniencia puntual) y se registra con número de versión.
