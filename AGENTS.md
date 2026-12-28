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

## Equipo y modelos (actualizado el 2026-12-28)

Desde el 2026-11-30 **Gemini sustituye a Codex como ejecutor**. Se invoca con el CLI de Antigravity, `agy` (`~/.local/bin/agy`). El 2026-12-28 la persona responsable fijó los dos revisores actuales y asignó a Opus 5.6 lo grave o complejo, tras probarlos en KF-29.2.

| Rol | Agente | Modelo | Esfuerzo | Cómo se invoca |
|---|---|---|---|---|
| Orquestador / Planificador | Claude Code | Opus 5.6 | — | Sesión principal |
| Ejecutor (Builder) | Gemini (Antigravity CLI) | `gemini-4-neon-medium` | medium | `agy -p` en modo `accept-edits` (ver abajo) |
| Ejecutor de lo grave o complejo | Claude Code (`Agent`) | Opus 5.6 | high | Subagente con `model: "opus"` y `effort: "high"` |
| Revisor 1 (solo lectura) | Gemini Helium (Antigravity CLI) | `gemini-helium-high` | high | `agy -p` en modo `plan`, que no escribe en el workspace |
| Revisor 2 (solo lectura) | GPT Astra (Codex CLI) | `gpt-6.3-astra` | low | `codex exec` con `--sandbox read-only` |
| Revisor de respaldo | `sonnet-reviewer` | Sonnet 5.5 | low | Subagente nativo, solo si falta uno de los dos |
| Ejecutor de respaldo | `sonnet-implementer` | Sonnet 5.5 | medium | Subagente nativo, solo si Gemini no está disponible |

**Ejecutor (implementación):**
```bash
agy -p "<prompt de ejecución>" --model gemini-4-neon-medium --mode accept-edits
```

**Fallos graves y funciones complejas:** el Orquestador los asigna a Opus 5.6 en alto con la herramienta `Agent` (`model: "opus"`, `effort: "high"`). Decide la gravedad después de comprobar el hallazgo en el código, no por la etiqueta del revisor. No hace commit y su trabajo pasa por la misma doble revisión.

**Revisor 1 (auditoría):**
```bash
agy -p "<prompt de revisión>" --model gemini-helium-high --mode plan --settings <permisos.json> < /dev/null
```
Prohíbele en el prompt **todo comando de terminal** (también `git`, `grep` y `ls`) y nómbrale los archivos que debe leer. Si intenta uno sin permiso, la sesión termina sin informe y aun así sale con código 0. Para leer Frappe necesita la regla `read_file(/home/miranda/frappe-kf)`.

**Revisor 2 (auditoría):**
```bash
codex exec -m gpt-6.3-astra -c model_reasoning_effort='"low"' --sandbox read-only --color never -o <informe.md> - < <prompt.md>
```
Permítele en el prompt los comandos de lectura (`cat`, `sed -n`, `rg`, `git diff`, `git show`): sin ellos no puede leer el código y responde «CAMBIOS» sin haber revisado. Suele exagerar la gravedad.

Ejecuta `agy` desde la raíz del repositorio. **En modo no interactivo (`-p`) `agy` deniega todo comando sin regla de permiso, y una sola denegación corta la sesión**. Pásale una lista de permitidos con `--settings <archivo.json>` (`{"permissions":{"allow":["command(git status)","command(bench)",...]}}`), pon `~/frappe-kf/tools/venv/bin` en el `PATH`, exporta `KF_ESQUEMA_CCF_V3` y `KF_ESQUEMAS_ZIP` antes de lanzarlo, y en el prompt exígele un comando simple por llamada (sin `&&`, `;`, `|` ni redirecciones) y que fije el directorio de trabajo desde la herramienta. Pasa el prompt desde un archivo con heredoc entre comillas (`<<'EOF'`) para que la shell no ejecute los backticks. Los comandos de terminal de `agy` corren en su sandbox (`CASCADE_COMMANDS_AUTO_EXECUTION_PROCEED_IN_SANDBOX`). El sandbox de `agy` **no alcanza MariaDB** (127.0.0.1:3307): el ejecutor corre las pruebas unitarias y el Orquestador corre `bench migrate` y la integración.

**Doble revisión:** toda tarea pasa por los dos revisores (Helium y Astra) de forma independiente. El Orquestador comprueba que cada informe exista y cite código, contrasta ambos, verifica cada hallazgo contra el código y decide. En la suite completa revisa también el total de pruebas y las omitidas: un resultado en verde puede esconder una clase entera omitida.

**Configuración anterior:** revisores `sonnet-reviewer` y `gemini-4-neon-low` (hasta el 2026-12-28); con Codex, ejecutor `codex exec -m gpt-6.2-sol -c model_reasoning_effort='"medium"' --sandbox workspace-write --color never "<prompt>"`; revisor 2 el mismo modelo con esfuerzo `low` y `--sandbox read-only`. El puente Codex de gossipcat (`codexCli`) está fijado a `gpt-6.1-sol` y no sirve para esto.
