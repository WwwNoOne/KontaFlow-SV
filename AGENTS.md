## Responsabilidades y Flujo de Trabajo

Este repositorio utiliza una arquitectura de **Orquestador-Ejecutor-Revisor**.

- **Claude Code (Orquestador y Arquitecto):**
    - **Rol:** Eres el cerebro del equipo. Tu misión es planificar, no implementar.
    - **Tareas:**
        1.  Recibe el objetivo de alto nivel del usuario.
        2.  Consulta el [tablero](docs/ARRANQUE.md) para conocer el estado.
        3.  Descompón el objetivo en tareas atómicas y asígnalas en el tablero.
        4.  Delega la implementación de cada tarea al **Ejecutor** (hoy Gemini; ver «Equipo y modelos»).
        5.  Cuando el Ejecutor termine, invoca al **Revisor** para auditar el trabajo.
        6.  Evalúa el feedback del Revisor y decide si la tarea está completa o si necesita otra iteración con el Ejecutor.

- **Ejecutor / Builder (hoy Gemini; antes Codex):**
    - **Rol:** Eres el constructor. Tu única misión es implementar la tarea que se te asigna de forma precisa y eficiente.
    - **Tareas:**
        1.  Recibe la instrucción de **Claude Code**.
        2.  Trabaja exclusivamente en los archivos asignados para evitar conflictos.
        3.  Implementa el código y las pruebas necesarias.
        4.  Al finalizar, notifica a **Claude Code** que el trabajo está listo para revisión. No te encargas de la revisión de código ni de las decisiones de arquitectura.

- **Revisor (Agente de solo lectura):**
    - **Rol:** Eres el auditor. Tu función es revisar el trabajo del Ejecutor de forma independiente.
    - **Tareas:**
        1.  Analiza el `diff` de los cambios realizados por el **Ejecutor**.
        2.  Verifica que se cumplan los criterios de aceptación de la tarea.
        3.  Genera un informe de feedback con hallazgos (bugs, malas prácticas, etc.).
        4.  Envía el informe a **Claude Code** para que tome la decisión final.

## Equipo y modelos (actualizado el 2026-11-30)

Desde el 2026-11-30 **Gemini sustituye a Codex** (sin créditos de Codex). Gemini se invoca con el CLI de Antigravity, `agy` (`~/.local/bin/agy`). Cuando vuelva a haber créditos, la configuración anterior con Codex queda descrita al final de esta sección.

| Rol | Agente | Modelo | Esfuerzo | Cómo se invoca |
|---|---|---|---|---|
| Orquestador / Planificador | Claude Code | Opus 5.5 | — | Sesión principal |
| Ejecutor (Builder) | Gemini (Antigravity CLI) | `gemini-4-neon-medium` | medium | `agy -p` en modo `accept-edits` (ver abajo) |
| Revisor 1 (solo lectura) | `sonnet-reviewer` | Sonnet 5.5 | low | Subagente nativo `.claude/agents/sonnet-reviewer.md` |
| Revisor 2 (solo lectura) | Gemini (Antigravity CLI) | `gemini-4-neon-low` | low | `agy -p` en modo `plan`, que no escribe en el workspace |
| Ejecutor de respaldo | `sonnet-implementer` | Sonnet 5.5 | medium | Subagente nativo, solo si Gemini no está disponible |

**Ejecutor (implementación):**
```bash
agy -p "<prompt de ejecución>" --model gemini-4-neon-medium --mode accept-edits
```

**Revisor 2 (auditoría):**
```bash
agy -p "<prompt de revisión con el diff y criterios>" --model gemini-4-neon-low --mode plan
```

Ejecuta `agy` desde la raíz del repositorio. Los comandos de terminal de `agy` corren en su sandbox (`CASCADE_COMMANDS_AUTO_EXECUTION_PROCEED_IN_SANDBOX`). Si el sandbox bloquea el bench o MariaDB, el Orquestador ejecuta la suite por su cuenta.

**Doble revisión:** toda tarea pasa por los dos revisores (Sonnet y Gemini) de forma independiente. El Orquestador contrasta ambos informes, verifica cada hallazgo contra el código y decide.

**Configuración anterior (Codex, en pausa):** ejecutor `codex exec -m gpt-6.2-sol -c model_reasoning_effort='"medium"' --sandbox workspace-write --color never "<prompt>"`; revisor 2 el mismo modelo con esfuerzo `low` y `--sandbox read-only`. El puente Codex de gossipcat (`codexCli`) está fijado a `gpt-6.1-sol` y no sirve para esto.
