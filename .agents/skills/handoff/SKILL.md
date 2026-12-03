---
name: handoff
description: Genera o actualiza HANDOFF.md con objetivo, decisiones verificadas, rutas activas y siguiente paso para abrir una sesión limpia.
---

# Handoff de Sesión (`HANDOFF.md`)

Escribe `HANDOFF.md` en la raíz del proyecto (breve, máx. ~45 líneas) para retomar el trabajo en una sesión nueva sin compactar.

## Pasos

1. Verifica contra archivos primarios (p. ej. `specs/*/tasks.md`, `git status --short` y el `HANDOFF.md` previo si existe) qué está realmente hecho y qué rutas están activas.
2. Escribe `HANDOFF.md` reemplazando información vencida con estas secciones:
   - **Objetivo activo:** fase, spec o meta en curso.
   - **Estado verificado (fecha):** hitos cerrados, métricas/tests confirmados y hallazgos clave.
   - **Decisiones vigentes:** solo decisiones y deudas que condicionan lo siguiente.
   - **Archivos activos (rutas exactas):** archivos clave para la próxima sesión.
   - **Próximo paso exacto:** acción o comando inmediato al retomar.
3. No incluyas secretos, credenciales ni bloques largos de código.
4. Al terminar, indica el mensaje exacto para pegar en la nueva sesión (p. ej. `Lee HANDOFF.md y continúa con el próximo paso.`). Si surge una línea de trabajo independiente a mitad de sesión, sugiere bifurcarla en una sesión separada en lugar de mezclarla o compactar.
