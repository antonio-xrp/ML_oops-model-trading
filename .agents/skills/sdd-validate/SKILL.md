---
name: sdd-validate
description: >-
  SDD · Valida una spec implementada RF por RF ejecutando pytest, ruff y
  comprobaciones prácticas aplicables (datos/ML, CLI o API), verifica criterios
  de finalización, alcance y constitución, y emite un veredicto (CUMPLIDA / NO
  CUMPLIDA) sin modificar nada. Usar cuando el usuario invoque /sdd-validate o
  pida auditar el cumplimiento final de una spec.
argument-hint: "<NNN-nombre>"
---

# SDD · Validate (Validación Final RF por RF)

Actúa como auditor independiente de aceptación: **NO modifiques código, tests, configuración ni archivos de la spec.** Solo ejecuta verificaciones, reporta evidencia real y emite un veredicto.

## Entradas

- Argumento esperado: `<NNN-nombre>` (p. ej. `001-ingesta-validacion-datos`), que resuelve a `specs/<NNN-nombre>/spec.md`, `plan.md` y `tasks.md`.
- Si falta el argumento, lista las carpetas disponibles en `specs/` y pregunta cuál validar.

## Pasos

1. Carga primero el skill base `sdd` (`.agents/skills/sdd/SKILL.md`).
2. Lee completos `docs/constitucion.md`, `AGENTS.md`, `specs/<NNN-nombre>/spec.md`, `specs/<NNN-nombre>/plan.md` y `specs/<NNN-nombre>/tasks.md`.
3. Ejecuta las verificaciones automatizadas del proyecto:
   - `uv run pytest -v`
   - `uv run ruff check .`
   - `uv run ruff format --check .`
4. Recorre `specs/<NNN-nombre>/spec.md` **RF por RF** y construye una tabla con:
   - `RF`
   - Test(s) exactos en `tests/` que lo cubren
   - Resultado real de ejecución: `PASA`, `FALLA` o `SIN COBERTURA`
5. Para los requisitos o criterios que no queden cubiertos solo con tests unitarios, realiza **únicamente las comprobaciones prácticas que apliquen al alcance de la spec** (siempre sin red ni escritura destructiva):
   - **Datos / ML (si aplica):** verificación en frío sobre el dataset local real (cuando el criterio lo exija) y auditoría de principios críticos de `docs/constitucion.md` (cero data leakage, gaps temporales, baseline/puerta de aceptación).
   - **CLI (si aplica):** comprobar comandos y códigos de salida en `mo-trading` (sin descargas live).
   - **API (si aplica):** validar endpoints y contrato JSON frente a `docs/api_contract.md`.
6. Ejecuta los controles de cierre y cumplimiento:
   - Cada **caso límite** de `spec.md` y cada **criterio de finalización** (`CUMPLE` / `NO CUMPLE`).
   - Todas las tareas de `tasks.md` marcadas `[x]` y ausencia de archivos de test vacíos.
   - **Control de alcance (*scope creep*):** comprobar que no se implementó nada listado en *"Fuera de alcance"* ni se añadieron dependencias no aprobadas.
   - **Control de configuración (Principio 8):** verificar que ningún parámetro, umbral, horizonte o ruta de la spec quedó hardcodeado en `src/` en lugar de leerse desde `config/config.yaml`.
7. Emite un **veredicto final inequívoco**:
   - **`CUMPLIDA`** (si todos los RF, casos límite, criterios de finalización, pruebas y controles de constitución pasan) y propone al usuario autorizar el cierre final (marcar `Estado: implementada` en `spec.md` y actualizar `MEMORY.md`), o
   - **`NO CUMPLIDA`** (listando exactamente qué falla, falta o queda sin cobertura).

## Restricciones obligatorias

- **NO arregles nada todavía:** no edites archivos ni cambies el estado de `spec.md` o `MEMORY.md` hasta recibir autorización explícita del usuario.
- **Sin efectos secundarios:** no descargues datos en vivo del exchange ni sobrescribas `data/`, `models/`, `mlflow.db` o `mlruns/`.
- Nunca marques un RF como `PASA` sin haber ejecutado el test correspondiente durante esta auditoría.
