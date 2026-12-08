# Glosario contable en español salvadoreño (KF-21)

Esta tabla es la fuente de verdad de la traducción propia de KontaFlow. Lo que no esté aquí sigue con la traducción genérica de Frappe y ERPNext.

**Fuentes:**
- **Glosario:** el glosario contable que entregó el auditor el 2026-12-01.
- **Estados:** el Estado de resultados y el Balance general 2025 del despacho.
- **Despacho:** uso confirmado por el auditor o la persona responsable.

La columna «ERPNext hoy» es la traducción `es` de Frappe y ERPNext 17.0.0-dev.

## Términos cubiertos (primera entrega)

| Texto original (`msgid`) | ERPNext hoy | Español salvadoreño | Fuente |
| --- | --- | --- | --- |
| Journal Entry | Asiento contable | Partida contable | Despacho («partida»); el glosario dice «asiento de diario» |
| Journal Entries | Entradas de diario | Partidas contables | Despacho |
| Accounting Entries | Asientos contables | Partidas contables | Despacho |
| Opening Entry | Asiento de apertura | Partida de apertura | Despacho |
| Period Closing Voucher | Cierre de período | Partida de cierre | Glosario («asiento de cierre») |
| Accounts Payable | Cuentas por Pagar | Cuentas por pagar | Glosario |
| Accounts Receivable | Cuentas por cobrar | Cuentas por cobrar | Glosario (sin cambio, se fija) |
| Payable | Pagadero | Por pagar | Glosario |
| Receivable | A cobrar | Por cobrar | Glosario |
| Accounts Payable Summary | Balance de cuentas por pagar | Resumen de cuentas por pagar | Glosario |
| Accounts Receivable Summary | Balance de cuentas por cobrar | Resumen de cuentas por cobrar | Glosario |
| Trial Balance | Balanza de Comprobación | Balance de comprobación | Glosario |
| Balance Sheet | Hoja de balance | Balance general | Glosario y estados |
| Profit and Loss Statement | Cuenta de pérdidas y ganancias | Estado de resultados | Glosario y estados |
| Cash Flow | Flujo de fondos | Estado de flujo de efectivo | Glosario |
| Statement of Changes in Equity | (sin traducción) | Estado de cambios en el patrimonio | Glosario («estado de patrimonio») |
| General Ledger | **Balance general** (error) | Libro mayor | Glosario («mayor general») |
| Ledger | Tabloide | Libro mayor | Glosario |
| Accounting Ledger | Libro de contabilidad | Libro mayor | Glosario |
| Chart of Accounts | Catálogo de cuentas | Catálogo de cuentas | Glosario (sin cambio, se fija) |
| Bank Reconciliation | (sin traducción) | Conciliación bancaria | Glosario |
| Bank Reconciliation Tool | Herramienta de Reconciliación Bancaria | Conciliación bancaria | Glosario |
| Petty Cash | (sin traducción) | Caja chica | Glosario |
| Cost of Goods Sold | Costo sobre ventas | Costo de venta | Glosario |
| Credit Note | Nota de crédito | Nota de crédito | Glosario (sin cambio, se fija) |
| Debit Note | Nota de debito | Nota de débito | Glosario |
| Asset | Activo | Activo | Glosario (sin cambio, se fija) |
| Liability | Obligaciones | Pasivo | Glosario |
| Equity | Patrimonio | Patrimonio | Glosario (sin cambio, se fija) |
| Income | Ingresos | Ingresos | Glosario (sin cambio, se fija) |
| Depreciation | DEPRECIACIONES | Depreciación | Glosario |
| Accumulated Depreciation | Depreciación acumulada | Depreciación acumulada | Glosario (sin cambio, se fija) |
| Inventory | Inventario | Inventario | Glosario (sin cambio, se fija) |
| Gross Profit | Beneficio bruto | Utilidad bruta | Estados («utilidad»); el glosario dice «ganancia bruta» |
| Net Profit | Beneficio neto | Utilidad neta | Estados; el glosario dice «ganancia neta» |
| Total Debit | Débito Total | Total debe | Glosario (débito/crédito = debe/haber) |
| Total Credit | Crédito Total | Total haber | Glosario |
| Debit Amount | Importe débitado | Debe | Glosario |
| Credit Amount | Importe acreditado | Haber | Glosario |
| Advance | (sin traducción) | Anticipo | Glosario |
| Dividend | (sin traducción) | Dividendo | Glosario |
| Budget | Presupuesto | Presupuesto | Glosario (sin cambio, se fija) |
| Payroll | (sin traducción) | Planilla | Despacho (catálogo «planillas por pagar»); el glosario dice «nómina» |

Las filas «sin cambio, se fija» repiten la traducción actual. Así queda escrita en la app y no cambia si una versión futura de ERPNext la modifica.

## Microtexto de interfaz

Textos breves de Frappe y ERPNext visibles en la interfaz del contador (KF-21.2). Los tipos raíz `Asset`, `Liability`, `Equity` e `Income` ya están fijados en «Términos cubiertos»; aquí se completa `Expense` para cubrir los cinco tipos raíz sin duplicados.

