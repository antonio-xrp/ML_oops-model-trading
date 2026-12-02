---
name: sdd-change
description: >-
  SDD · Gestiona un cambio o nuevo requisito en una spec existente: actualiza
  primero specs/<NNN-nombre>/spec.md en EARS, evalúa impacto en constitución,
  plan.md, tasks.md, configuración y datos/modelos, muestra el diff y espera
  aprobación sin tocar código. Usar cuando el usuario invoque /sdd-change o pida
  modificar/añadir un requisito a una spec existente.
argument-hint: "<NNN-nombre> <descripción del cambio o nuevo requisito>"
---

# SDD · Change (Cambio Controlado de Requisitos)

Un cambio de requisitos entra **primero en la spec**, después en `plan.md` y `tasks.md`, y por último en el código. **NO toques código fuente ni tests.**

## Entradas

- Primer argumento: `<NNN-nombre>` (p. ej. `001-ingesta-validacion-datos`), que resuelve a la carpeta `specs/<NNN-nombre>/`.
- Resto del texto tras `<NNN-nombre>`: `<descripción del cambio o nuevo requisito>`.
- Si falta alguno de los dos argumentos, pídelo brevemente antes de proceder.

## Compuertas previas obligatorias

1. Carga primero el skill base `sdd` (`.agents/skills/sdd/SKILL.md`).
2. Lee `docs/constitucion.md`, `AGENTS.md`, `MEMORY.md` y los archivos existentes en `specs/<NNN-nombre>/` (`spec.md`, y `plan.md` / `tasks.md` si existen).
3. **Chequeo constitucional:** si el cambio solicitado contradice algún principio de `docs/constitucion.md` (p. ej. data leakage, eliminar gaps temporales o fijar umbrales literales), **detente y avisa al usuario** sin modificar nada.
4. **Chequeo de alcance:** si el cambio se aleja del objetivo original de `specs/<NNN-nombre>/` o haría superar las 10 tareas en `tasks.md`, propón crearlo como una nueva spec (`/sdd-spec`) y espera decisión antes de editar.
5. **Ambigüedad crítica:** si falta una decisión clave para redactar el cambio en EARS verificable, haz como máximo **2 preguntas breves (de una en una)** antes de editar `spec.md`.

## Pasos

1. **Actualizar `specs/<NNN-nombre>/spec.md`** (solo QUÉ y POR QUÉ, sin código, stack ni nombres de archivos/funciones):
   - Añadir el nuevo `RF-x` o modificar el `RF` afectado en formato **EARS en español**.
   - Actualizar **Casos límite**, **Fuera de alcance** y **Criterios de finalización** si el cambio los afecta.
   - Si la spec ya estaba `aprobada` o `implementada`, marcar explícitamente el estado en `borrador` hasta nueva aprobación del usuario; si estaba `rechazada`, confirmar primero si el usuario desea reactivarla como `borrador`.
2. **Análisis de impacto (sin modificar todavía `plan.md`, `tasks.md` ni código):**
   - Indicar exactamente qué partes de `plan.md` y qué tareas de `tasks.md` habría que crear, modificar o invalidar después (marcando los `RF` afectados).
   - Señalar si el cambio impacta `config/config.yaml`, `docs/api_contract.md`, requiere exploración previa en `notebooks/`, o exige regenerar datasets (`data/`) o reentrenar modelos (`models/` / MLflow).
   - Recomendar ejecutar `/sdd-clarify <NNN-nombre>` si el cambio introduce casos límite o complejidad relevante.
3. **Mostrar el diff y esperar aprobación:**
   - Ejecuta `git diff specs/<NNN-nombre>/spec.md` (o muestra el diff exacto si el archivo aún no está rastreado en git) y **detente esperando la aprobación explícita del usuario** antes de modificar `plan.md`, `tasks.md`, configuración o código.

## Restricciones obligatorias

- **NO modifiques código, tests, `config/config.yaml`, `plan.md` ni `tasks.md`** durante este comando: únicamente `specs/<NNN-nombre>/spec.md`.
- No inventes requisitos adicionales fuera de lo solicitado por el usuario.
- Respeta estrictamente `docs/constitucion.md` y el límite QUÉ/POR QUÉ en `spec.md`.
