---
name: sdd-clarify
description: >-
  SDD · Revisa una especificación (specs/<NNN-nombre>/spec.md) como un QA
  profesional para detectar ambigüedades, contradicciones, casos límite y
  conflictos con docs/constitucion.md. Usar cuando el usuario invoque
  /sdd-clarify o pida auditar una spec antes de planificar o implementar.
argument-hint: "<NNN-nombre>"
---

# SDD · Clarify (Auditoría QA de Especificación)

Actúa en modo de solo análisis (equivalente a planificación): **no escribas código ni modifiques archivos**.

## Entradas

- Argumento esperado: identificador de la especificación `<NNN-nombre>` (p. ej. `001-ingesta-validacion-datos`), que resuelve a `specs/<NNN-nombre>/spec.md`.
- Si el usuario no pasa el argumento, lista las carpetas disponibles en `specs/` y pregunta cuál desea auditar (o usa la única existente si solo hay una, confirmándolo).

## Pasos

1. Carga primero el skill base `sdd` (`.agents/skills/sdd/SKILL.md`) para respetar las convenciones SDD del proyecto.
2. Lee completos `specs/<NNN-nombre>/spec.md` y `docs/constitucion.md`.
3. Audita la especificación como un QA muy profesional y reporta únicamente hallazgos en **lista numerada** bajo estas 4 categorías exactas:
   1. **Ambigüedades restantes** (requisitos que no se pueden verificar de forma objetiva).
   2. **Contradicciones entre requisitos**.
   3. **Casos límite no cubiertos**.
   4. **Conflictos con `docs/constitucion.md`**.

## Restricciones obligatorias

- **Solo detecta: no propongas soluciones todavía.**
- No escribas código ni edites `spec.md` ni ningún otro archivo del repositorio.
- Cita el RF, sección o principio de la constitución correspondiente en cada hallazgo para facilitar su revisión posterior punto por punto.
