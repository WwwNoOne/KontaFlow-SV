# KF-M4 · Hallazgos del alta de empresa en `demo.localhost`

Encargo para el ejecutor (Gemini, `gemini-4-neon-medium`, vía `agy`). Lo invoca el orquestador. Entrega el informe en tu respuesta final, sin editar el tablero.

**Rol:** ejecutor. No decides arquitectura: si algo no encaja, detente y consulta.

> **Estado: en curso (2026-12-16).** El 2026-12-16 se dieron de alta tres empresas ficticias en `demo.localhost` desde la página «Alta de empresa SV», recorrida en el navegador. Salieron tres hallazgos, anotados en el punto 1 de «Pendiente» del [tablero](../ARRANQUE.md). La persona responsable pidió resolverlos en un encargo antes de mostrar la demo al auditor. Los puntos A y B son tuyos. El C es del orquestador: entorno y documentación, sin código de la app.

## Dónde trabajar

En la carpeta de `main` (base `18adfa7`). Anota `git status --short` antes de editar. **No hagas `git merge`, `checkout`, `stash`, commit ni push.** No formatees `hooks.py`. No lances subagentes.

**Comandos.** Los únicos comandos de shell permitidos son:
- `git status`, `git diff` y `git log`;
- `ruff check` y `ruff format` sobre archivos concretos;
- `node --check`;
- `/home/miranda/frappe-kf/kf-bench/env/bin/python -m unittest <módulo>`.

Ejecuta uno por llamada, sin `&&`, `|`, `;` ni redirecciones. Para leer, listar o buscar usa solo tus herramientas de lectura; nunca `ls`, `cat`, `grep`, `find` ni `python3`. Cualquier otro comando se deniega y la sesión termina sin cambios. El sandbox no alcanza MariaDB: la integración la corre el orquestador.

Lee primero [AGENTS.md](../../AGENTS.md), el encargo [KF-08.6](KF-08.6.md) (punto 6, propuesta automática) y `kontaflow_sv/configuracion/cuentas_enlace.py` completo.

## Decisiones (no las reabras)

### A. Propuesta automática de los papeles del 1 % (paso 3, cuentas de enlace)

**Problema.** `proponer_cuentas_enlace` no tiene regla para «IVA percibido (1 %)», «IVA retenido a favor (1 %)» ni «Retención de IVA 1 % por pagar». KF-08.6 nunca las definió: fue una omisión, no una decisión. Si el contador no las asigna a mano, el paso 6 omite las plantillas de percepción y retención, y solo lo avisa con una advertencia. Con los catálogos de la demo, las cuentas `IVA PERCIBIDO` e `IVA RETENIDO` (Activo) y `RETENCION IVA 1% A TERCEROS POR PAGAR` (Pasivo) quedaron sin proponer.

1. **Tres reglas nuevas** en `proponer_cuentas_enlace`, con el mismo estilo que las demás: candidatos filtrados, `_empaquetar_propuesta` y un motivo legible.
   - **`iva_percibido`:** cuentas de detalle de Activo cuyo nombre contenga «PERCIBIDO», «PERCIBIDA» o «PERCEPCION». La cuenta o su madre directa deben tener la palabra IVA (`_tiene_iva_propio_o_madre`). Se excluyen las que contengan «POR PAGAR».
   - **`iva_retenido`** (a favor): cuentas de detalle de Activo cuyo nombre contenga «RETENIDO», «RETENIDA» o «RETENCION». También con IVA propio o de la madre directa. Se excluyen las que contengan «RENTA», «POR PAGAR» o «TERCEROS».
   - **`retencion_iva_por_pagar`:** cuentas de detalle de Pasivo cuyo nombre contenga «RETENCION», «RETENIDO» o «RETENIDA». También con IVA propio o de la madre directa. Se excluyen las que contengan «RENTA».
2. Las tres siguen la regla general: **con más de un candidato no se propone ninguno** y se devuelven los candidatos.
3. Las reglas existentes no cambian.
   - Comprueba con pruebas que «IVA crédito fiscal», «IVA débito» (las dos), «IVA por pagar» y «Retención de renta por pagar» siguen proponiendo lo mismo en los catálogos de prueba actuales.
   - Las exclusiones `_EXCLUSIONES_*` ya apartan «RETEN» y «PERCIB» de los papeles de IVA débito: no las toques.
4. Actualiza la lista de reglas del docstring o del comentario de la función, si existe, y el comentario «Resto de papeles (sin regla automática…)» para que siga siendo cierto.

### B. Ficha del paso 1 con descripciones del catálogo (página «Alta de empresa SV»)

**Problema.** `renderizar_paso_empresa` en `kontaflow_sv/kontaflow_sv/page/alta_empresa_sv/alta_empresa_sv.js` muestra los nombres internos del catálogo de Hacienda (`CAT-022-36`, `CAT-019-47300`, `CAT-012-06`, `CAT-013-06-23`, `CAT-008-06-14`) en lugar de su significado.

