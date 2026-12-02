---
name: sdd-tasks
description: >-
  SDD · Divide una spec y su plan técnico (specs/<NNN-nombre>/spec.md y plan.md)
  en tareas pequeñas y verificables (specs/<NNN-nombre>/tasks.md) con checkboxes,
  RF cubiertos y criterio "Hecho cuando:". Usar cuando el usuario invoque
  /sdd-tasks o pida desglosar un plan en tareas ejecutables.
argument-hint: "<NNN-nombre>"
---

# SDD · Tasks (Desglose en Tareas Pequeñas y Verificables)

Actúa en modo de planificación: **NO escribas código** ni modifiques archivos fuera de `specs/<NNN-nombre>/tasks.md`.

## Entradas

- Argumento esperado: `<NNN-nombre>` (p. ej. `001-ingesta-validacion-datos`), que lee `specs/<NNN-nombre>/spec.md` y `specs/<NNN-nombre>/plan.md` para generar `specs/<NNN-nombre>/tasks.md`.
- Si falta el argumento, lista las carpetas disponibles en `specs/` y pregunta cuál desglosar.

## Compuerta previa obligatoria

Antes de generar `tasks.md`, verifica:
1. Que existan tanto `specs/<NNN-nombre>/spec.md` (con estado `Aprobada`) como `specs/<NNN-nombre>/plan.md`. Si falta alguno, **detente y avisa al usuario**.
2. **Límite de tamaño:** intenta que el desglose no supere **10 tareas**. Si el alcance real requiere más de 10 tareas de 20–30 min, **detente y propón al usuario dividir la spec** en specs más pequeñas antes de generar `tasks.md`.

## Pasos

1. Carga primero el skill base `sdd` (`.agents/skills/sdd/SKILL.md`) para seguir su formato.
2. Lee completos `docs/constitucion.md`, `specs/<NNN-nombre>/spec.md` y `specs/<NNN-nombre>/plan.md`.
3. Genera `specs/<NNN-nombre>/tasks.md` cumpliendo todas estas reglas:
   - Tareas pequeñas (**máx. 20–30 min** cada una), ordenadas estrictamente por **dependencia** (incluyendo exploración en notebook primero si el plan la contempla).
   - Usar **checkboxes** (`- [ ]`).
   - Cada tarea debe indicar:
     - **Archivos** involucrados.
     - **RF que cubre** (asegurando que todos los RF de `spec.md` queden cubiertos entre el conjunto de tareas).
     - Una línea **`Hecho cuando:`** objetiva y verificable (en tareas de código/tests debe incluir validación incremental con `uv run pytest` y `uv run ruff check`, conforme al Principio 7 de `docs/constitucion.md`).
   - Incluir una tarea final de verificación integral (`uv run pytest -v`, `uv run ruff check .`, `uv run ruff format --check .` y actualización de `MEMORY.md`).

## Restricciones obligatorias

- No escribas código fuente ni archivos de test en esta etapa.
- No superes las 10 tareas sin proponer primero dividir la spec.
