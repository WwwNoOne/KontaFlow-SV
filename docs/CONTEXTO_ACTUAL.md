# Contexto actual de KontaFlow SV

Actualizado el 30 de noviembre de 2026, al cierre de la sesión. Punto de entrada para una sesión nueva o para retomar después de una compactación.

## Dónde continuar

- `main` está publicado en `origin/main` y contiene la app completa hasta **KF-03-1** (commit `4c74361` y el commit de documentación que lo sigue). El bench carga la app desde la carpeta de `main`. Consulta el [tablero](ARRANQUE.md) antes de ejecutar pruebas. **No ejecutes dos suites a la vez** sobre `kf.localhost`: comprueba antes con `ps -eo pid,args | grep bench_helper`.
- **Cerradas el 2026-11-30:** KF-05-4 (`7b1abb5`), KF-07 (`2c43d75`), KF-05-5 descuentos globales del CCF (`41a35f1`), recorrido en Desk del 14, KF-07-1 formulario (`5cfe791`), KF-07-2 advertencias del 14 (`24ad35c`) y KF-03-1 sobre `dteJson` (`4c74361`). Las cinco deudas de KF-07 están resueltas (1, 4 y 5 cerradas; 2 y 3 en KF-07-2).
- **Siguiente etapa (decidida el 2026-11-30): preparar la base para la IA.** La producción irá en un **VPS**, así que toda la configuración SV se hace como código en la app. Los PDF y fotos los convertirá en JSON **Oculus v2** (proyecto aparte), fuera del ERP. Tareas KF-08.1 a KF-16 en el [tablero](ARRANQUE.md), sección «Hoja de ruta hacia la integración de IA», con sus dependencias y las dudas abiertas. **KF-08.1 (catálogos de Hacienda) hecha el 2026-11-30** (`6a2630a`), con pendientes menores en el tablero; siguiente: **KF-08.2** (campos fiscales en Company, Supplier y Customer, con la decisión de compartir o no los proveedores entre empresas). La integración de IA y las revisiones las explicará la persona responsable cuando la base esté lista. Decisiones de arquitectura en la sección 9 de [Project_Context.md](Project_Context.md).
- **KF-08.2 hecha el 2026-12-01** (`fb43b0b`): campos fiscales SV en Company, Supplier y Customer; proveedores compartidos entre empresas. Siguiente: KF-08.3 y KF-08.4 esperan al auditor (cuestionario fuera del repo, en `KF_Workspace/auditor/`). Hay un sitio local `demo.localhost` con datos ficticios para presentaciones. El proveedor del VPS sigue en decisión.
- Pendiente menor: abrir en una hoja de cálculo los XLSX de prueba de KF-05-4 y KF-07 para ver la fórmula de estado del pie («Cuadra…»); no hay LibreOffice en el equipo.
- Observaciones sin tarea (en el tablero): los campos `Currency` no indican moneda y el sitio de desarrollo muestra `₹` porque no pasó por el asistente; si un usuario personaliza las columnas de la tabla de ítems, Frappe respeta su selección (KF-07-1).
- Los encargos están en [`docs/encargos/`](encargos/); el estado y los dictámenes, en el [tablero](ARRANQUE.md). La [visión original](Project_Context.md) y el [historial de entregas](HISTORIAL_KF01_KF03.md) quedan como referencia.

## Equipo

Desde el 2026-11-30 **Gemini sustituye a Codex** (sin créditos). Claude (Opus 5.5) planifica y delega; el ejecutor es Gemini `gemini-4-neon-medium` con `agy -p --mode accept-edits`; revisan Sonnet (`sonnet-reviewer`, low) y Gemini `gemini-4-neon-low` con `--mode plan`. Detalles y trampas de `agy` (lista de permisos con `--settings`, un comando simple por llamada, `read_file(/home/miranda/frappe-kf)` para leer Frappe, el sandbox no alcanza MariaDB salvo por `python3`) en la tabla «Equipo y modelos» de [AGENTS.md](../AGENTS.md).

## Qué existe

- App Frappe `kontaflow_sv` sobre ERPNext. Punto de entrada: POST `kontaflow_sv.api.ingestar_dte_compra(company, dte_json)`. El parser (`kontaflow_sv/ingesta/dte_compra.py`) admite **CCF 03 v3 y v4, NC 05 v4, ND 06 v4 y sujeto excluido 14 v2**, también envueltos en un sobre `{"dteJson": {...}}`. Los catálogos de Hacienda (CAT-002, 012, 013, 014, 015, 019, 022) viven en `KontaFlow Catalogo Hacienda` y se sincronizan desde `kontaflow_sv/catalogos/hacienda.json` al instalar y en cada `migrate`. Los CCF v1 y v2 ya no circulan (decisión de la persona responsable). Cada documento queda como `KontaFlow DTE Compra` en **Borrador**, con ítems, tributos, documentos relacionados y advertencias.
- La ingesta verifica la empresa (receptor; en el 14, el emisor), conserva el JSON recibido y su SHA-256 y respeta la identidad `(empresa, codigoGeneracion)`: reintento idéntico → mismo borrador; contenido o versión distintos → conflicto, se conserva el primero. Se normaliza: `emisor_*` es siempre el proveedor y `receptor_*` la empresa.
- **No se valida contra el esquema oficial completo** al ingerir (deuda 1 de KF-07, cerrada): los 69 CCF v3 reales fallan la copia pública del esquema v3 por los municipios de la reforma de 2024, propiedades del sobre de transmisión y casos sueltos, y hay que seguir aceptando a emisores con sistemas antiguos. El parser valida y cuadra lo que consume el libro; los cuadres que fallan en documentos reales son advertencias. Con el código actual **acepta los 69 CCF reales de la muestra**.
- **Vista previa** del Libro de Compras en Desk (reporte) y **exportación a XLSX** sobre la plantilla `LibroCompras` A:AE, con signos por tipo (05 negativo), gravadas y exentas **netas de descuento global** (KF-05-5), sujeto excluido en Q con retención de renta en AB, fila de control en el pie y permisos por empresa.
- Última suite completa: **163 unitarias y 133 de integración en verde**, con `KF_ESQUEMA_CCF_V3` y `KF_ESQUEMAS_ZIP`.

## Entorno y límites

- Sitio de desarrollo: `kf.localhost` en `~/frappe-kf/kf-bench`; `bench` está en `~/frappe-kf/tools/venv/bin` (no en el PATH). MariaDB (puerto 3307) y Valkey no arrancan solos: `~/frappe-kf/tools/arrancar-servicios.sh`, en segundo plano porque no devuelve el control. Sigue la [guía local](DESARROLLO_LOCAL.md) para la suite y los recorridos en Desk.
- Recorridos en Desk: `playwright-core` en caché de npx con el Chromium de `~/.cache/ms-playwright`; inicio de sesión por `/api/method/login`; `is_setup_complete=1` solo durante la prueba y devuelto a 0; datos ficticios con `FixturesDePrueba` y limpieza al terminar.
- `KF_Workspace/esquemas/` contiene las referencias de Hacienda (ZIP oficial, catálogos con CAT-013 actualizado y la copia pública de v3). `KF_Workspace/muestra/` contiene documentos reales para verificación local: no los uses en pruebas versionadas ni los publiques.
- Revisa `git status --short --branch --untracked-files=all` al retomar. Los commits y pushes requieren autorización de la persona responsable, según [AGENTS.md](../AGENTS.md).
