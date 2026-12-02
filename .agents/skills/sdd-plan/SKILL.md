---
name: sdd-plan
description: >-
  SDD · Genera el plan técnico (specs/<NNN-nombre>/plan.md) de una spec aprobada
  sin escribir código, cubriendo archivos, funciones puras, pseudocódigo,
  decisiones técnicas justificadas y estrategia de tests con pytest. Usar cuando
  el usuario invoque /sdd-plan o pida diseñar el plan técnico de una spec.
argument-hint: "<NNN-nombre>"
---

# SDD · Plan (Plan Técnico desde Especificación Aprobada)

Actúa en modo de diseño técnico: **NO escribas código** ni modifiques archivos fuera de `specs/<NNN-nombre>/plan.md`.

## Entradas

- Argumento esperado: `<NNN-nombre>` (p. ej. `001-ingesta-validacion-datos`), que resuelve a `specs/<NNN-nombre>/spec.md` y genera `specs/<NNN-nombre>/plan.md`.
- Si falta el argumento, lista las carpetas disponibles en `specs/` y pregunta cuál planificar.

## Compuerta previa obligatoria

Antes de generar `plan.md`, verifica `specs/<NNN-nombre>/spec.md`:
- **Si la spec NO tiene estado `Aprobada` o todavía contiene dudas abiertas (`[NECESITA ACLARACIÓN]`), DETENTE y avisa al usuario sin crear `plan.md`.**

## Pasos

1. Carga primero el skill base `sdd` (`.agents/skills/sdd/SKILL.md`) para seguir las convenciones del proyecto.
2. Lee completos `docs/constitucion.md`, `AGENTS.md`, `MEMORY.md` y `specs/<NNN-nombre>/spec.md` (además de los módulos existentes del repositorio relevantes al alcance).
3. Comprueba la compuerta previa obligatoria (spec aprobada y sin dudas abiertas).
4. Genera `specs/<NNN-nombre>/plan.md` incluyendo:
   - **Archivos que se crean o modifican** y la responsabilidad concreta de cada uno (incluyendo notebook exploratorio previo si la spec involucra datos o ML).
   - **Funciones puras de lógica** (determinísticas, sin E/S ni red, recibiendo la referencia temporal —p. ej. `referencia_utc` / fecha actual— como parámetro inyectable).
   - **Flujo / algoritmo en pseudocódigo** (sin escribir código fuente definitivo).
   - **Exposición en la interfaz** que corresponda al proyecto (CLI `mo-trading`, contrato de API REST o salida observable para el operador).
   - **Decisiones técnicas justificadas**, indicando explícitamente la **alternativa descartada** y el motivo.
   - **Estrategia de tests con `uv run pytest`** (y `uv run ruff check`), 100% determinísticos y sin dependencia de red.
   - **Matriz de trazabilidad:** marca explícitamente qué **RF** y qué principios de `docs/constitucion.md` cubre cada componente y cada prueba.

## Restricciones obligatorias

- No escribas código fuente ni crees archivos de implementación o tests.
- Todo el diseño debe respetar `docs/constitucion.md` y cubrir el 100% de los `RF` y casos límite de `spec.md`.
- No añadas dependencias ni cambies esquemas sin justificarlo según el principio de simplicidad proporcional.