| Texto original (`msgid`) | ERPNext hoy | Español salvadoreño | Fuente |
| --- | --- | --- | --- |
| Expense | Gastos | Gastos | `erpnext/locale/es.po:23876` (sin cambio, se fija) |
| A legal entity with its own books, like your business or a subsidiary. | (sin traducción) | Entidad legal con contabilidad propia, como su negocio o una subsidiaria. | `erpnext/setup/doctype/company/company.json:7` y `erpnext/locale/es.po:1470` |
| No {0} created | Ningún {0} creado | No hay registros de {0} | `frappe/public/js/frappe/list/list_view.js:919` y `frappe/locale/es.po:26735` (plantilla genérica para cualquier documento) |
| No {0} found | Ningún {0} encontrado | No se encontraron registros de {0} | `frappe/public/js/frappe/list/list_view.js:918` y `frappe/locale/es.po:26741` (plantilla genérica para cualquier documento) |
| List View | Vista de Lista | Vista de lista | `frappe/public/js/frappe/list/base_list.js:1453` y `frappe/locale/es.po:23081` |
| KontaFlow DTE Compra | (sin traducción) | DTE de compra | Nombre visible del DocType (KF-27.2) |
| KontaFlow Periodo | (sin traducción) | Período contable | Nombre visible del DocType (KF-27.2) |

## Cuentas de IVA (no confundir)

Aclaración de la persona responsable, 2026-12-04. Son cinco cuentas distintas. Cada una es un papel propio en las cuentas de enlace (KF-08.6).

| Cuenta | Qué representa | Estado financiero | Libros |
| --- | --- | --- | --- |
| IVA débito fiscal | El 13 % cobrado a clientes en ventas gravadas. Deuda temporal con Hacienda durante el mes. | Balance general, pasivo corriente; se liquida a cero al cierre del mes. | Diario y mayor. IVA: libros de ventas a contribuyentes y a consumidor final. |
| IVA crédito fiscal | El 13 % pagado a proveedores en compras gravadas del giro. Derecho deducible durante el mes. | Balance general, activo corriente; se liquida a cero al cierre del mes. | Diario y mayor. IVA: libro de compras. |
| IVA por pagar | Saldo del cierre mensual cuando el débito fiscal es mayor que el crédito fiscal: lo que se paga a Hacienda. | Balance general, pasivo corriente (impuestos por pagar). | Diario (partida de cierre mensual) y mayor. |
| Remanente de IVA | Saldo del cierre mensual cuando el crédito fiscal es mayor que el débito fiscal: saldo a favor que se arrastra al mes siguiente. | Balance general, activo corriente (impuestos a favor). | Diario (partida de cierre mensual) y mayor. IVA: pasa a la liquidación del mes siguiente. |
| IVA pendiente por aplicar | Crédito fiscal en tránsito o diferido (p. ej. CCF recibido fuera de plazo) que aún no se declara en el F-07. | Balance general, activo corriente (créditos diferidos). | Diario y mayor; no entra al libro de compras hasta que se reclasifica a crédito fiscal. |

En algunos catálogos las cuentas de IVA débito no dicen «IVA» en su nombre (p. ej. «Por ventas a consumidor final»): lo dice su grupo («Débito fiscal IVA»).

**Dónde está el IVA crédito fiscal** (persona responsable, 2026-12-04). Depende del catálogo de cada empresa; hay dos formas válidas:
1. **Cuenta de mayor** «IVA crédito fiscal», con código `1106` o `1107` (o su versión rellenada con ceros, p. ej. `110600`).
2. **Subcuenta** «IVA crédito fiscal» dentro de «Pagos anticipados» o de «Impuestos por recuperar».

En ambos casos la cuenta se llama «IVA crédito fiscal». «Pagos anticipados» e «Impuestos por recuperar» son solo el grupo que la contiene y no son el crédito fiscal. Si el catálogo no tiene la cuenta (p. ej. Vértice, que solo tiene `110701 IMPUESTOS POR RECUPERAR` como detalle), hay que crearla en una de las dos formas.

## Pendientes para la próxima revisión con el auditor

Estos términos no están en el glosario o tienen más de un uso. **No se traducen todavía:**

- **Tax Id:** ERPNext lo traduce «Identificación del impuesto». En KontaFlow guarda el NIT o DUI, así que podría ser «NIT / DUI».
- **Item:** ERPNext lo traduce «Elemento». ¿«Producto», «Artículo» o «Bien o servicio»?
- **Stock:** ERPNext lo traduce «Almacén». ¿«Inventario»? El término aparece en muchos sitios (módulo, movimientos, bodegas).
- **Warehouse:** ¿«Bodega»?
- **Submit / Submitted:** ERPNext lo traduce «Validar» / «Validado». En contabilidad sería «Contabilizar» o «Aprobar», pero el botón es el mismo en todos los documentos.
- **Posting Date:** ERPNext lo traduce «Fecha de Contabilización». ¿«Fecha de la partida»?
- **Cost Center, Fiscal Year, Voucher Type, Account Head y Root Type:** la traducción actual es aceptable, salvo «Tipo de root».
- Nombres de los roles («Accounts Manager», «Accounts User»).
