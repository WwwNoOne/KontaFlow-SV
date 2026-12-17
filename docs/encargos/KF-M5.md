# KF-M5 · La nota de crédito de venta rebaja el saldo de la venta original

Encargo para el ejecutor (Gemini, `gemini-4-neon-medium`, vía `agy`). Lo invoca el orquestador. Entrega el informe en tu respuesta final, sin editar el tablero.

**Rol:** ejecutor. No decides arquitectura: si algo no encaja, detente y consulta.

> **Estado: publicada (`83ba826`, 2026-12-17), dos iteraciones; dictamen en «KF-M5 · Entrega y revisión» del tablero.** Encargo menor de la fase 2 del «Plan hacia la próxima demo» del [tablero](../ARRANQUE.md), después de KF-13.1c (`103ec9c`) y antes de KF-13.2.

## Contexto

En el recorrido de KF-13.1c (2026-12-17), al validar la factura de una nota de crédito (05) con devolución, ERPNext mostró este aviso:

> «Vemos que Credit Note se ha creado contra ACC-SINV-… Si quiere que se actualice el pendiente de ACC-SINV-…, desmarque la casilla «Actualización pendiente para mí».»

El aviso sale porque la nota se crea con `update_outstanding_for_self` = 1 (`erpnext/controllers/accounts_controller.py`, alrededor de la línea 205). Entonces la nota queda como saldo propio a favor del cliente y no rebaja el pendiente de la factura original. Además, hoy solo la 05 con devolución en una empresa con inventario lleva `return_against` (`factura_venta/reglas.py`, `mapear_partida_a_factura_venta`). Las demás 05 son notas sueltas.

**Decisión de la persona responsable (2026-12-17): la 05 rebaja el saldo pendiente de su venta original.** Si la venta original no está en KontaFlow (por ejemplo, es de antes de empezar a usar el sistema), la nota se contabiliza como hoy, como saldo a favor del cliente, y la vista previa lo avisa.

ERPNext acepta `return_against` en una nota sin inventario con filas sin artículo (`validate_returned_items` cuenta como devuelta la fila con `item_name`). Exige:
- el mismo cliente que la factura original;
- una fecha y hora posteriores a las de la original;
- el mismo tipo de cambio;
- no marcar `update_stock` si la original no lo tenía.

Lee primero:
- [AGENTS.md](../../AGENTS.md);
- el encargo [KF-13.1c](KF-13.1c.md), §7 (devolución contra la venta original);
- `partida/venta.py`:
  - `resolver_codigo_venta_original`;
  - cómo llega `factura_venta_original` a la partida;
- `partida/servicio_venta.py`: `_cargar_venta_original_para_devolucion`, `_evaluar_devolucion_dte_venta` y `calcular_partida_dte_venta`;
- `factura_venta/reglas.py`: `mapear_partida_a_factura_venta` y `comparar_factura_venta_con_partida`;
- `factura_venta/servicio.py`: creación de la factura (alrededor de la línea 229) y `controlar_factura_venta_antes_de_contabilizar` (alrededor de la línea 413, comparación de `return_against`);
- `public/js/partida_propuesta.js`.

## Dónde trabajar

En la carpeta de `main`. Anota `git status --short` antes de editar. **No hagas `git merge`, `checkout`, `stash`, commit ni push.** No formatees `hooks.py`. No lances subagentes; busca con tus herramientas de lectura, no con `grep`, `rg` ni `find`.

## Decisiones (no las reabras)

### 1. Venta original de toda 05

Vale para **toda** 05, tenga o no devolución y lleve o no inventario la empresa. La venta original se busca con la regla del §7 de 13.1c:
- el único documento relacionado electrónico (`tipo_generacion` 2);
- el DTE de venta de la **misma empresa** cuyo `codigo_generacion` es su `numero_documento`.

Los mensajes de `resolver_codigo_venta_original` hablan de «la nota de crédito con devolución». Hazlos neutros («La nota de crédito no tiene un documento relacionado electrónico.») o recibe el contexto como parámetro. Una sola función resuelve los dos casos.

### 2. Resultado, caso por caso

| Caso | Partida | Factura de la 05 |
|---|---|---|
| A. La original existe, está «Contabilizado» y su factura está validada (`docstatus` 1) | completa | `return_against` = factura original y `update_outstanding_for_self` = 0 |
| B. La original existe pero no está «Contabilizado» | **incompleta**: «Contabilice primero la venta original {numero_control}.» | no se crea |
| C. Caso A, pero el cliente de la 05 no es el de la factura original | **incompleta**: «El cliente de la nota de crédito ({cliente_05}) no es el de la venta original ({cliente_original}).» | no se crea |
| D. Caso A, pero la 05 tiene fecha y hora anteriores a las de la factura original | **incompleta**: «La nota de crédito es anterior a su venta original ({fecha y hora}).» | no se crea |
| E. Ningún relacionado electrónico, varios, o la original no está en KontaFlow | completa, con **aviso**: «Esta nota de crédito no rebaja el saldo de ninguna venta: {motivo}. Quedará como saldo a favor del cliente.» | como hoy: sin `return_against` |

- La 05 **con devolución** de una empresa con inventario mantiene las reglas del §7 de 13.1c: los casos B y E la dejan incompleta, como hoy. Los casos C y D también la dejan incompleta.
- Para D usa las mismas fecha y hora contables que la factura (`resolver_fecha_hora_factura`), comparadas con `posting_date` y `posting_time` de la original.

### 3. Saldo pendiente insuficiente

