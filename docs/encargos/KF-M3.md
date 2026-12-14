# KF-M3 · Menores pendientes de KF-09 a KF-10.3, KF-05-6 y KF-04.4.1

Encargo para el ejecutor (Gemini, `gemini-4-neon-medium`, vía `agy`). Lo invoca el orquestador. Entrega el informe en tu respuesta final, sin editar el tablero.

**Rol:** ejecutor. No decides arquitectura: si algo no encaja, detente y consulta.

> **Estado: en curso (2026-12-14).** La persona responsable decidió cerrar los menores en un encargo intermedio **antes** de KF-04.4.2. Los pendientes salen de las secciones «Entrega y revisión» del [tablero](../ARRANQUE.md): KF-09, KF-10.1, KF-10.2, KF-10.3, KF-05-6.1, KF-05-6.2 y KF-04.4.1. Lo que allí está marcado como decidido («se deja así»), o asignado a KF-29 o KF-15, **no** entra.

## Dónde trabajar

En la carpeta de `main` (base `4a732db`). Anota `git status --short` antes de editar. **No hagas `git merge`, `checkout`, `stash`, commit ni push.** No formatees `hooks.py`. No lances subagentes.

**Comandos.** Los únicos comandos de shell permitidos son:
- `git status`, `git diff` y `git log`;
- `ruff check` y `ruff format` sobre archivos concretos;
- `node --check`;
- `/home/miranda/frappe-kf/kf-bench/env/bin/python -m unittest <módulo>`.

Ejecuta uno por llamada, sin `&&`, `|`, `;` ni redirecciones. Para leer, listar o buscar usa solo tus herramientas de lectura; nunca `ls`, `cat`, `grep`, `find` ni `python3`. Cualquier otro comando se deniega y la sesión termina sin cambios. El sandbox no alcanza MariaDB: la integración la corre el orquestador.

Lee primero [AGENTS.md](../../AGENTS.md) y las secciones del tablero citadas.

## Decisiones (no las reabras)

### A. Traducción en las reglas puras

1. Crea `kontaflow_sv/util_traduccion.py` con una función `_` que importe `frappe` **dentro** de la función. Con un sitio inicializado devuelve `frappe._(texto)`; sin sitio (unitarias puras), el literal. Se llama `_` para que el extractor de cadenas siga encontrando `_("…")`.
2. `periodo/reglas.py` deja de importar `frappe` a nivel de módulo y usa ese `_`. Su docstring («sin acceso a base de datos») vuelve a ser cierto.
3. Los `MENSAJE_LOTE_*` de `factura_compra/reglas.py` y `clasificacion/reglas.py` pasan por `_()` donde se muestran.
   - Hoy son literales planos. Usa el patrón que ya funcione en el proyecto: literal dentro de `_()` en el punto de uso, o una función que devuelva `_("…")`.
   - No traduzcas variables: el extractor no las ve.
4. `util_lote.validar_acceso_tanda`:
   - quita los parámetros inyectables `modulo_frappe`, `traducir` y `tiene_acceso_fn`;
   - los textos de permiso que hoy llegan por `mensaje_sin_permiso` se traducen como literales en cada llamador;
   - ajusta las unitarias para que parcheen en el módulo, como el resto del proyecto.

### B. Bandeja de compras (JS)

5. **Confirmaciones en singular y plural.** Las tres confirmaciones de `kontaflow_dte_compra_list.js` («Aprobar y contabilizar», «Clasificar» y «Aplicar clasificación por defecto») dicen hoy «los {0} DTE seleccionados» también con 1. Con 1, «el DTE seleccionado»; con más, «los {0} DTE seleccionados».
6. El texto de «Aprobar y contabilizar» repite «clasificados»/«clasificado» para dos cosas distintas. Debe decir: «…que no tengan advertencias, tengan la clasificación de los anexos, cuya partida cuadre y cuya cuenta de gasto esté asignada…».
7. Las columnas comunes del resumen del lote (DTE, proveedor, resultado, motivo) se definen una sola vez, en una función que usen los constructores de aprobación y de clasificación.
8. **Guarda `_kf_aprobando_lote`.** Debe soltarse también si `new frappe.ui.Dialog(...)` o `dialogo.show()` lanzan (`try/finally` o equivalente).
9. El número que interpola `frappe.confirm` se pasa por `frappe.utils.escape_html` o se fuerza a entero antes de formatear.
10. La cabecera de la columna del proveedor en la bandeja se corta («bre del prove»). Dale un ancho suficiente o una etiqueta corta («Proveedor»), coherente con el filtro.

### C. Período y libro de compras (KF-04.4.1)

11. **Cuadre real del bloqueo 4.** Añade una prueba de integración sin parchear `_calcular_totales_periodo`.
    - Prepara un DTE contabilizado del período de la empresa A y cámbiale `company` a la empresa B por la base (`db.set_value`). Así simula un dato incoherente: entra en los totales, que filtran por período, y no en el libro, que filtra por empresa.
    - Comprueba que el cierre falla con el mensaje del cuadre.
    - Si en la práctica falla antes otro control, detente y consulta.