5. En la ficha, los cinco campos enlazados a `KontaFlow Catalogo Hacienda` (`kf_tipo_documento`, `kf_actividad_economica`, `kf_departamento`, `kf_municipio` y `kf_distrito`) se muestran como **«código · descripción»**, p. ej. «47300 · Venta de combustibles, lubricantes y otros (gasolineras)» o «36 · NIT».
   - Lee códigos y descripciones con **una sola** llamada (`frappe.db.get_list` del DocType con `name in [...]`, campos `name`, `codigo` y `descripcion`), después de leer la empresa.
   - Si esa lectura falla, o falta un registro, muestra el valor guardado tal cual. La ficha no debe dejar de pintarse.
   - Todo valor que se pinte pasa por `escapar`, como hoy.
   - Vacío sigue siendo «—».
6. No cambies el diálogo «Nueva empresa» ni los demás pasos.

## Pruebas

- **A** (unitarias puras, en `kontaflow_sv/tests/test_cuentas_enlace.py`, clase `TestPropuestaCuentasEnlace`):
  - un catálogo con `IVA PERCIBIDO` e `IVA RETENIDO` bajo `IMPUESTOS POR RECUPERAR` (Activo), y `RETENCION IVA 1% A TERCEROS POR PAGAR` y `RETENCION DE RENTA POR PAGAR` (Pasivo): propone las tres cuentas en su papel y la de renta solo en «Retención de renta por pagar»;
  - IVA heredado de la madre: `PERCIBIDO` bajo un grupo `IVA ...` se propone, y bajo un grupo sin IVA no;
  - dos cuentas de percibido dan candidatos sin propuesta;
  - casos negativos, cada uno por **un solo** motivo:
    - `RETENCION DE RENTA` en Activo no es `iva_retenido`;
    - `IVA PERCIBIDO POR PAGAR` en Activo no es `iva_percibido`;
    - `IVA RETENIDO A TERCEROS` en Activo no es `iva_retenido`;
    - una cuenta de grupo nunca se propone;
  - las propuestas de los demás papeles no cambian en `test_propuesta_catalogo_formato_a_ficticio`. Si esa prueba ya tenía cuentas de percibido o retenido, ajusta solo la expectativa de los tres papeles nuevos y explícalo en el informe.
- **B:** `node --check` sobre el JS. El orquestador lo prueba en el navegador.
- Cada prueba nueva indica en su docstring la mutación que la detecta. Las pruebas comprueban la cuenta propuesta o los candidatos, no solo que haya algo.
- Herramientas:
  - `ruff check` y `ruff format` solo sobre tus `.py`, nunca sobre `hooks.py`;
  - las unitarias con `/home/miranda/frappe-kf/kf-bench/env/bin/python -m unittest kontaflow_sv.tests.test_cuentas_enlace`.

### C. Cola de trabajos en segundo plano (a cargo del orquestador; no es tuyo)

Al importar el catálogo se borran unas 200 cuentas que ERPNext crea por defecto, y Frappe encola un `delete_dynamic_links` por cada documento borrado (`frappe/model/delete_doc.py`). La cola `default` es compartida por todos los sitios del bench y tiene un límite (500 más 50 por sitio). Con `bench serve` no hay worker que la procese, así que la tercera alta seguida falla con «Demasiados trabajos en segundo plano en cola». En producción (VPS, KF-15) habrá workers; no se cambia el código. El orquestador:
- documenta en `docs/DESARROLLO_LOCAL.md` cómo arrancar un worker junto a `bench serve` y cómo revisar la cola;
- actualiza el guion de la demo (fuera del repo) para levantar el worker antes de presentar;
- procesa los trabajos acumulados de `kf.localhost`, salvo los `create_contact` de usuarios de prueba, que se descartan.

## Fuera de este encargo

- Enlazar desde el paso 6 al paso 3 cuando se omite una plantilla.
- Mostrar descripciones en otros formularios (Company, Supplier, Customer): ya usan `show_title_field_in_link`.
- Cambiar los textos «Asset», «Liability»… del mapa de clases (KF-21.3).

## Verificación del orquestador

- Suite completa y comprobación de restos.
- Mutaciones:
  - quitar la exclusión «RENTA» de `retencion_iva_por_pagar`;
  - quitar la exigencia de IVA en `iva_percibido`;
  - proponer con dos candidatos.
- Propuesta con los tres catálogos ficticios de `KF_Workspace/demo/`, que debe proponer solas las cuentas del 1 %.
- Navegador: la ficha del paso 1 de las tres empresas de `demo.localhost`.

## Informe de entrega

- Archivos tocados.
- Resumen por punto (1 a 6), con la mutación que detecta cada prueba nueva.
- Salida de las unitarias, `ruff` y `node --check`.
- `git status --short` final.
- Dudas.