Si en el caso A el `outstanding_amount` de la factura original es menor que el total de la nota (por ejemplo, porque se registró un cobro en ERPNext), ERPNext no rebaja nada y pone la marca a 1 por su cuenta. Entonces:
- **sin inventario:** la factura de la 05 va **sin** `return_against`, como en el caso E, con el aviso «La venta original {numero_control} tiene un saldo pendiente de ${X}, menor que la nota (${Y}). La nota quedará como saldo a favor del cliente.»;
- **con devolución e inventario:** `return_against` es obligatorio para el costo. Va con `update_outstanding_for_self` = 1 y el mismo aviso. En este caso ERPNext muestra su propio aviso; se acepta como limitación.

### 4. Aviso en la partida

La partida admite **avisos que no la vuelven incompleta**. Si ya existe un campo para eso en la partida de venta, úsalo; si no, añade `avisos: list[str]`.
- La vista previa los muestra en el renderizador compartido, con un estilo distinto del de los problemas, sin romper compras.
- Como en 13.1b, el lote **omite** el DTE que tiene avisos, con el aviso como motivo, y el contador lo aprueba uno por uno (revisión por excepción). Esto vale también para los avisos nuevos de este encargo. *(Corregido el 2026-12-17: la primera redacción decía lo contrario por error y la iteración 1 quitó la regla de 13.1b; el orquestador la restauró.)*

En el caso A, la vista previa muestra además una línea informativa: «Rebaja el saldo de la venta {numero_control} (factura {factura}).»

### 5. Control antes de contabilizar

En `controlar_factura_venta_antes_de_contabilizar`:
- el `return_against` de la factura debe ser el que corresponde según §2 y §3. Si se esperaba vacío, debe estar vacío;
- con `return_against`, `update_outstanding_for_self` debe ser 0, salvo el caso de §3 con inventario, que exige 1.

Si se alteró a mano, se rechaza con la lista de problemas, como hoy.

Al contabilizar en el caso A, la bitácora del DTE registra «Rebaja el saldo de la factura {factura}».

### 6. Fuera de este encargo

- La nota de débito (06) se queda como está.
- Cobros, conciliación de pagos y anticipos.
- Las notas de crédito ya contabilizadas, como `ACC-SINV-2026-00034` de la demo, no se migran. El orquestador decide qué hacer con ellas.
- El aviso de ERPNext en el caso de §3 con inventario.

## Pruebas

Cada prueba falla solo por la regla que prueba; indica en su docstring la mutación que la haría fallar. Todos los datos son ficticios, con los constructores de `tests/utilidades_venta.py`.

**Unitarias puras:**
- resolución de la venta original: casos A a E, con y sin devolución;
- el mapeo pone `return_against` y `update_outstanding_for_self` = 0 en el caso A sin inventario;
- caso E sin `return_against`, con aviso;
- §3 sin inventario: sin `return_against` y con aviso; con inventario: `update_outstanding_for_self` = 1;
- el control rechaza `return_against` alterado, quitado o añadido, y la marca a 1 en el caso A.

**Integración** (empresa sin inventario y empresa con inventario):
- 03 de $113 contabilizado y 05 de $11.30 sin devolución contra él:
  - el `outstanding_amount` de la factura original baja de $113.00 a $101.70;
  - el asiento de CxC de la nota lleva `against_voucher` igual a la factura original;
  - `frappe.message_log` no contiene el aviso de ERPNext («Update Outstanding for Self» o su traducción);
- 05 cuya venta original no está en KontaFlow: se contabiliza, queda con saldo propio negativo y la vista previa trae el aviso;
- casos B, C y D dejan la partida incompleta con su mensaje;
- 05 con devolución en empresa con inventario: las existencias vuelven al costo original **y** el saldo de la original baja;
- §3: original con un cobro parcial (`Payment Entry`), 05 mayor que el saldo: sin inventario se contabiliza sin `return_against` y con aviso;
- lote con el 03 y su 05, seleccionados en orden inverso: los dos se contabilizan y el saldo de la original baja;
- las pruebas de 13.1a, 13.1b, 13.1c y compras pasan sin cambios. Si una prueba existente esperaba la 05 sin `return_against`, ajústala y explícalo en el informe.

**Requisitos generales:**
- Sin restos: también los `Payment Entry`. Amplía `tests/limpieza.py` si hace falta.
- La limpieza de cada clase de integración termina con `frappe.db.commit()`.
- `test_tono_y_mensajes` sigue pasando.
- `ruff check` y `ruff format --check` solo sobre tus `.py`, y `node --check` a los JS.
- Tu sandbox no alcanza MariaDB: corre las unitarias con `/home/miranda/frappe-kf/kf-bench/env/bin/python -m unittest <módulos>`. La integración la corre el orquestador.

## Verificación del orquestador

- Integración de facturas de venta, inventario, bandeja y lote; suite completa y comprobación de restos.
- Mutaciones:
  - `update_outstanding_for_self` a 1 en el caso A;
  - sin `return_against` en el caso A;
  - caso E tratado como incompleto;
  - control sin comparar la marca;
  - cliente distinto aceptado.
- Recorrido en `demo.localhost`, con copia previa: una 05 sin devolución en Gasolinera o Tienda y otra con devolución en Carnitas. Hay que ver el saldo de la factura original en ERPNext y que no sale el aviso de ERPNext.

## Informe de entrega

- Archivos tocados.
- Resumen por decisión, con la mutación que detecta cada prueba nueva.
- Salida de las pruebas unitarias, `ruff` y `node --check`.
- `git status --short` final.
- Dudas, en especial si ERPNext 17 rechaza `return_against` en alguna combinación de §2.
