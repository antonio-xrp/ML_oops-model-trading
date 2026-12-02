---
name: sdd-constitution
description: >-
  SDD · Revisa de forma conservadora (o propone si no existe) la constitución de
  mo_trading (docs/constitucion.md) con principios innegociables de ML, MLOps y
  calidad verificable. Usar cuando el usuario invoque /sdd-constitution o pida
  evaluar un cambio importante en los principios innegociables del proyecto.
argument-hint: "[motivo o contexto del cambio propuesto]"
---

# SDD · Constitution (Revisión Conservadora de Principios Innegociables)

Actúa en modo de análisis y propuesta: **NO escribas código ni modifiques `docs/constitucion.md` todavía; espera aprobación explícita del usuario.**

## Entradas

- Contexto opcional: todo texto proporcionado por el usuario después de `/sdd-constitution` explicando qué principio desea auditar o por qué se plantea un cambio importante.

## Pasos

1. Carga primero el skill base `sdd` (`.agents/skills/sdd/SKILL.md`) para respetar las convenciones SDD del proyecto.
2. Lee completos `docs/constitucion.md`, `AGENTS.md`, `MEMORY.md` y el código relevante del proyecto.
3. Si `docs/constitucion.md` ya existe (caso normal en `mo_trading`), realiza una **revisión conservadora**:
   - **No reduzcas ni reescribas** los principios vigentes sin justificación técnica sólida.
   - Verifica si el cambio propuesto tiene evidencia técnica real en el proyecto (no conveniencia puntual).
   - Propón únicamente el ajuste puntual necesario (con el nuevo número de versión), manteniendo la constitución concisa (**máximo 40 líneas**).
4. Si `docs/constitucion.md` no existiera, propón principios cortos y verificables (**máximo 40 líneas**) que cubran los ejes clave de `mo_trading`:
   - Integridad temporal (cero data leakage) y validación temporal con purga/gap.
   - Reproducibilidad, evaluación objetiva frente a baseline y promoción segura (Champion vs Challenger).
   - Separación de responsabilidades y paridad train/serve (ingesta, validación, etiquetado, features, entrenamiento, inferencia, API y monitoreo).
   - Calidad verificable e incremental (tests automatizados y linter tras cada paso).
   - Configuración externalizada, simplicidad proporcional y observabilidad post-despliegue (T+24h).
5. Espera la aprobación explícita del usuario antes de escribir o actualizar `docs/constitucion.md`.

## Restricciones obligatorias

- No modifiques ningún archivo antes de recibir aprobación explícita.
- No elimines ni recortes principios vigentes por conveniencia de una tarea puntual.
- Toda modificación aprobada debe registrar evidencia técnica y actualizar el número de versión en `docs/constitucion.md`.
