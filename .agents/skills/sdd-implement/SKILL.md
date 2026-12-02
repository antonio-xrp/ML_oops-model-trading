---
name: sdd-implement
description: >-
  SDD · Implementa UNA sola tarea (<T#>) de specs/<NNN-nombre>/tasks.md
  siguiendo TDD (tests primero con pytest, luego implementación, luego
  verificación con pytest y ruff) y se detiene al concluirla. Usar cuando el
  usuario invoque /sdd-implement o pida ejecutar una tarea concreta de tasks.md.
argument-hint: "<NNN-nombre> <T#>"
---

# SDD · Implement (Implementación TDD de Una Sola Tarea)

Implementa **SOLO** la tarea `<T#>` de `specs/<NNN-nombre>/tasks.md`, siguiendo `specs/<NNN-nombre>/plan.md`, `specs/<NNN-nombre>/spec.md`, `docs/constitucion.md` y `AGENTS.md`.

## Entradas

- Primer argumento: `<NNN-nombre>` (p. ej. `001-ingesta-validacion-datos`).
- Segundo argumento: `<T#>` (p. ej. `T2`), identificador exacto de la tarea en `specs/<NNN-nombre>/tasks.md`.
- Si falta alguno de los dos argumentos, pídelo al usuario antes de tocar cualquier archivo.

## Compuerta previa obligatoria

Antes de escribir cualquier archivo:
1. Carga primero el skill base `sdd` (`.agents/skills/sdd/SKILL.md`).
2. Lee `docs/constitucion.md`, `AGENTS.md`, `MEMORY.md`, `specs/<NNN-nombre>/spec.md`, `specs/<NNN-nombre>/plan.md` y `specs/<NNN-nombre>/tasks.md`.
3. Verifica que la tarea `<T#>` exista en `tasks.md`, que sus tareas previas dependientes ya estén marcadas `[x]` (si no lo están, avisa antes de continuar) y que no requiere cambios fuera de lo aprobado en `plan.md`.

## Pasos (TDD estricto)

1. **Tests primero (Rojo):** escribe primero los tests correspondientes a `<T#>` en `tests/` (determinísticos y sin conexión a red) y ejecuta `uv run pytest` para **comprobar explícitamente que fallan** por la funcionalidad aún no implementada.
   - *(Excepción controlada: si `<T#>` es una tarea puramente exploratoria en notebook o de cierre documental sin código en `src/`, ejecuta y verifica directamente su criterio objetivo `Hecho cuando:`.)*
2. **Implementación mínima y limpia (Verde):** implementa únicamente el código necesario en los archivos previstos en `plan.md` para esta tarea `<T#>` hasta que los tests pasen (en español, con tipado concreto sin `Any` y respetando `docs/constitucion.md`).
3. **Verificación obligatoria (Principio 7):** ejecuta y muestra al usuario el resultado real de:
   - `uv run pytest -v`
   - `uv run ruff check .`
   - `uv run ruff format --check .`
   Confirma que se cumple literalmente la línea **`Hecho cuando:`** de `<T#>`.
4. **Cierre de la tarea:**
   - Marca únicamente `<T#>` como completada (`- [x]`) en `specs/<NNN-nombre>/tasks.md`.
   - Informa al usuario: archivos creados/modificados, resultados exactos de `pytest`/`ruff`, qué **RF** quedaron cubiertos y si hubo impacto en datos, métricas o artefactos.

## Restricción crítica de parada

**Después de completar `<T#>` y mostrar el resultado, PÁRATE.**
- **NO** empieces la siguiente tarea (`<T#+1>`).
- **NO** refactorices módulos fuera del alcance de `<T#>`.
- Espera confirmación explícita del usuario antes de continuar.
