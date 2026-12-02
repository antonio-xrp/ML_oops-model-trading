---
name: sdd-status
description: >-
  SDD · Muestra en pocas líneas la fase actual, el progreso de tareas (x de y)
  y el siguiente comando /sdd-* exacto para una spec (o para todas las specs si
  no se indica argumento), sin modificar archivos. Usar cuando el usuario
  invoque /sdd-status o pregunte dónde estamos en una spec.
argument-hint: "[NNN-nombre]"
---

# SDD · Status (Estado Actual y Siguiente Paso)

Actúa en modo de **solo lectura**: **NO modifiques ningún archivo** ni ejecutes procesos que descarguen datos o alteren artefactos.

## Entradas

- Argumento opcional: `<NNN-nombre>` (p. ej. `001-ingesta-validacion-datos`).
- Si no se pasa argumento:
  - Si existe una sola carpeta en `specs/`, repórtala directamente.
  - Si existen varias, muestra un resumen breve de cada una y detalla la spec activa más reciente.
  - Si no existe ninguna spec, indícalo y sugiere `/sdd-spec`.

## Pasos

1. Carga primero el skill base `sdd` (`.agents/skills/sdd/SKILL.md`).
2. Lee `MEMORY.md` y los archivos existentes en `specs/<NNN-nombre>/` (`spec.md`, `plan.md` y `tasks.md`, los que existan).
3. Determina con precisión el estado y el siguiente comando exacto:
   - Sin `spec.md` → fase **Spec** → `/sdd-spec <NNN-nombre> <idea>`
   - `spec.md` en `borrador` o con `[NECESITA ACLARACIÓN]` → fase **Clarificación** → `/sdd-clarify <NNN-nombre>` (o aprobar la spec)
   - `spec.md` aprobada y sin `plan.md` → fase **Plan** → `/sdd-plan <NNN-nombre>`
   - `plan.md` existe y sin `tasks.md` → fase **Tareas** → `/sdd-tasks <NNN-nombre>`
   - `tasks.md` con tareas pendientes `- [ ]` → fase **Implementación** → `/sdd-implement <NNN-nombre> <primera T# pendiente>`
   - Todas las tareas en `[x]` y `spec.md` aún no marcada `implementada` → fase **Validación** → `/sdd-validate <NNN-nombre>`
   - `spec.md` marcada `rechazada` → **Rechazada** → `/sdd-spec` (nueva spec) o `/sdd-change <NNN-nombre> <cambio>` (si se desea replantear)
   - `spec.md` marcada `implementada` → **Cerrada** → `/sdd-spec` (nueva spec) o `/sdd-change <NNN-nombre> <cambio>`
4. Responde en **pocas líneas** con exactamente estos 3 puntos:
   1. **Fase SDD y estado:** fase actual, estado de `spec.md` y si hay dudas abiertas o nota relevante en `MEMORY.md`.
   2. **Progreso de tareas:** hechas vs. total (`x de y`) y listado breve de la siguiente tarea pendiente (si existe `tasks.md`).
   3. **Siguiente paso exacto:** el comando `/sdd-*` listo para ejecutar.

## Restricciones obligatorias

- No modifiques ningún archivo ni ejecutes tests pesados o descargas.
- Mantén la respuesta muy breve y directa (orientada a retomar trabajo en segundos).