12. Divide `test_bloqueos_al_declarar_pendiente_sin_clasificar_y_factura_cancelada` en tres pruebas, una por bloqueo.
13. **Alteración del archivo congelado.** La prueba debe alterar el archivo real en disco (`get_full_path()`) y afirmar antes que existe. Quita la rama alternativa con `get_content` parcheado.
14. **Pruebas directas de `_eliminar_archivo_huerfano`:**
    - con otro `File` que referencia la misma URL, no borra;
    - con un error al borrar, registra el error y no lanza;
    - sin ruta, no hace nada.

    En la prueba atómica de `test_periodo_integracion.py`, compara solo los archivos `_definitivo*.xlsx` cuyo nombre contenga el nombre de la empresa de prueba. Así se evitan falsos fallos por otros escritores.
15. **Descarga del `File` privado por `/private/files/`.**
    - Añade una prueba de integración: un usuario con acceso solo a la empresa B no tiene permiso de lectura sobre el `File` congelado de la empresa A. Compruébalo con `frappe.has_permission("File", "read", doc=<file>, user=<usuario_b>)`, o con la misma comprobación que usa Frappe al servir archivos privados (búscala en `frappe/core/doctype/file/`).
    - **Si la prueba muestra que sí puede leerlo, no lo corrijas: detente y repórtalo en las dudas.** Es una decisión de seguridad.

### D. Factura de compra (KF-10.2)

16. Los tres `sincronizar_dte_*` de `factura_compra/servicio.py` repiten el bloque que escribe la bitácora. Extráelo a una función privada sin cambiar el comportamiento.
17. **Pruebas:**
    - las que comprueban un texto corto («Declarado») pasan a comprobar el mensaje completo;
    - la prueba de nota de crédito debe fallar si la comparación se hiciera en valor absoluto: usa importes en los que el signo importe;
    - una prueba comprueba que el mensaje de rechazo conserva la lista (`<ul><li>`) después de `clean_html`.

### E. Partida (KF-10.1) y lote de facturas (KF-10.3)

18. La prueba de la firma de la vista previa de la partida pasa `cuentas=None` de forma explícita.
19. En la prueba de la cuenta CxP, el `patch` de `frappe.has_permission` solo niega `Account`; el resto de llamadas va a la función original.
20. Aclara el docstring de `test_tanda_con_dte_inexistente_…`: qué prepara, qué espera y qué mutación detecta.
21. Las unitarias del lote no deben depender del orden de `frappe.db.get_value.side_effect`. Usa una función que responda según los argumentos.

### F. Proveedores (KF-09)

22. El mensaje de proveedor duplicado explica cómo resolverlo: «…Corrija el NIT o el documento del proveedor duplicado, o deshabilite uno de los dos, y vuelva a intentarlo.» Ajusta el texto al que exista hoy.
23. `cuenta_gasto_proveedor` responde igual si el proveedor no existe y si no tiene permiso: mismo mensaje y misma clase (`PermissionError`). Así no revela qué proveedores existen. Revisa que el JS que la llama siga mostrando bien el aviso.
24. `_proveedores_sin_normalizar_con_documento` no debe leer todos los pendientes en cada alta. Filtra por el documento buscado, o limita la consulta a los candidatos que puedan coincidir. El resultado debe ser el mismo.
25. **Pruebas que faltan:**
    - editar un Supplier existente cuyo documento choca con otro se rechaza;
    - editar un Supplier sin cambiar su documento no choca consigo mismo.

### Fuera de este encargo

- KF-04.4.2 (interfaz del cierre).
- Lo asignado a KF-29: roles, eliminar facturas de compra y la cuenta de gasto por empresa.
- Lo asignado a KF-15: la versión de ERPNext y `find_party_account`.
- Lo decidido «se deja así»: editar un Supplier con duplicado sin depurar.
- `item_code` vacío en las facturas.
- Reenlazar solos los DTE sin proveedor.
- El parche KF-09.2.
- La identidad del FSE con `iva_retenido`.
- Los envoltorios `_limpiar_message_log`.

## Pruebas

- Cada prueba nueva indica la mutación que la detecta y comprueba el **mensaje**, no solo la clase.
- Sin `commit` propio en las pruebas.
- Herramientas:
  - `ruff check` y `ruff format` solo sobre tus `.py`, nunca sobre `hooks.py`;
  - `node --check` sobre el JS tocado;
  - las unitarias con `/home/miranda/frappe-kf/kf-bench/env/bin/python -m unittest`.

## Verificación del orquestador

- `migrate`, la suite completa y la comprobación de restos.
- Mutaciones:
  - quitar el `finally` de la guarda;
  - volver a leer todos los pendientes en la búsqueda de duplicados (debe dar el mismo resultado y la prueba debe seguir en verde: se comprueba la equivalencia);
  - que `cuenta_gasto_proveedor` distinga «no existe»;
  - la comprobación del cuadre.
- Navegador:
  - confirmaciones con 1 y con varios DTE;
  - la cabecera del proveedor;
  - el aviso de `cuenta_gasto_proveedor`.

## Informe de entrega

- Archivos tocados.
- Resumen por punto (1 a 25), con la mutación que detecta cada prueba nueva.
- Salida de las unitarias, `ruff` y `node --check`.
- `git status --short` final.
- Dudas: incluye siempre el resultado del punto 15.
