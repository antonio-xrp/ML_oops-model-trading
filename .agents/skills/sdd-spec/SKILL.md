---
name: sdd-spec
description: >-
  SDD · Entrevista al usuario (preguntas de una en una, máximo 3) y genera
  specs/<NNN-nombre>/spec.md en formato EARS con Estado: borrador (solo QUÉ y
  POR QUÉ, sin código). Usar cuando el usuario invoque /sdd-spec o pida definir
  una nueva especificación funcional.
argument-hint: "<NNN-nombre> <idea inicial>"
---

# SDD · Spec (Entrevista y Generación de Especificación)

Actúa en modo de especificación: **NO escribas código en ningún momento** ni modifiques archivos fuera de `specs/<NNN-nombre>/spec.md` (y solo tras aprobación del resumen).

## Entradas

- Primer argumento: `<NNN-nombre>` → define la carpeta destino `specs/<NNN-nombre>/` (p. ej. `002-features-desacopladas`).
- Resto del texto tras `<NNN-nombre>`: `<idea inicial>` de la funcionalidad.
- Si falta alguno de los dos argumentos, pídelo brevemente antes de iniciar las preguntas.

## Pasos

1. Carga primero el skill base `sdd` (`.agents/skills/sdd/SKILL.md`) para usar su plantilla oficial y reglas EARS.
2. Lee completos `docs/constitucion.md`, `AGENTS.md` y `MEMORY.md`.
3. Haz preguntas de **UNA en UNA** al usuario para eliminar ambigüedades (alcance, casos límite, tratamiento de errores y qué queda fuera de esta versión). **Máximo 3 preguntas.**
4. Antes de crear el archivo, presenta un **resumen breve de los requisitos acordados** y espera aprobación explícita del usuario.
5. Con las respuestas aprobadas, genera `specs/<NNN-nombre>/spec.md` siguiendo exactamente la plantilla del skill `sdd`, con **`Estado: borrador`**, requisitos funcionales (`RF-x`) en **EARS en español** y respetando `docs/constitucion.md`.

## Restricciones obligatorias

- **Solo el QUÉ y el POR QUÉ:** nada de stack, librerías, arquitectura, diseño interno ni nombres de funciones o archivos adicionales.
- **No inventes requisitos ni tomes decisiones por el usuario:** si el usuario pide recomendación, presenta alternativas claras con sus implicaciones y deja que él decida.
- Los requisitos deben ser verificables y contemplar pruebas automatizadas en términos funcionales.
- No escribas código ni modifiques otros archivos del proyecto.
