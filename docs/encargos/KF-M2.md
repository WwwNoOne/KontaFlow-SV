# KF-M2 · Menores pendientes de KF-25, KF-11 y KF-27

Encargo para el ejecutor (Gemini, `gemini-4-neon-medium`, vía `agy`). Lo invoca el orquestador. Entrega el informe en tu respuesta final, sin editar el tablero.

**Rol:** ejecutor. No decides arquitectura: si algo no encaja, detente y consulta.

> **Estado: hecha, con doble revisión aprobada y verificada (2026-12-08); pendiente de commit.** Dictamen en «KF-M2 · Entrega y revisión» del tablero. La persona responsable pidió cerrar los menores antes de seguir con KF-08.1b. Los pendientes están en las secciones «KF-25.1», «KF-25.2», «KF-11», «KF-27.1» y «KF-27.2 · Entrega y revisión» del [tablero](../ARRANQUE.md).

## Dónde trabajar

En la carpeta de `main`. Anota `git status --short` antes de editar. **No hagas `git merge`, `checkout`, `stash`, commit ni push.** No formatees `hooks.py`.

Lee primero:
- [AGENTS.md](../../AGENTS.md);
- `kontaflow_sv/ingesta/servicio.py`;
- `kontaflow_sv/periodo/servicio.py` y `kontaflow_sv/periodo/reglas.py`;
- `kontaflow_sv/bandeja/servicio.py`, que tiene el orden de bloqueo «períodos por nombre → DTE» y su comentario;
- `tests/test_bandeja_concurrente.py` y `tests/trabajador_bandeja_concurrente.py`.

## Decisiones (no las reabras)

1. **La ingesta bloquea el período**. Es una deuda de KF-25.1 y KF-27.1, y lo más importante de este encargo.
   - Hoy `asignar_periodo_para_dte` decide el período con lecturas sin bloqueo. Un DTE puede entrar en un período que otra petición está cerrando, y quedar fuera de los totales congelados.
   - Tras resolver (y crear si hace falta) el período, la ingesta bloquea su fila con una **lectura bloqueante** (`SELECT … FOR UPDATE`) y vuelve a comprobar el estado con ese dato bloqueado:
     - si sigue admitiendo DTE (Abierto o En revisión), inserta el DTE en él, siempre antes de insertar el DTE: orden período → DTE, el mismo de la bandeja;
     - si ya está Declarado o Cerrado, vuelve a resolver con la regla de KF-25 (el siguiente período que admita DTE, marcado `fuera_de_periodo`), con un máximo de intentos razonable y un error claro en «usted» si se agotan.
   - Respeta la restricción de `obtener_o_crear_periodo`: debe ir antes de cualquier escritura de la transacción.
   - Con `innodb_snapshot_isolation` en ON, un choque puede dar el error 1020. Conviértelo en el mismo mensaje de conflicto que usa la bandeja, para que la subida por lotes lo muestre como rechazado con «Intente de nuevo».
   - **Prueba de concurrencia** con procesos reales (con un trabajador nuevo o ampliando el de la bandeja). Un proceso cierra un período y espera 2 s antes de confirmar; otro ingesta a la vez un DTE de ese mes. Desenlaces válidos:
     - el DTE queda en el período siguiente con `fuera_de_periodo = 1` y **los totales congelados no lo incluyen**;
     - o la ingesta termina en conflicto, sin crear nada.
   - Nunca puede quedar un DTE dentro del período cerrado. Comprueba el estado final en la base. Limpieza confirmada y sin restos.
2. **`_server_messages`.** «Descargar JSON» (`kontaflow_dte_compra.js`) y la exportación del libro (`vista_previa_del_libro_de_compras.js`) pasan hoy la lista sin decodificar a `frappe.msgprint`. Cada elemento es una cadena JSON con su `message`.
   - Crea una función compartida que decodifique cada elemento y muestre su `message`. Puede ir en un archivo de `public/js` incluido con `app_include_js`, o en otra forma razonable que no añada dependencias; explica la elección.
   - Úsala en los dos sitios y en `subir_dte_compra.js` si aplica.
3. **Subida web.** Si falla la lectura de un archivo en el navegador (por ejemplo, se borró tras elegirlo), ese archivo se marca rechazado con «No se pudo leer el archivo desde su equipo.», en lugar del aviso de error del servidor. El resto de la tanda sigue.
4. **Mensajes y registro.**
   - `MENSAJE_CONFLICTO_CONCURRENTE` se define con el texto literal dentro de `_()` en cada uso, o como función que devuelva `_("…")`, para que se extraiga para traducción.
   - En `cambiar_estado_periodo`, si falla el `rollback` al savepoint, regístralo con `frappe.log_error` antes de relanzar la excepción original.
5. **Período.** `company`, `anio` y `mes` de `KontaFlow Periodo` pasan a `set_only_once`; usa una fecha `modified` real, nunca futura. La validación actual del servidor se queda.
6. **DTE.** El campo `tipo_dte` de `KontaFlow DTE Compra` pasa de `Data` a `Select`, con las opciones 03, 05, 06 y 14, para que el filtro sea una lista. Comprueba antes:
   - que los cuatro tipos que acepta la ingesta están en las opciones;
   - que la firma de inmutabilidad no cambia, porque el valor guardado es el mismo;
   - que `migrate` no altera los datos.

   Usa una fecha `modified` real.
7. **Prueba del `commit` tras `log_error`** en `ingesta/lote.py`. `Error Log` vive en SQLite y persiste con o sin ese `commit`. Renombra las pruebas y ajusta su comentario para que digan lo que prueban: que el registro persiste y que la transacción queda limpia. No digas que detectan quitar el `commit`.
8. **Fuera de este encargo:**
   - el saneamiento que Frappe aplica al nombre del proveedor: se acepta y se revisa en KF-09;
   - los textos de Frappe en «tú» (KF-21.3);
   - los mensajes técnicos del parser;
   - las pruebas de traslados cruzados.

## Pruebas

- Unitarias de lo que se pueda aislar:
  - la reasignación cuando el período bloqueado ya no admite DTE;
  - la conversión del 1020;
  - el `log_error` del `rollback` fallido;
  - el JSON del período y del DTE;
  - la función de mensajes, comprobada por texto si no hay entorno JS.
- Integración: la ingesta normal sigue igual (`test_ingesta_dte_compra`, `test_periodo_integracion`, `test_subida_dte_integracion`) y la concurrencia nueva.
- Cada prueba falla solo por su regla. Indica la mutación que detecta.
- Sin `commit` en las pruebas, salvo las de concurrencia, que siguen su patrón con limpieza confirmada. Sin restos en el sitio.
- `ruff` solo sobre tus `.py`; `node --check` a los JS.
- Las unitarias se corren con `/home/miranda/frappe-kf/kf-bench/env/bin/python -m unittest`.

## Verificación del orquestador

- `migrate`, la integración y la concurrencia con `innodb_snapshot_isolation` en ON y en OFF.
- La suite completa y la comprobación de restos.
- El navegador: el filtro de tipo como lista, el error de descarga legible y la subida con un archivo ilegible.

## Informe de entrega

- Archivos tocados.
- Resumen por decisión (1 a 7), con la mutación que detecta cada prueba nueva.
- Salida de pruebas, `ruff` y `node --check`.
- `git status --short` final.
- Dudas.
