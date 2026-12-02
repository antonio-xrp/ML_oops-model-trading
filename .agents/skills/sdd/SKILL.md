---
name: sdd
description: >-
  Metodología base de Spec-Driven Development (SDD) para mo_trading: flujo de
  fases con aprobación explícita, plantilla de spec.md en formato EARS en
  español, formato de plan.md y tasks.md, y ciclo TDD con pytest y ruff. Cargar
  como referencia base junto a los comandos /sdd-*.
---

# Spec-Driven Development (SDD)

## Flujo

Constitución (`docs/constitucion.md`) → Spec → Clarificación → Plan → Tareas → Implementación → Validación → Cambio.

- Nunca pases a la siguiente fase sin la aprobación explícita del usuario.
- La spec manda: si algo no está en la spec, no se implementa. Si falta una decisión, para y pregunta.
- Un cambio de requisitos se hace primero en la spec, luego en el plan y las tareas, y por último en el código.
- Cada spec vive en su carpeta: `specs/NNN-nombre/` con `spec.md`, `plan.md` y `tasks.md`.
- Cuando la spec involucre datos o decisiones de ML, se valida primero sobre datos reales en un notebook exploratorio (`notebooks/`) antes de promover la lógica a `src/`.
- Al terminar cada fase, actualiza `MEMORY.md`.

## Plantilla de spec (`spec.md`)

```markdown
# Spec NNN — <Nombre>

Estado: borrador | aprobada | rechazada | implementada

## Contexto y objetivo

## Alcance y responsabilidades

## Definiciones (solo si hay términos que puedan interpretarse de varias formas)

## Requisitos funcionales

## Requisitos no funcionales

## Casos límite

## Fuera de alcance

## Criterios de finalización

## Dudas abiertas
- [NECESITA ACLARACIÓN] <duda>
```

La spec describe únicamente el **QUÉ** y el **POR QUÉ**. Nada de stack, arquitectura, librerías ni nombres de archivos o funciones.

## Requisitos en EARS (en español)

- `RF-x`: **CUANDO** `<evento>`, **EL SISTEMA** `<respuesta>`.
- `RF-x`: **SI** `<condición no deseada>`, **ENTONCES EL SISTEMA** `<respuesta>`.
- `RF-x`: **MIENTRAS** `<estado>`, **EL SISTEMA** `<respuesta>`.
- `RF-x`: **EL SISTEMA** `<comportamiento permanente>`.

Cada `RF` debe ser verificable de forma objetiva: nada de "rápido", "intenso" o "bonito" sin un criterio medible.

## Plan (`plan.md`)

- Archivos que se crean o modifican y responsabilidad de cada uno.
- Funciones puras de lógica (determinísticas, sin E/S y con la referencia temporal —p. ej. `referencia_utc`— como parámetro).
- Algoritmo en pseudocódigo.
- Exposición en la interfaz (CLI `mo-trading`, API REST o salida observable, según aplique).
- Decisiones técnicas justificadas con su alternativa descartada.
- Estrategia de tests con `uv run pytest` (sin red) y `uv run ruff`.
- Trazabilidad explícita: indica qué `RF` y qué principios de `docs/constitucion.md` cubre cada parte.

## Tareas (`tasks.md`)

```markdown
- [ ] **Tn. <Descripción>.** RF-x, RF-y
  - Hecho cuando: <comprobación verificable>.
```

Máximo **20–30 min** por tarea, en orden estricto de dependencia. Si salen más de **10 tareas**, para y propón dividir la spec.

## Implementación

Una sola tarea cada vez:
1. Tests primero (en rojo con `uv run pytest`).
2. Código mínimo en `src/` hasta pasarlos (en verde).
3. Validación completa con `uv run pytest -v`, `uv run ruff check .` y `uv run ruff format --check .`.
4. Marcar la tarea como `[x]` en `tasks.md`, reportar los `RF` cubiertos y **parar**.
