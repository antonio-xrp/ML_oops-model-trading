---
name: sdd
description: Flujo Spec-Driven Development lean (spec, plan, implement, validate) para diseñar, implementar y auditar features de mo_trading.
argument-hint: "<spec|plan|implement|validate> [NNN-nombre] [bloque/contexto]"
---

# Spec-Driven Development (SDD)

Flujo: `spec → plan → implement → validate`.

## Reglas transversales
- No avances de fase sin aprobación explícita del usuario.
- `specs/NNN-nombre/spec.md` manda; si cambia un requisito, edita `spec.md` primero y muestra el `git diff`. Si falta una decisión o argumento no inferible de `specs/`, pregunta brevemente.
- `docs/constitucion.md` tiene precedencia; cuando una spec involucre datos o ML, valida primero en `notebooks/` antes de promover lógica a `src/`, cerrando cada notebook con una celda final de resumen conciso (resultados verificados, hallazgos clave y veredicto para promover a `src/`).
- Al cambiar de fase o cerrar una spec, actualiza `HANDOFF.md` siguiendo el skill `handoff` (o sugiere `/handoff` en fases de solo lectura). Para consultar el estado actual, lee `HANDOFF.md` y la spec activa.

## Fase solicitada (lee únicamente el archivo correspondiente)
- `spec` → [references/spec.md](references/spec.md)
- `plan` → [references/plan.md](references/plan.md)
- `implement` → [references/implement.md](references/implement.md)
- `validate` → [references/validate.md](references/validate.md)
