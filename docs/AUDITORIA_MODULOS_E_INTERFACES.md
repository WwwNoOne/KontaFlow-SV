# Auditoría de módulos e interfaces · KontaFlow SV

**Fecha:** 7 de diciembre de 2026
**Base revisada:** `main` en `565eecd` (KF-08.5c), sin cambios locales
**Alcance:** investigación del mercado ERP salvadoreño, estado de la app y diseño de las interfaces que faltan
**Naturaleza:** documento de asesoría y planificación. No se modificó código.

> **Nota del orquestador (2026-12-07):**
> - La §14 sí instaló código: la capa de navegación. Entra al repositorio por KF-23, con doble revisión.
> - El riesgo del distrito (§4.1 y §12) está exagerado para la recepción: la ingesta ya acepta y prueba DTE v4 con distrito. CAT-008 se carga en KF-08.1b.
> - Las decisiones de §10 se tomaron así: despacho contable; compras, ventas y F-07 en la próxima demo; tono «usted»; sin emisión propia por ahora.
> - El plan que vale es el «Plan hacia la próxima demo» del [tablero](ARRANQUE.md).

---

## 0. Cómo leer este documento

| Si usted… | Vaya a |
| --- | --- |
| Quiere la conclusión en dos minutos | §1 |
| Quiere saber qué hace el mercado y qué cobra | §3 |
| Quiere saber qué exige la ley y cómo se vuelve pantalla | §4 |
| Quiere saber cómo vamos hoy | §5 y §6 |
| Quiere el diseño de una pantalla concreta | §8 |
| Quiere la lista completa de interfaces y prioridades | §9 |
| Quiere decidir y planificar | §10 y §11 |

Convenciones: **P0** = bloquea la demo 1 o el cumplimiento legal; **P1** = demo 2 / operación real; **P2** = crecimiento. "Nativo" = ya existe en ERPNext y solo hay que configurar o envolver; "Extensión" = campos, hooks o formatos de impresión; "Nueva" = pantalla que hay que construir.

---

## 1. Resumen ejecutivo

**Lo que está bien y no hay que tocar.** La parte difícil y silenciosa ya está hecha: catálogos de Hacienda instalables, catálogo de cuentas por empresa, cuentas de enlace, plantillas de impuestos, alta de empresa guiada, ingesta determinista de DTE recibidos (03, 05, 06, 14) y Libro de Compras con signos, descuentos globales y exportación al formato del despacho. Esa es exactamente la capa que el mercado local no vende como diferencial y que a nosotros nos cuesta menos porque es código propio. La calidad de esa base (pruebas, doble revisión, inmutabilidad del DTE original) es superior a la media del mercado local.

**El problema no es la lógica: es que no hay aplicación.** Hoy el usuario entra a ERPNext y encuentra un Desk genérico con cientos de pantallas en inglés contable traducido, y nuestra app solo aporta: un formulario de empresa con un aviso naranja, una página de alta de empresa, un reporte y un DocType que **no se puede editar, no se puede aprobar y no se puede contabilizar**. El DTE es un visor inmutable. No hay bandeja, no hay cola de revisión, no hay período, no hay partida, no hay venta, no hay impuesto que declarar. La app hoy es un motor sin tablero.

**Los cinco huecos que más duelen, en orden:**

1. **No hay puerta de entrada.** Cero Workspace, cero dock, cero panel. El contador no sabe qué hacer al iniciar sesión.
2. **No hay cola de trabajo.** El DTE recibido no tiene estados útiles (`estado` solo admite "Borrador" y es de solo lectura) ni acciones (aprobar, asignar cuenta, descartar, ver original, descargar JSON).
3. **No hay período.** Todo se pide como texto `AAAA-MM` en un filtro. No existe "el mes de la empresa" como objeto con estado, checklist y cierre.
4. **No hay partida ni factura.** El corazón del producto (vista previa Debe/Haber, cuadre al centavo, aprobación, factura de compra) está planificado (KF-10.1/10.2) pero no existe en pantalla.
5. **No hay ventas ni fisco declarable.** Sin DTE emitidos ingeridos no hay Libro de Ventas, y sin Libro de Ventas no hay F-07 ni anexos. El "Libro de Compras" actual es una **vista previa de borradores**, no el libro definitivo de un período cerrado.

**Lo que el mercado ya da por sentado y nosotros no tenemos:** emisión de DTE (firma, transmisión, contingencia, invalidación, PDF/JSON), punto de venta, tesorería con conciliación, planilla con ISSS/AFP/INCAF, activos fijos y estados financieros con formato local. Once proveedores salvadoreños ofrecen "15 módulos integrados" desde unos $30 al mes, y la emisión sola se consigue desde $10 al mes o $45 al año. **La emisión de DTE es commodity; el despacho contable multiempresa no lo es.** Ahí está nuestra ventaja, y hoy no tiene interfaz.

**Recomendación central.** No rehacer ERPNext. Construir una capa propia encima: un Workspace KontaFlow, un objeto **Período** que ordene todo, una **Bandeja de compras** con revisión en dos paneles y una **sala de impuestos** (libros + anexos + F-07/F-14). En paralelo, ingerir los DTE **emitidos** por el sistema actual del cliente para desbloquear ventas y F-07 **sin construir emisión todavía**. La emisión propia se decide en §10: recomiendo pasarela primero (FeliX, TQFactura, FileXpress) y emisión propia después, si el volumen lo justifica.

---

## 2. Método y límites

**Investigación de mercado.** Se revisaron sitios y documentación pública de: Softcus, AnySoftware, TecnoConsultores, Titan ERP, APSSO, Nebula Suite, Prisma, Facilito, AzteQ, Best-ERP (Grupo PH), Saint, Profit Plus (referencia regional), además de proveedores de solo DTE (FEL, Facturo, Posaplic, EasyFact, AlphaFactu, TQFactura, FeliX, FileXpress) y la localización de Odoo (DIAL-Studio) y ERPNext (CodigoNext). Fuentes legales: MH (boletín de nuevos contribuyentes, avisos de anexos, formularios), guías de F-07/F-14/F-11/F-910/F-930 y la Normativa DTE 2.0.

**Revisión del código.** `hooks.py`, `api.py` (12 endpoints), los 4 DocTypes propios, la página `alta-empresa-sv` (1.511 líneas de JS), el reporte `vista_previa_del_libro_de_compras`, `public/js/company.js`, los módulos `ingesta/`, `libro_compras/`, `configuracion/`, `catalogo_cuentas/`, y el tablero `ARRANQUE.md` + `CONTEXTO_ACTUAL.md`.

**Recorrido en vivo (2026-12-07).** Se inició sesión en `kf.localhost` con Playwright y se recorrieron `/app`, la lista de DTE, el alta de empresa y el reporte del libro. Se comparó con la base de `demo.localhost` (2 empresas y 28 DTE) sin entrar a ese sitio por falta de credenciales. El detalle está en §14.1.

**Límites.** No se recorrió `demo.localhost` ni se validó con el auditor o un contador; las tasas y formularios citados son referencia, no asesoría fiscal. Las cifras de suite varían entre corridas del tablero y no se usan como evidencia aquí.

---

## 3. Cómo funcionan los ERP salvadoreños

### 3.1 Tres segmentos que compiten por el mismo cliente

| Segmento | Ejemplos | Qué venden | Precio de referencia |
| --- | --- | --- | --- |
| **Suite local completa** | Best-ERP (Grupo PH), Saint, AzteQ, AnySoftware, TecnoConsultores, Facilito, Titan, Softcus, APSSO | 11–15 módulos integrados + DTE + soporte local | $30–150/mes por empresa |
| **Solo DTE / facturación** | FEL, Facturo, Posaplic, EasyFact, AlphaFactu, TQFactura, FeliX, FileXpress | Emisión, firma, sello, PDF/JSON, libros | $10–45/año hasta $30/mes |
| **Herramienta del contador** | Facturo, Nebula (buzón de compras), CodigoNext (ERPNext localizado), Odoo SV (DIAL-Studio) | Buzón de DTE, libros, anexos, asientos | por volumen/usuarios |

**Lectura:** el primer segmento compite por "todo en uno"; el segundo regala la emisión; el tercero —el nuestro— compite por **el trabajo del despacho**. KontaFlow no debe pelear la emisión por precio: debe ganar en la revisión multiempresa, el cuadre al centavo y los entregables del F-07.

### 3.2 El flujo canónico que todos repiten

Los seis proveedores grandes describen el mismo pipeline de cinco pasos, casi con las mismas palabras:

```
1. Emitís el DTE  →  2. Baja inventario  →  3. Nace el asiento  →  4. Se arman los libros  →  5. Ves los estados
```

Y el flujo de compras que pidió el auditor es el mismo que ofrece Softcus: *"cargá el JSON del proveedor y la compra entra sola"*, con tres automatizaciones que hoy no tenemos: **proveedor automático** (crear/emparejar por NIT/NRC), **plantilla de compras** (Excel por proveedor) e **inventario identificado** (código de proveedor → artículo interno).

### 3.3 Módulos que ofrece el mercado (unión de los 11 revisados)

| Módulo | Qué incluye en el mercado | ¿Nosotros? |
| --- | --- | --- |
| Facturación electrónica | 8–11 tipos DTE, firma, transmisión, contingencia, invalidación, PDF+JSON, correo | No |
| Ventas y cobros | Cotización → pedido → factura → CxC, listas de precios, recurrentes, crédito | Parcial (ERPNext sin DTE) |
| Punto de venta | Lector, mesas, propinas, arqueo, offline, DTE al cobrar | No |
| Compras y CxP | Orden, recepción, DTE recibidos, importaciones/DUCA, retenciones, pagos | Solo ingesta + libro |
| Inventario | Multibodega, kardex, lotes/series, tomas, costo promedio, kits | No (ERPNext listo) |
| Contabilidad | Catálogo local, asientos automáticos, centros de costo, presupuesto, cierre | Motor sí; pantallas no |
| Impuestos | Libros IVA (contribuyentes, consumidor, compras), F-07 + anexos, F-14, F-910 | Solo libro de compras |
| Tesorería | Bancos, cajas, conciliación, flujo de caja, anticipos | No (ERPNext listo) |
| Planilla | ISSS, AFP, INCAF/INSAFORP, renta, aguinaldo, boletas, SPU | No |
| Activos fijos | Registro, depreciación art. 30 LISR, bajas | No (ERPNext listo) |
| CRM / Servicio | Prospectos, embudo, tickets, contratos | No (ERPNext listo) |
| BI / Tableros | Indicadores por rol, reportes programados, API | No |
| Multiempresa | Empresas aisladas, selector, roles por empresa | Datos sí; administración no |

### 3.4 Qué se considera "terminado" en el mercado

Un ERP salvadoreño se considera vendible cuando puede demostrar, en una sola sesión: emitir un CCF, cargar un DTE de compra y ver la partida, imprimir el libro de compras y ventas del mes, generar los anexos del F-07 y cerrar con balance y resultados. **Nuestra demo 1 solo cubre dos de esos seis hitos** (cargar compra y exportar el libro de compras).

### 3.5 Conclusión estratégica

1. La emisión de DTE no es diferenciador; es requisito de entrada. Se puede **integrar** en lugar de construir.
2. El diferencial real es **el despacho**: muchas empresas, muchos períodos, revisión por excepción, entregables fiscales y trazabilidad. Ningún competidor lo hace bien para contadores; casi todos asumen "una empresa, un dueño".
3. El enemigo silencioso es **la doble captura**. Todo el mercado promete eliminarla. Nuestra bandeja de compras debe ser la prueba visible de que aquí no se digita dos veces.

---

## 4. Lo que la ley obliga y cómo se traduce en pantallas

### 4.1 DTE 2.0: vigente desde el 1 de diciembre de 2026

La Normativa de Cumplimiento 2.0 (fechada 25 de mayo de 2026) es obligatoria para el Sistema de Transmisión desde el **1 de diciembre de 2026**. Afecta tanto lo que emitimos como lo que recibimos:

| Cambio | Consecuencia para la interfaz |
| --- | --- |
| **Distrito obligatorio** en direcciones de emisor y receptor (CAT-008) | Faltan CAT-008 en los catálogos (KF-08.1 lo dejó fuera) y el campo distrito en Company, Supplier, Customer y establecimientos. **Bloquea emisión y valida mal lo recibido.** |
| Número de control: 3.ª sección = establecimiento + punto de venta (`M001P001`) | Hace falta una pantalla de **establecimientos, puntos de venta y series** con correlativo por año y por tipo. Hoy no existe. |
| DUI/NIT sin guiones; UUID v4 en mayúsculas; redondeo 8/2 decimales | Validaciones de formulario y de captura, no solo del parser. |
| Retención de renta **fuera** de factura, CCF y notas; se conserva en sujeto excluido (14) | El campo `retencion_renta` del DTE recibido debe mostrarse solo cuando aplique; la constancia de retención deja de ser un DTE. |
| Eventos nuevos: **Retorno** y **Operaciones Especiales**; contingencia y invalidación actualizadas | Bitácora de eventos y plazos por tipo de documento en la ficha del DTE emitido. |
| Transmisión diferida normal y estado transitorio | El estado del documento deja de ser binario: generado → firmado → entregado → sellado / rechazado. |
| Entrega obligatoria de JSON + representación gráfica; conservación 10 años | El DTE debe guardarse como **archivo adjunto** (JSON y PDF), no solo como texto en un campo `Code`. Hoy `dte_original` es texto y no hay adjuntos. |

> **Riesgo inmediato:** si el cliente recibe un CCF con distrito y la app no tiene CAT-008, el catálogo de municipios sigue funcionando pero cualquier validación o propuesta de dirección queda incompleta. Si además se quiere emitir, el distrito es obligatorio. Es la primera deuda que hay que cerrar.

### 4.2 Libros y anexos

El F-07 v14 se presenta con **anexos en CSV sin encabezados**, uno por concepto, y la última columna lleva el número de anexo:

| N.º | Anexo | Casilla | ¿Lo tenemos? |
| --- | --- | --- | --- |
| 1 | Ventas a contribuyentes | débito fiscal | No |
| 2 | Ventas a consumidor final (resumen por día) | débito fiscal | No |
| 3 | Compras a contribuyentes (columnas Q, R, S, T) | crédito fiscal | Datos sí, archivo no |
| 4 | Ventas por cuenta de terceros | 108 | No |
| 5 | Compras a sujetos excluidos (I, J, K, L) | 66 | Datos sí, archivo no |
| 6 | Anticipo 2 % efectuado al declarante | 161 | No |
| 7 | Retención 1 % IVA efectuada al declarante | 162 | No |
| 8 | Percepción 1 % efectuada al declarante | 163 | No |
| 9 | Percepción 1 % efectuada por el declarante | 169 | No |
| 10 | Retención 1 % a terceros | 170 | No |
| 11 | Anticipo 2 % efectuado por el declarante | 171 | No |
| 12 | Retención 13 % a terceros | 172 | No |
| 13 | Documentos anulados | control | No |

**Hallazgo de terminología:** el tablero llama "anexo 7" a las retenciones del art. 162 y de renta. En el manual del F-07, el anexo 7 es *"retención del 1 % efectuada al declarante"* y las retenciones de renta van en el **anexo del F-14**, no del F-07. Hay que confirmarlo con el auditor antes de construir KF-14, o vamos a generar el archivo correcto con el nombre equivocado.

### 4.3 Declaraciones e informes

| Obligación | Formulario | Periodicidad | Pantalla necesaria |
| --- | --- | --- | --- |
| IVA | F-07 (v14) | mensual, 10 días hábiles | Sala de impuestos: casillas + 13 anexos + estado |
| Pago a cuenta y retenciones de renta | F-14 | mensual, 10 días hábiles | Resumen 1,75 % + retenciones + anexo |
| Renta anual | F-11 | anual, 30 de abril | Borrador desde el mayor + ajustes |
| Retenciones anuales | F-910 | enero | Detalle por empleado/proveedor |
| Retención/percepción/anticipo IVA | F-930 | mensual, 15 días hábiles | Informe |
| Distribución de utilidades | F-915 | enero | Informe |
| Operaciones con relacionados | F-982 | marzo | Informe |
| Estados financieros | F-971 | con la renta | Balance + resultados con formato SV |
| Planilla única | SPU (ISSS/AFP) | mensual | Archivo y constancia de pago |

### 4.4 Planilla y prestaciones (parámetros, no constantes)

| Concepto | 2026 | Nota de diseño |
| --- | --- | --- |
| ISSS | 3 % trabajador / 7,5 % patrono, techo $1.000 | Parametrizar techo y tasa por año |
| AFP | 7,25 % / 8,75 %, sin techo práctico | Ídem |
| INCAF (antes INSAFORP) | 1 % patrono desde 10 trabajadores | Cambió de destinatario en 2023: no hardcodear "INSAFORP" |
| Renta | tabla Decreto 10/2025, exento $550 | Tabla por año, no fórmula fija |
| Aguinaldo | 15/19/21 días; exento hasta $1.500 en 2026 | Regla anual + proporcional |
| Vacaciones | 15 días + 30 % | Devengo mensual |
| Quincena 25 | 50 % hasta $1.500; obligatoria desde 2027 | Dejar preparado |
| Indemnización | 30 días/año, tope 4 × salario mínimo diario | Solo liquidaciones |

**Consecuencia:** la planilla no es una pantalla, es un **motor de parámetros por año** con una pantalla de nómina encima. Si se hardcodean las tasas, en enero de 2027 el módulo miente.

### 4.5 Calendario que la app debería vigilar

```
Día 1–10 hábiles:  F-07 (IVA) · F-14 (pago a cuenta y retenciones) · SPU (ISSS/AFP)
Día 1–15 hábiles:  F-930 (retenciones/percepciones IVA)
Enero:             F-910 · F-915 · pago de aguinaldo (1 oct – 20 dic)
Marzo:             F-982
30 de abril:       F-11 · F-971
Mensual:           cierre contable, conciliación bancaria, libros firmados
```

### 4.6 Lo que esto significa para el diseño

1. **El período es la unidad de trabajo**, no el documento. Todo (libros, anexos, cierre, calendario) cuelga de empresa + mes.
2. **Nada se contabiliza sin aprobación** y **nada se cuadra solo**: la regla del auditor (rechazar con causa y cifras) es un patrón de interfaz, no solo de backend.
3. **Cada pantalla fiscal debe responder tres preguntas:** ¿qué falta?, ¿qué está mal?, ¿cuánto suma?
4. **Los estados importan más que los formularios.** Un DTE tiene 6 estados; una declaración tiene 4; un período tiene 4. Sin estados no hay tablero.

---

## 5. Estado actual de KontaFlow

### 5.1 Superficies que existen

| Superficie | Tipo | Qué hace | Archivo |
| --- | --- | --- | --- |
| `KontaFlow DTE Compra` | DocType (+3 hijos) | Visor inmutable del DTE recibido; 52 campos, ítems, tributos, relacionados, advertencias, SHA-256 | `kontaflow_sv/doctype/kontaflow_dte_compra/` |
| `KontaFlow Catalogo Hacienda` | DocType | 939 códigos de 7 catálogos, sincronizados desde JSON | `catalogos/` |
| `alta-empresa-sv` | Página Desk | Alta guiada en 7 pasos con vista previa | `page/alta_empresa_sv/` |
| `Vista previa del Libro de Compras` | Reporte | Filas + totales + enlace al borrador + botón de Excel | `report/` |
| Aviso en Company | JS de formulario | "Alta SV: N de 7 · Continuar" | `public/js/company.js` |
| Workspace "KontaFlow SV" | Workspace | Inicio con atajos y tarjetas por módulo | `kontaflow_sv/workspace/` |
| Riel y barra lateral | Dock + Sidebar | "Mi mes", "Compras", "Libro de compras", "Alta de empresa" y grupos | `dock/`, `sidebar/` |
| Bandeja sin botón de alta manual | List JS | Estado vacío que explica la ingesta | `public/js/kontaflow_dte_compra_list.js` |
| Pestaña "Datos fiscales SV" | Custom Fields | NIT/NRC/actividad/contribuyente/depto/municipio en Company, Supplier, Customer | `configuracion/campos_fiscales.py` |
| Configuración por código | API + hooks | Sitio, catálogo, cuentas de enlace, IVA crédito, impuestos, alta de empresa | `configuracion/` |
| Traducción `es-SV` | CSV | 43 términos del glosario | `translations/es-SV.csv` |

**Lo que esto permite hacer hoy, de punta a punta:** instalar la app y configurar el sitio; dar de alta una empresa con catálogo, cuentas e impuestos; ingerir un DTE de compra por API; verlo en el reporte; exportar el libro a Excel. Desde el 2026-12-07 también se entra por un workspace propio y se navega por el riel y la barra lateral. El motor sigue sin tablero de datos: `kf.localhost` no tiene empresas y el DTE no se puede aprobar ni contabilizar.

### 5.2 Lo que el usuario veía (y lo que ve ahora)

**Antes de la capa visual (observado en vivo el 2026-12-07 en `kf.localhost`):**

1. Al entrar a `/app` caía en `/desk/setup/home`: el workspace **Home** de ERPNext, con la barra de Configuración (Empresa, Usuarios, Organización, Acceso, Impresión, Correo, Datos, Integraciones). No era un error de la app: el sitio tenía **0 empresas y 0 DTE**, y KontaFlow no tenía workspace ni app por defecto.
2. La barra lateral se generaba sola con nombres técnicos: "KontaFlow DTE Compra", "KontaFlow Catalogo Haci…", "Reportes" y "Alta de empresa SV".
3. La lista de DTE vacía ofrecía "Agregar KontaFlow DTE Compra" y "Crear", pero el formulario rechaza la captura manual (`validate`): un callejón sin salida.
4. Varios textos de ERPNext seguían en inglés ("A legal entity with its own books…", "Vista de Lista", "Ningún Empresa creado").

**Después de la capa visual (verificada el 2026-12-07):**

1. `/app` aterriza en `/desk/kontaflow-sv`, el workspace propio, con atajos y tarjetas por módulo.
2. El riel muestra Mi mes, Compras, Libro de compras y Alta de empresa; la barra lateral agrupa Compras, Ventas, Impuestos, Contabilidad y Configuración SV.
3. La bandeja vacía explica la ingesta y enlaza al alta de empresa; ya no invita a crear a mano.
4. El resto del recorrido sigue igual: el DTE es un visor inmutable y no hay partida, venta ni impuesto. El panel no muestra cifras porque `kf.localhost` todavía no tiene empresas.

### 5.3 Diagnóstico: siete problemas de interfaz

| # | Problema | Evidencia | Impacto |
| --- | --- | --- | --- |
| 1 | **Navegación propia.** *Resuelto el 2026-12-07* (ver §14): workspace, riel y barra lateral. | Antes no existía `workspace/`, `dock/` ni `sidebar/`; `hooks.py` solo registraba `company.js`. | El contador ya tiene punto de partida; falta que el panel muestre datos y la subida web. |
| 2 | **El DTE es un visor, no una tarea.** `estado` solo admite "Borrador", es `read_only` y `validate` prohíbe cualquier otro valor. | `kontaflow_dte_compra.py:58`; casi todos los campos son `read_only` (solo empresa y código de generación se editan). | No se puede revisar, aprobar, clasificar ni contabilizar. La bandeja no existe. |
| 3 | **No hay período.** Se pide `AAAA-MM` como texto en un filtro; no hay estado del mes ni checklist ni cierre. | Reporte `.js` filtro `mes` tipo `Data`. | Imposible saber "cómo va el mes", controlar cierres o bloquear períodos. |
| 4 | **No hay vista previa de partida ni factura.** El valor central (Debe/Haber determinista) no se ve. | KF-10.1/10.2 pendientes, sin encargo. | El contador no puede confiar ni aprobar; no hay contabilidad. |
| 5 | **No hay ventas.** Ni DTE emitido ingerido, ni factura de venta, ni libro de ventas. | KF-13.1/13.2 pendientes; `TIPOS_DTE = ("03","05","06","14")`. | Sin libro de ventas no hay F-07 ni demo 2. |
| 6 | **No hay entregables fiscales.** Solo un XLSX de compras; sin anexos CSV, sin casillas, sin F-14, sin estado de presentación. | KF-14 pendiente; no hay pantalla. | El despacho sigue trabajando en Excel: se pierde el ahorro que justifica el producto. |
| 7 | **No hay administración del despacho.** Multiempresa por `User Permission`, pero sin pantalla para delegar, ver avance ni consolidar. | No hay página de usuarios/empresas. | El administrador del despacho depende de la consola de Frappe. |

**Dos hallazgos adicionales que no son de interfaz pero la condicionan:**

- **El libro sale de borradores, no del mayor.** `exportar_libro_compras` documenta "borradores de los tipos 03, 05, 06 y 14". Un libro fiscal definitivo debe salir de documentos contabilizados y congelarse al cerrar el período. Hay que diseñar **dos modos**: vista previa (borradores editables) y libro definitivo (contabilizado, inmutable). Hoy solo existe el primero.
- **El DTE no guarda archivos.** `dte_original` es un campo `Code` con el JSON como texto; no hay adjunto JSON/PDF ni representación gráfica. La norma exige conservar el archivo con su formato y la entrega al receptor. Es deuda de datos y de interfaz (botón "Ver original", "Descargar JSON/PDF").

---

## 6. Brechas por módulo

Escala: **Alta / Media / Baja**. "Esfuerzo" en semanas de un ejecutor con revisión, no en horas.

| Módulo | Estado | Brecha principal | Prioridad | Esfuerzo |
| --- | --- | --- | --- | --- |
| Navegación y panel | Nada | Workspace, dock, panel del mes, buscador | P0 | 2 |
| Período | Nada | DocType Período + estados + checklist + cierre | P0 | 2 |
| Compras (recepción) | Motor + visor | Bandeja, estados, acciones, adjuntos, lote | P0 | 3 |
| Compras (contabilización) | Nada | Vista previa de partida, factura, aprobación, enlace | P0 | 3 |
| Proveedores | Ficha fiscal | Cuenta de gasto por empresa, historial, alta desde DTE | P0 | 2 |
| Libro de compras | Vista previa | Libro definitivo, clasificación Q/R/S/T editable, cierre | P0 | 2 |
| Ventas | Nada | Ingesta de DTE emitidos, factura de venta, libro | P0 | 3 |
| Impuestos (F-07) | Nada | Casillas, anexos 1/2/3/5, validación, estado | P0 | 3 |
| Emisión DTE | Nada | Firma, transmisión, contingencias, invalidación, entrega | P1 | 6–10 |
| Tesorería | ERPNext | Cobros/pagos, caja chica, conciliación, antigüedad | P1 | 3 |
| F-14 / F-11 / F-930 / F-910 | Nada | Resúmenes y anexos | P1 | 3 |
| Estados financieros SV | ERPNext | Formatos del despacho, diario/mayor por módulo | P1 | 3 |
| Inventario | ERPNext | Emparejamiento DTE→artículo, kardex SV, costo | P1 | 4 |
| Administración despacho | Nada | Delegación, avance por empresa, consolidado | P1 | 2 |
| Planilla | Nada | Motor de parámetros + nómina + SPU | P2 | 6 |
| Activos fijos | ERPNext | Vida útil art. 30, depreciación mensual, bajas | P2 | 2 |
| POS | ERPNext | Venta rápida + DTE + arqueo | P2 | 4 |
| CRM / proyectos | ERPNext | Solo activar y traducir | P2 | 1 |
| Portal del cliente | Nada | Estado de cuenta, DTE, descargas | P2 | 3 |

**Lectura de la tabla:** P0 son 6 tareas de 2–3 semanas (≈ 4 meses de un ejecutor con revisión). P1 otras 6 (≈ 4 meses). La emisión es la más cara y la única que recomiendo **no** construir todavía.

---

## 7. Arquitectura de interfaz propuesta

### 7.1 Navegación: una app, no un módulo

```
KontaFlow SV  (rail propio)
├── Mi mes                 ← panel del período (inicio)
├── Compras
│   ├── Bandeja             ← recibidos por revisar
│   ├── Revisión            ← partida propuesta (split view)
│   ├── Facturas            ← Purchase Invoice (ERPNext)
│   ├── Proveedores         ← ficha fiscal + cuentas por empresa
│   └── Libro de compras    ← definitivo + anexo 3/5
├── Ventas
│   ├── DTE emitidos        ← ingesta y estado
│   ├── Facturas            ← Sales Invoice (ERPNext)
│   ├── Clientes
│   └── Libro de ventas     ← contribuyentes / consumidor / exportación
├── Impuestos
│   ├── F-07 y anexos
│   ├── F-14 pago a cuenta
│   ├── F-11 renta anual
│   ├── Informes (F-930, F-910, F-915, F-982)
│   └── Calendario fiscal
├── Contabilidad
│   ├── Partidas            ← Journal Entry
│   ├── Mayor y balanza
│   ├── Estados financieros
│   └── Cierre de período
├── Tesorería
│   ├── Bancos y conciliación
│   ├── Cobros y pagos
│   └── Caja chica
├── Inventario
├── Planilla
├── Activos fijos
└── Configuración SV
    ├── Empresas y alta
    ├── Establecimientos y series
    ├── Catálogo y cuentas de enlace
    ├── Impuestos
    ├── Certificado y credenciales MH
    ├── Usuarios y empresas (despacho)
    └── Parámetros por año
```

**Implementación:** un `Workspace` de Frappe (o dock si la versión lo prefiere) con estos grupos, tarjetas de acceso y **number cards** reales (DTE por revisar, advertencias, partidas pendientes, IVA del mes). No se duplican pantallas de ERPNext: se enlazan con `Link` y se envuelven con páginas propias solo donde el flujo del despacho lo exige.

### 7.2 El período como columna vertebral

Hoy no existe; propongo un DocType nuevo, barato y de altísimo impacto:

```
KontaFlow Período
  company · anio · mes (unique)
  estado: Abierto → En revisión → Declarado → Cerrado
  checklist: compras_revisadas · ventas_cargadas · banco_conciliado ·
             planilla · impuestos_generados · estados_emitidos
  totales congelados: débito, crédito, IVA, CxC, CxP
  abierto_por / cerrado_por / cerrado_en
  notas
```

Todo lo demás cuelga de él: la bandeja filtra por período, los libros se generan por período, el F-07 pertenece a un período, el cierre lo bloquea. **Regla:** un período cerrado no admite documentos nuevos; si llega un DTE atrasado, se permite pero se marca "fuera de período" y obliga a reabrir con motivo y bitácora.

### 7.3 Estados y semáforo

Un solo lenguaje de color en toda la app (pill + icono + texto, nunca solo color):

| Estado | Color | Significado | Dónde |
| --- | --- | --- | --- |
| Borrador / Recibido | gris | Llegó, sin revisar | DTE, factura, partida |
| En revisión | azul | Alguien lo está trabajando | DTE, período |
| Advertencia | ámbar | Cuadra con observaciones | DTE, libro, anexo |
| Aprobado / Listo | verde claro | Revisado, pendiente de contabilizar | DTE |
| Contabilizado / Sellado | verde | Afecta libros; inmutable | DTE, factura, partida |
| Rechazado / Descuadrado | rojo | No se puede continuar; causa y cifras | Partida, DTE MH, anexo |
| Descartado | gris tachado | Duplicado o no aplica; con motivo | DTE |

**Regla del auditor hecha interfaz:** el rechazo nunca es un toast genérico. Es un panel con la causa y las cifras: *"La partida no cuadra: Debe 113,00 y Haber 112,99 (diferencia 0,01). Ajuste los importes antes de contabilizar."* Con un botón que lleva a la fila culpable.

### 7.4 Patrones de interacción

1. **Revisión en dos paneles** (DTE | partida), no modales. El contador no pierde el contexto y puede comparar.
2. **Todo por lote, con excepción.** "Aprobar las 9 limpias" y dejar las 3 con advertencia para revisión individual.
3. **Atajos de teclado** en la revisión: `J/K` siguiente/anterior, `A` aprobar, `R` descartar, `E` editar cuenta, `Ctrl+Enter` contabilizar. El contador hace 300 documentos al mes; el mouse es el enemigo.
4. **Guardar regla** desde la revisión: "proveedor + concepto → cuenta" con confirmación; alimenta KF-22 sin IA.
5. **Vista previa siempre antes de escribir.** Todo paso destructivo o contable muestra el plan (crear/actualizar/omitir) antes de confirmar, como ya hace el alta de empresa.
6. **Empty states con acción**: "No hay DTE en noviembre. Suba los JSON o conecte el correo." Nunca una tabla vacía sin salida.
7. **El número manda:** cada cabecera de pantalla fiscal muestra el total y la diferencia contra el documento fuente. Si difiere, se pinta.

### 7.5 Roles y multiempresa

| Rol propuesto | Puede | No puede |
| --- | --- | --- |
| Administración del despacho | Todo, todas las empresas, alta y delegación | — |
| Contador | Revisar, aprobar, contabilizar, exportar, declarar (marcar) | Crear empresas, cambiar catálogo, borrar |
| Auxiliar | Ingerir, clasificar, preparar | Aprobar, contabilizar, cerrar |
| Solo lectura (cliente) | Ver y descargar su empresa | Escribir |

Se implementa con roles de Frappe + `User Permission` sobre Company (ya usado por la ingesta). La pantalla nueva es la **matriz usuarios × empresas** y el **selector de empresa** persistente en la cabecera. Sin esto, el despacho sigue entrando a la consola.

### 7.6 Principios visuales y de copy

- **Densidad de contador:** tablas compactas, encabezado fijo, columnas monetarias alineadas a la derecha, sin tarjetas gigantes.
- **Jerarquía:** una acción primaria por pantalla (la que avanza el mes), secundarias en el menú.
- **Copy:** botones en infinitivo ("Aprobar", "Exportar"), mensajes en segunda persona formal ("Revise", "Confirme"), cifras siempre con dos decimales y separador de miles. Nada de "Haga clic aquí".
- **Terminología:** la del glosario `es-SV` (partida, libro mayor, balance de comprobación, costo de venta, planilla). "Submit" no se traduce como "Validar" en contabilidad: se dice **Contabilizar**.
- **Accesibilidad:** contraste 4,5:1, foco visible, estado nunca solo por color, objetivos táctiles de 44 px en móvil. El móvil es para **consultar y aprobar**, no para digitar.
- **Rendimiento percibido:** esqueletos de carga en listas; nunca bloquear la pantalla por una exportación (descarga en segundo plano con aviso).

---

## 8. Diseño de pantallas

Cada ficha indica: objetivo, usuario, datos, disposición, acciones, estados y criterio de aceptación. Los wireframes son esquemáticos.

### 8.1 Panel del mes (inicio)

**Objetivo:** responder en 5 segundos "¿cómo va el mes de esta empresa y qué me toca hacer?".
**Usuario:** contador y administración.
**Datos:** período, DTE por estado, totales del libro, IVA estimado, tareas del checklist, próximos vencimientos.

```
┌ Empresa: [Vértice, S.A. ▾]   Período: [Nov 2026 ▾]   ● En revisión   [Cerrar período] ┐
├───────────────────────────────────────────────────────────────────────────────────────┤
│  DTE por revisar   Con advertencia   IVA estimado      Partidas pendientes   CxC vencida│
│        12                 3            $1,240.50              8                $4,320.00 │
├───────────────────────────────────────────────────────────────────────────────────────┤
│  Qué falta para cerrar                      │  Movimiento reciente                    │
│  ✓ Compras revisadas            12/15       │  CCF 001-0021  Ferretería  $113.00  ⚠   │
│  ○ Ventas cargadas               0/—        │  NC  001-0008  Cliente X   -$56.50  ✓   │
│  ○ Banco conciliado               —         │  …                                      │
│  ○ Impuestos generados            —         │  [Ver bandeja completa →]               │
├───────────────────────────────────────────────────────────────────────────────────────┤
│  Próximo vencimiento: F-07 y F-14 · 14 dic 2026 · faltan 6 días hábiles               │
└───────────────────────────────────────────────────────────────────────────────────────┘
```

**Acciones:** revisar compras (primaria), cargar DTE, generar impuestos, cerrar período.
**Estados:** sin empresa → selector; sin datos → "Suba los primeros DTE"; período cerrado → banner y solo lectura.
**Criterio de aceptación:** los números coinciden con la bandeja y el libro; el checklist no se puede marcar a mano si falta el dato.

### 8.2 Bandeja de compras

**Objetivo:** recibir, triar y aprobar DTE recibidos sin abrir uno por uno.
**Datos:** `KontaFlow DTE Compra` + propuesta de partida + proveedor emparejado.

```
┌ [⬆ Arrastre los JSON aquí]  o  [Subir archivos]   Filtros: [Estado ▾][Tipo ▾][Proveedor ▾] │
├──┬────────────┬──────────────────┬─────┬──────────┬──────────┬──────────┬─────────────────┤
│☑ │ Fecha      │ Proveedor        │ Tipo│ N.º      │ Total    │ IVA      │ Estado          │
│☑ │ 12/11/2026 │ Ferretería López │ 03  │ 0021     │ 113.00   │ 13.00    │ ● Aprobado      │
│☐ │ 12/11/2026 │ Servicios ABC    │ 03  │ 0088     │ 250.00   │ 28.76    │ ⚠ Advertencia   │
│☐ │ 11/11/2026 │ Juan Pérez       │ 14  │ 0003     │ 100.00   │ —        │ ○ Recibido      │
├──┴────────────┴──────────────────┴─────┴──────────┴──────────┴──────────┴─────────────────┤
│ 3 seleccionados · [Aprobar seleccionadas]  [Asignar cuenta]  [Descartar]   Total 463.00   │
└───────────────────────────────────────────────────────────────────────────────────────────┘
```

**Panel lateral al hacer clic:** mini DTE (proveedor, NIT, fecha, totales), advertencias con causa, partida propuesta (Debe/Haber), acciones "Revisar", "Ver original", "Descargar JSON", "Descartar".
**Reglas:** no se aprueba un DTE con advertencia sin abrir la revisión; duplicado por `codigoGeneracion` se descarta solo con motivo; el lote solo toma las limpias.
**Estados:** vacío (sin DTE), cargando, archivo inválido (fila con error y motivo, no se pierde el lote), permiso denegado por empresa.
**Criterio:** subir 50 JSON produce 50 borradores con resumen creados/existentes/rechazados; aprobar 9 y rechazar 1 deja rastro en cada documento.

### 8.3 Revisión de partida (el corazón)

**Objetivo:** que el contador confirme en menos de 30 segundos que la partida cuadra con el DTE y sea correcta.
**Datos:** DTE (izquierda, inmutable) y propuesta determinista (derecha, editable).

```
┌ CCF 0021 · Ferretería López · 12/11/2026 · $113.00       3 de 15 · ⚠ 1 advertencia ┐
├──────────────────────────────────┬──────────────────────────────────────────────────┤
│ DTE (solo lectura)               │ Partida propuesta                                │
│ Gravada    100.00                │ Debe                              Haber          │
│ IVA         13.00                │ 6101 Gastos por clasificar  100.00               │
│ Exenta       0.00                │ 1106 IVA crédito fiscal      13.00               │
│ Total      113.00                │ 2101 Proveedores                         113.00  │
│                                  │ [Cambiar cuenta ▾]  [Guardar regla]              │
│ Ítems:                           │                                                  │
│  1. Cemento 40 sacos   100.00    │ Debe 113.00 · Haber 113.00 · Diferencia 0.00 ✓   │
├──────────────────────────────────┴──────────────────────────────────────────────────┤
│ ⚠ El proveedor no tiene cuenta de gasto por defecto; se usó «Gastos por clasificar».  │
├──────────────────────────────────────────────────────────────────────────────────────┤
│ [Descartar R]                    [Guardar y siguiente J]   [Aprobar y contabilizar ⏎] │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

**Reglas:** si Debe ≠ Haber o la partida no coincide al centavo con el DTE, el botón de contabilizar se deshabilita y aparece el panel de causa con cifras (regla del auditor). La cuenta de redondeo no se usa para cuadrar.
**Acciones:** cambiar cuenta por línea, guardar regla (proveedor + concepto), aprobar, descartar, ver original, siguiente/anterior.
**Estados:** descuadre, IVA distinto al DTE, proveedor sin NIT válido, NC/ND en sentido inverso (mostrar signo), sujeto excluido con retención.
**Criterio:** ningún documento se contabiliza si no cuadra; toda corrección queda en el historial; al aprobar se crea la factura de compra en borrador o se contabiliza según el paso elegido.

### 8.4 Libro de compras

**Objetivo:** producir el libro del despacho y el anexo 3/5 sin Excel manual.
**Datos:** documentos contabilizados del período + clasificación Q/R/S/T.

```
┌ Empresa [▾]  Período [Nov 2026 ▾]  Estado: ● En revisión   [Generar anexos] [Exportar] ┐
│ Gravadas 12,430.00 · Exentas 800.00 · IVA 1,615.90 · Total 14,845.90                     │
├──┬────────┬──────────────┬───────┬─────────┬─────────┬────┬────┬────┬────┬──────────────┤
│# │ Fecha  │ Proveedor    │ Tipo  │ Gravada │ IVA     │ Q  │ R  │ S  │ T  │ Estado       │
│1 │ 12/11  │ Ferretería   │ 03    │ 100.00  │ 13.00   │ 1▾ │ 2▾ │ 2▾ │ 2▾ │ ✓            │
│2 │ 12/11  │ Servicios ABC│ 03    │ 250.00  │ 28.76   │ 1▾ │ 2▾ │ 4▾ │ 2▾ │ ⚠ sin clasif.│
├──┴────────┴──────────────┴───────┴─────────┴─────────┴────┴────┴────┴────┴──────────────┤
│ [Validar libro]  [Cerrar libro del período]    3 filas con clasificación pendiente         │
└───────────────────────────────────────────────────────────────────────────────────────────┘
```

**Modos:** "Vista previa" (borradores, editable, marca de agua) y "Definitivo" (contabilizado, inmutable, solo al cerrar). El botón de exportar cambia según el modo.
**Reglas:** Q/R/S/T por defecto desde el proveedor, editables; el código 8/9 del manual se sugiere cuando aplica; el total del libro debe coincidir con la suma de las facturas; si no, se muestra la diferencia.
**Criterio:** el XLSX y el CSV del anexo salen del mismo origen y cuadran al centavo.

### 8.5 Libro de ventas

**Objetivo:** espejo del libro de compras para DTE emitidos (01, 03, 05, 06, 11).
**Pestañas:** Contribuyentes · Consumidor final · Exportaciones · Notas.
**Datos:** DTE emitidos ingeridos (JSON del sistema actual del cliente o de nuestra emisión).
**Reglas:** consumidor final se agrupa por día; notas restan; exportación a tasa 0; débito fiscal por cuenta (contribuyentes vs consumidor).
**Criterio:** el débito fiscal del libro alimenta la casilla del F-07 y el anexo 1/2 sin retipear.

### 8.6 Sala de impuestos: F-07 y anexos

**Objetivo:** cerrar el mes fiscal y descargar los archivos que se suben al portal del MH.
**Disposición:** dos columnas: casillas a la izquierda, anexos a la derecha.

```
┌ F-07 · Noviembre 2026 · Empresa [▾]        Estado: ○ Sin generar  [Generar declaración] ┐
│ Débito fiscal            $1,615.90      │ Anexo 1 Ventas contribuyentes   38 filas  ✓ │
│ Crédito fiscal             $980.00      │ Anexo 2 Ventas consumidor       12 filas  ✓ │
│ Retenciones recibidas       $12.00      │ Anexo 3 Compras                 41 filas  ⚠ │
│ Percepciones recibidas       $0.00      │ Anexo 5 Sujetos excluidos        4 filas  ✓ │
│ Remanente anterior           $0.00      │ Anexo 13 Anulados                1 fila   ✓ │
│ ───────────────────────────────────────  │                                            │
│ IVA a pagar                $623.90      │ [Descargar CSVs]  [Ver validación]         │
├─────────────────────────────────────────┴────────────────────────────────────────────┤
│ ⚠ Anexo 3: 2 filas sin clasificación (Q/R/S/T). Corrija el libro de compras.           │
│ [Marcar como presentada]  Fecha [ ]  N.º de declaración [ ]  Monto pagado [ ]          │
└───────────────────────────────────────────────────────────────────────────────────────┘
```

**Reglas:** no se puede marcar presentada con anexos en error; se guarda el acuse (fecha, número, monto); si el período se reabre, la declaración queda "sujeta a rectificativa".
**Criterio:** los CSV abren en el portal del MH sin edición manual y el total de casillas coincide con los libros.

### 8.7 Emisión DTE (P1)

**Objetivo:** emitir desde la factura de venta sin salir del ERP.
**Flujo:** Factura de venta → botón "Emitir DTE" → validación previa → firma/transmisión → sello o rechazo → entrega (correo + PDF/JSON + QR).
**Ficha del documento:** línea de tiempo `Generado → Firmado → Transmitido → Sellado / Rechazado`, con sello, fecha, ambiente, número de control y eventos (contingencia, invalidación, retorno).
**Contingencia:** banner global "MH no responde desde 10:42" con botón "Emitir en contingencia" y contador de 24/72 h.
**Invalidación:** asistente con motivo, plazo por tipo, documento de reemplazo y confirmación.
**Reglas:** el número de control se asigna por establecimiento/punto de venta/serie y se reinicia cada año; no se puede emitir sin distrito, certificado vigente y series configuradas.
**Criterio:** un DTE rechazado muestra el motivo del MH y permite reintentar con el mismo `codigoGeneracion`; un emitido no se puede editar.

### 8.8 Facturación y cobros

**Objetivo:** cerrar el ciclo venta → CxC → cobro.
**Pantallas:** factura (ERPNext + pestaña DTE), lista con estado de cobro, estado de cuenta del cliente, antigüedad de saldos, registro de cobro multi-factura.
**Reglas:** el cobro va a Banco o Caja chica; nunca a "Proveedores"; la diferencia de redondeo no se absorbe.
**Criterio:** el saldo del cliente coincide con el mayor y con la antigüedad.

### 8.9 Tesorería

**Pantallas:** cuentas y cajas; importación de estado de cuenta (CSV/OFX); bandeja de conciliación con sugerencias; entradas de pago; caja chica con reposición; flujo de caja.
**Reglas:** sugerencia con nivel de confianza; nunca conciliar sin confirmar; diferencia de conciliación visible.
**Criterio:** al cerrar el mes, el saldo del banco en el ERP coincide con el extracto o la diferencia está justificada.

### 8.10 Proveedores y clientes

**Proveedor:** pestaña "Datos fiscales SV" (existe) + **"Cuentas por empresa"** (cuenta de gasto por defecto, cuenta por pagar, perfil de retención) + historial de DTE + estado de cuenta. Alta automática desde el DTE por NIT/NRC (KF-09) con confirmación de duplicados.
**Cliente:** pestaña fiscal + historial de DTE + estado de cuenta + datos de entrega (correo para DTE).
**Regla clave:** los maestros son globales; lo que cambia por empresa es la cuenta, no el tercero. La pantalla debe dejar claro "este proveedor es compartido; esta cuenta es de Vértice".

### 8.11 Inventario (P1)

**Pantallas:** artículos con código de unidad CAT-014; bodegas; kardex; toma física; **cola de emparejamiento** (código/descripción del proveedor → artículo interno) con "recordar para este proveedor"; costo promedio.
**Regla:** sin emparejamiento no hay costo de venta; la compra de mercadería aumenta inventario, la venta lo disminuye (solo empresas con inventario activo).

### 8.12 Contabilidad y estados financieros (P1)

**Pantallas:** partidas (Journal Entry) con vista previa; mayor por cuenta; balanza de comprobación; balance general y estado de resultados **comparativos** con formato del despacho; libro diario por módulo (compras, ventas, bancos, caja); resumen de impuestos del mes; cierre y reapertura con bitácora.
**Regla:** el cierre bloquea, no borra; la reapertura exige motivo y rol de administración.

### 8.13 Planilla (P2)

**Pantallas:** empleados y contratos; parámetros por año (tasas, topes, tabla de renta, salario mínimo); corrida mensual/quincenal con líneas y boletas; aguinaldo; vacaciones; liquidaciones; archivo SPU; constancias de retención.
**Regla:** todo parámetro es dato con vigencia, no constante en código. La corrida contabiliza sola (planillas por pagar, ISSS/AFP/INCAF por pagar, renta retenida).

### 8.14 Activos fijos (P2)

**Pantallas:** registro del bien, categoría con vida útil (art. 30 LISR), depreciación mensual automática, mejoras, bajas, reporte de depreciación acumulada.
**Regla:** la depreciación genera su partida y no se puede editar después del cierre.

### 8.15 Configuración SV

**Pantallas:** alta de empresa (existe); cuentas de enlace (existe dentro del alta, falta editor suelto); impuestos; **establecimientos y puntos de venta** con dirección + distrito + series por tipo; **certificado y credenciales** (carga .crt, contraseña, vencimiento, ambiente); parámetros por año; catálogos de Hacienda (consulta y versión).
**Regla:** nada de esto se configura a mano en el sitio: todo por código o por pantalla con vista previa, como ya se decidió.

### 8.16 Administración del despacho (P1)

**Pantallas:** matriz usuarios × empresas; tablero de avance por empresa (período, DTE pendientes, declaraciones); carga de trabajo por contador; consolidado de IVA y ventas.
**Regla:** el administrador ve todo; el contador solo lo delegado; el cliente solo lo suyo.

---

## 9. Inventario completo de interfaces

Leyenda de origen: **N** = ERPNext nativo (configurar/traducir), **E** = extensión (campos/hooks/print format), **P** = pantalla propia nueva.

| # | Interfaz | Módulo | Origen | Prioridad |
| --- | --- | --- | --- | --- |
| 1 | Workspace + dock KontaFlow | Navegación | P | Hecho (2026-12-07) |
| 2 | Panel del mes | Navegación | P | P0 |
| 3 | Período (DocType + ficha) | Núcleo | P | P0 |
| 4 | Bandeja de compras | Compras | P | P0 |
| 5 | Revisión de partida (split) | Compras | P | P0 |
| 6 | Subida de JSON (drag & drop, lote) | Compras | P | P0 |
| 7 | Ficha de proveedor + cuentas por empresa | Compras | E | P0 |
| 8 | Alta de proveedor desde DTE | Compras | P | P0 |
| 9 | Factura de compra (wrapper + pestaña DTE) | Compras | E | P0 |
| 10 | Libro de compras definitivo | Impuestos | P | P0 |
| 11 | Clasificación Q/R/S/T en línea | Impuestos | E | P0 |
| 12 | Ingesta de DTE emitidos | Ventas | P | P0 |
| 13 | Factura de venta + pestaña DTE | Ventas | E | P0 |
| 14 | Libro de ventas (3 pestañas) | Impuestos | P | P0 |
| 15 | F-07: casillas + anexos 1/2/3/5 | Impuestos | P | P0 |
| 16 | Validación de anexos (fila a fila) | Impuestos | P | P0 |
| 17 | Estado de declaración (acuse) | Impuestos | P | P1 |
| 18 | Anexos 4, 6–13 | Impuestos | P | P1 |
| 19 | F-14 pago a cuenta y retenciones | Impuestos | P | P1 |
| 20 | F-11 renta anual | Impuestos | P | P1 |
| 21 | F-930 / F-910 / F-915 / F-982 | Impuestos | P | P1 |
| 22 | Calendario fiscal y recordatorios | Impuestos | P | P1 |
| 23 | Constancia de retención (no DTE) | Impuestos | P | P1 |
| 24 | Emisión DTE desde factura | Emisión | P | P1 |
| 25 | Ficha y bitácora del DTE emitido | Emisión | P | P1 |
| 26 | Contingencia | Emisión | P | P1 |
| 27 | Invalidación | Emisión | P | P1 |
| 28 | Eventos Retorno / Operaciones Especiales | Emisión | P | P2 |
| 29 | Entrega al cliente (PDF/JSON/QR/correo) | Emisión | P | P1 |
| 30 | Establecimientos, puntos de venta y series | Config | P | P0 (si emite) / P1 |
| 31 | Certificado y credenciales MH | Config | P | P1 |
| 32 | Parámetros por año (planilla, tasas) | Config | P | P2 |
| 33 | Matriz usuarios × empresas | Admin | P | P1 |
| 34 | Tablero del despacho | Admin | P | P1 |
| 35 | Partidas contables (wrapper) | Contabilidad | N/E | P1 |
| 36 | Mayor, balanza, diario por módulo | Contabilidad | N/E | P1 |
| 37 | Balance y resultados formato SV | Contabilidad | E | P1 |
| 38 | Resumen de impuestos del mes | Contabilidad | P | P1 |
| 39 | Cierre y reapertura de período | Contabilidad | P | P1 |
| 40 | Bancos y conciliación | Tesorería | N/E | P1 |
| 41 | Cobros y pagos multi-factura | Tesorería | N/E | P1 |
| 42 | Caja chica y reposición | Tesorería | E | P1 |
| 43 | Antigüedad CxC/CxP y estados de cuenta | Tesorería | N/E | P1 |
| 44 | Artículos, bodegas y kardex | Inventario | N/E | P1 |
| 45 | Emparejamiento DTE → artículo | Inventario | P | P1 |
| 46 | Toma física y ajustes | Inventario | N | P2 |
| 47 | Empleados y contratos | Planilla | P | P2 |
| 48 | Corrida de planilla + boletas | Planilla | P | P2 |
| 49 | SPU / planilla única | Planilla | P | P2 |
| 50 | Aguinaldo, vacaciones, liquidaciones | Planilla | P | P2 |
| 51 | Activos fijos y depreciación | Activos | N/E | P2 |
| 52 | POS con DTE | POS | N/E | P2 |
| 53 | CRM y proyectos | CRM | N | P2 |
| 54 | Portal del cliente | Portal | P | P2 |
| 55 | Notificaciones y correo de resumen | Navegación | E | P1 |
| 56 | Búsqueda global KontaFlow | Navegación | E | P2 |

---

## 10. Decisiones que necesito de usted

1. **Emisión de DTE: ¿pasarela o propia?**
   - *Pasarela* (FeliX, TQFactura, FileXpress, ~$10–45/mes): 3–6 semanas de integración, sin manejar certificado ni convenio con MH, contingencia y reintentos incluidos. Riesgo: dependencia y costo por documento.
   - *Propia*: 6–10 semanas + mantenimiento anual (normativa 2.0, esquemas, certificado, JWS, QR, PDF). Da control total y margen, pero es un producto dentro del producto.
   - **Recomiendo pasarela para 2027 y revisar a los 12 meses** con volumen real. Mientras tanto, ingerir los DTE emitidos por el sistema actual del cliente (modo receptor) desbloquea ventas y F-07 ya.

2. **¿La primera versión es para el despacho o para la empresa?**
   El diseño de §7–8 asume **despacho** (multiempresa, períodos, revisión por excepción). Si el cliente final es la PYME, la navegación se simplifica y el panel pasa a ser "mi negocio". Conviene decidirlo antes de construir el Workspace, porque cambia la jerarquía.

3. **¿Se construye planilla y activos fijos, o se integran?**
   El mercado los incluye; para el despacho son un servicio que se cobra aparte. Si no son parte de la demo, se pueden dejar en ERPNext+HRMS sin localizar y declarar "fase 2".

4. **¿Quién firma la salida fiscal?**
   El F-07 lo presenta el contador con su usuario del MH. La app no debe "presentar" declaraciones: debe **preparar el archivo y guardar el acuse**. Confirmar que eso es lo que el despacho espera (evita responsabilidad legal y alcance de integración con el portal).

5. **Terminología y tono.** ¿"Usted" o "vos" en los mensajes? ¿"Producto/artículo" para Item? El glosario ya fija 43 términos; faltan Item, Stock, Submit, Tax Id, roles. Sin esto, la interfaz hablará dos idiomas.

---

## 11. Plan propuesto

### Fase 0 · Coherencia (1 semana)

- Cerrar los commits pendientes de KF-08.4/08.5 y actualizar el tablero.
- Cargar CAT-008 (distrito) y los catálogos 2.0 que falten (CAT-033, CAT-027, CAT-028, CAT-023) en `hacienda.json`; agregar `distrito` a Company, Supplier, Customer y establecimientos.
- Confirmar con el auditor la numeración de anexos (F-07 vs F-14) y el estado de la retención de renta en 2.0.

### Fase 1 · Demo 1 (compras y ventas) — 8 a 10 semanas

| Orden | Tarea | Producto visible |
| --- | --- | --- |
| 1 | Workspace (hecho el 2026-12-07, ver §14) + panel del mes + Período | El contador entra y sabe qué hacer |
| 2 | Bandeja de compras + estados + subida masiva | "Cargá el JSON y la compra entra sola" |
| 3 | KF-09 proveedor + cuenta de gasto por empresa | Proveedor automático sin duplicados |
| 4 | KF-10.1 vista previa de partida | Cuadre al centavo visible |
| 5 | KF-10.2 factura de compra + aprobación | Contabilidad real |
| 6 | Libro de compras definitivo + Q/R/S/T | Libro del despacho |
| 7 | Ingesta de DTE emitidos + factura de venta | Ventas sin emisión propia |
| 8 | Libro de ventas + F-07 (anexos 1/2/3/5) | Entregable fiscal |

### Fase 2 · Demo 2 (flujo completo) — 8 a 10 semanas

KF-12 (01 y 07), KF-05-6 (clasificación), KF-20 (tesorería), KF-18 (estados), KF-14 (anexos restantes), KF-19 (inventario), KF-22 (comodidad), más emisión por pasarela y F-14/F-11/F-930/F-910.

### Fase 3 · Operación y crecimiento

Planilla, activos, POS, portal, consolidado del despacho, VPS (KF-15), IA de clasificación sobre las mismas plantillas deterministas.

**Criterio de "demo 1 lista":** una empresa dada de alta sin consola; 15 DTE de compra cargados y 12 aprobados; libro de compras exportado y anexo 3 generado; 5 DTE de venta ingeridos; libro de ventas y F-07 con anexos descargados; todo cuadrando al centavo y con permisos por empresa.

---

## 12. Riesgos y deudas

| Riesgo | Impacto | Mitigación |
| --- | --- | --- |
| DTE 2.0 ya es obligatoria y faltan CAT-008/033 | Recibidos incompletos; emisión imposible | Fase 0, antes de cualquier pantalla nueva |
| El libro sale de borradores, no del mayor | El "libro fiscal" no es defendible ante una fiscalización | Diseñar los dos modos y congelar al cerrar |
| No se guardan JSON/PDF como archivos | Incumple conservación y entrega | Adjuntos + hash + retención 10 años |
| Interfaz sobre `Float` en ítems | Artefactos de centavos en pantalla | Migrar a `Currency` o formatear con precisión fija |
| Duplicar pantallas de ERPNext | Deuda de mantenimiento y dos verdades | Envolver, no reemplazar; una sola fuente de datos |
| "Anexo 7" con dos significados | Archivo equivocado ante el MH | Confirmar con el auditor antes de KF-14 |
| Roles insuficientes | El despacho depende de la consola | Matriz usuarios × empresas en Fase 1 |
| Emisión propia sin equipo de soporte | Rechazos y contingencias sin respuesta | Pasarela primero; SLA definido |

---

## 13. Anexos

### A. Tipos de DTE y versiones 2.0

| Código | Documento | Versión 2.0 | ¿Entra hoy? |
| --- | --- | --- | --- |
| 01 | Factura | 2 | No (emitido) |
| 03 | Comprobante de crédito fiscal | 4 | Sí (recibido) |
| 04 | Nota de remisión | 4 | No |
| 05 | Nota de crédito | 4 | Sí |
| 06 | Nota de débito | 4 | Sí |
| 07 | Comprobante de retención | 2 | No |
| 08 | Comprobante de liquidación | — | No |
| 09 | Documento contable de liquidación | — | No |
| 11 | Factura de exportación | 3 | No |
| 14 | Factura de sujeto excluido | 2 | Sí |
| 15 | Comprobante de donación | 2 | No |
| — | Evento de invalidación | 3 | No |
| — | Eventos de contingencia, retorno, operaciones especiales | 2.0 | No |

### B. Catálogos de Hacienda

**Cargados:** CAT-002, 012, 013, 014, 015, 019, 022 (939 registros).
**Faltan para 2.0:** CAT-008 Distrito, CAT-033 Tipo de régimen, CAT-027 Recinto fiscal, CAT-028 Régimen de exportación, CAT-023 Operaciones especiales.
**Riesgo:** CAT-013 cambió con la reforma territorial de 2024 (44 municipios); CAT-008 es nuevo y obligatorio en direcciones.

### C. Semáforo de un período

```
Abierto ──► En revisión ──► Declarado ──► Cerrado
   │             │              │            │
   │             │              │            └─ solo lectura; reabrir con motivo
   │             │              └─ F-07/F-14 marcados con acuse
   │             └─ libros generados y validados
   └─ DTE entrando, libros en vista previa
```

### D. Glosario mínimo de estados (para no inventar sinónimos)

| Objeto | Estados |
| --- | --- |
| DTE recibido | Recibido · En revisión · Aprobado · Contabilizado · Descartado |
| DTE emitido | Generado · Firmado · Transmitido · Sellado · Rechazado · Invalidado · En contingencia |
| Partida | Borrador · Cuadrada · Descuadrada · Contabilizada · Revertida |
| Período | Abierto · En revisión · Declarado · Cerrado |
| Declaración | Sin generar · Generada · Con errores · Presentada · Rectificada |
| Anexo | Vacío · Con errores · Válido · Descargado |

---

## 14. Sesión de interfaz del 2026-12-07

Se recorrió la app en vivo y se construyó la primera capa de navegación, **como código dentro de la app**, para que no se pierda al reinstalar ni dependa de configuración manual del sitio. Esta sección deja constancia de lo observado, lo instalado y lo que queda.

### 14.1 Diagnóstico en vivo

| Sitio | Empresas | DTE | Qué se observó |
| --- | --- | --- | --- |
| `kf.localhost` | 0 | 0 | `setup_complete = 1`, idioma `es-SV`, zona `America/El_Salvador`. `/app` caía en `/desk/setup/home` (workspace Home de ERPNext). |
| `demo.localhost` | 2 | 28 | Tiene datos de demostración, pero no se pudo entrar: usa otra contraseña de `Administrator`. |

**Lo que se vio en `kf.localhost` antes de la capa visual:**

1. `/app/company` mostraba "Ningún Empresa creado" y la descripción en inglés *"A legal entity with its own books, like your business or a subsidiary."*
2. La lista de DTE ofrecía "Agregar KontaFlow DTE Compra" y "Crear", aunque el servidor rechaza la captura manual (`KontaFlowDTECompra.validate`).
3. La barra lateral se generaba sola con nombres técnicos: "KontaFlow DTE Compra", "KontaFlow Catalogo Haci…", "Reportes", "Alta de empresa SV".
4. El reporte se abría con "Por favor, defina los filtros" y el campo `mes` como texto `AAAA-MM`.

**Causas, en orden:**

1. **No había datos.** Sin empresa, todo está vacío y ERPNext manda al asistente/Home.
2. **No había Workspace propio ni app por defecto.** `hooks.py` no declaraba `add_to_apps_screen` y no existían `workspace/`, `dock/` ni `sidebar/`.
3. **El riel se infería de los DocTypes**, de ahí los nombres técnicos y la falta de agrupación.

### 14.2 Cómo funciona la navegación de ERPNext (mapa para programadores)

| Concepto | Qué es | Ruta típica |
| --- | --- | --- |
| **App** | Paquete instalado (`erpnext`, `kontaflow_sv`) | selector superior izquierdo |
| **DocType** | Modelo + tabla + formulario; cada registro es un documento | `/desk/kontaflow-dte-compra` |
| **List view** | Tabla del DocType, con filtros y acciones masivas | `/desk/kontaflow-dte-compra` |
| **Form view** | Formulario de un registro | `/desk/kontaflow-dte-compra/<name>` |
| **Report** | Consulta de solo lectura (Script o Query Report) | `/desk/query-report/<nombre>` |
| **Page** | Pantalla propia en JS | `/desk/alta-empresa-sv` |
| **Workspace** | Página de inicio con atajos, tarjetas y contadores | `/desk/kontaflow-sv` |
| **Dock** | Riel de iconos de la app | lateral izquierdo |
| **Sidebar** | Segunda columna, por módulo | junto al riel |
| **Docstatus** | 0 borrador, 1 contabilizado, 2 anulado | en documentos contables |

**Cómo se resuelve `/app`:**

1. `hooks.py` de Frappe redirige `/app` a `/desk`.
2. `frappe/apps.py:get_default_path()` mira `default_app` del usuario y, si no hay, de `System Settings`; devuelve la ruta declarada en `add_to_apps_screen`.
3. Si no hay `default_app` y solo hay una app de escritorio, usa su ruta; si hay varias, devuelve `/desk`.
4. El shell elige el workspace del usuario (`User.default_workspace`) o el primero visible.

**Cómo se arma un Workspace:**

- `content` es un **string JSON** con bloques (`header`, `paragraph`, `shortcut`, `card`, `spacer`, `chart`, `number_card`).
- `links` es una tabla plana: un `Card Break` y luego sus `Link` (DocType, Report o Page), con `link_count`.
- `shortcuts` son los botones superiores; `charts` y `number_cards` alimentan el panel.
- **`sidebar_items` no es un campo de Workspace en Frappe 17.** La segunda columna es el DocType **`Sidebar`**, con `module` y `app`, guardado en `<app>/<modulo>/sidebar/<nombre>/<nombre>.json`.
- El **`Dock`** va en la raíz de la app (`<app>/dock/<app>/<app>.json`) y sus ítems apuntan a un `Workspace`, una `Sidebar` o una `URL`.
- Los tres son documentos `standard = 1`: `bench migrate` los importa desde los archivos. El nombre del registro `Sidebar` es el que se pinta en la cabecera, así que debe ser legible ("KontaFlow SV", no `kontaflow_sv`).

**Trampa de desarrollo:** `bench reload-doc` **no tiene `--force`** y se salta el archivo si el `modified` de la base es más nuevo. Para reimportar use `frappe.modules.import_file.import_file_by_path(ruta, force=True)` desde la consola o suba el `modified` del JSON.

### 14.3 Capa instalada

| Archivo | Qué hace |
| --- | --- |
| `kontaflow_sv/kontaflow_sv/workspace/kontaflow_sv/kontaflow_sv.json` | Workspace "KontaFlow SV": encabezado, párrafo de arranque, 4 atajos y 5 tarjetas (Compras, Ventas, Impuestos, Contabilidad, Configuración SV). |
| `kontaflow_sv/kontaflow_sv/sidebar/kontaflow_sv/kontaflow_sv.json` | Barra lateral con los mismos grupos, sin nombres técnicos de DocType. |
| `kontaflow_sv/dock/kontaflow_sv/kontaflow_sv.json` | Riel de iconos: Mi mes, Compras, Libro de compras, Alta de empresa. |
| `kontaflow_sv/public/images/kontaflow.svg` | Logo de la app en la pantalla de aplicaciones y en el riel. |
| `kontaflow_sv/public/js/kontaflow_dte_compra_list.js` | Quita el botón "Agregar" de la bandeja (el formulario rechaza la captura manual) y explica la ingesta. |
| `kontaflow_sv/hooks.py` | `add_to_apps_screen` (ruta `/desk/kontaflow-sv`) y `doctype_list_js`. |

**Comportamiento verificado en `kf.localhost`:**

- `/app` aterriza en `/desk/kontaflow-sv` y el riel muestra los cuatro accesos.
- La barra lateral agrupa Compras, Ventas, Impuestos, Contabilidad y Configuración SV; la sección activa se expande sola.
- La bandeja vacía muestra "Aún no hay DTE de compra", explica la ingesta y enlaza al alta de empresa; ya no hay "Agregar" ni "Crear".
- El título de la app en la cabecera quedó legible ("KontaFlow SV") después de renombrar el registro `Sidebar` a ese mismo nombre.

**Ajuste de sitio aplicado a mano (pendiente de pasar a código):** `System Settings.default_app = "kontaflow_sv"`. Se hizo con SQL directo y **`tabSingles` no tiene índice único**, así que hay que usar `frappe.db.set_single_value` (no `INSERT`) para no dejar filas duplicadas. En un sitio nuevo esto debe venir de `configurar_sitio_sv` (KF-08.5a).

### 14.4 Estrategia de idioma

El inglés que queda no viene de la app: viene de **Frappe/ERPNext 17**, que agregó textos nuevos que la traducción `es` todavía no cubre. Ejemplos observados: *"A legal entity with its own books, like your business or a subsidiary"*, *"Vista de Lista"* (debería ser "Vista de lista"), *"Ningún Empresa creado"* (concordancia de género incorrecta) y *"Crea tu primer KontaFlow DTE Compra"*.

La estrategia es de tres capas:

1. **La app propia va en español**: workspace, barra lateral, bandeja, alta de empresa y mensajes de error.
2. **No se navega por ERPNext**: el riel y la barra lateral cubren el día a día; ERPNext queda accesible desde el selector para facturas, proveedores y reportes.
3. **Se traduce lo que falte** en `translations/es-SV.csv` (KF-21). La prueba `test_traduccion_es_sv` exige que el CSV coincida fila por fila con la tabla «Términos cubiertos» del glosario, así que hay que agregar una sección de **microtexto de interfaz** al glosario y extender el lector, no meter filas sueltas.

Términos que siguen pendientes con el auditor: Item, Stock, Warehouse, Submit/Submitted, Posting Date, Tax Id, Cost Center, Fiscal Year, Voucher Type, Account Head, Root Type y los nombres de roles. Para contabilidad, `Submit` debe ser **Contabilizar**, no "Validar".

### 14.5 Verificación hecha

| Comprobación | Resultado |
| --- | --- |
| `bench --site kf.localhost migrate` | Importó workspace, sidebar y dock; no borró los estándar de ERPNext. |
| `bench --site kf.localhost clear-cache` | Necesario para que el shell tomara `default_app` y la sidebar nueva. |
| Recorrido con Playwright (login por API) | `/app`, `/desk/kontaflow-sv`, lista de DTE y alta de empresa renderizan sin errores propios; solo los avisos de `socket.io` y un 404 de recurso que `bench serve` no levanta. |
| `node --check` al JS de la bandeja | Limpio. |
| `ruff check kontaflow_sv/hooks.py` | Limpio. |
| JSON de workspace, sidebar y dock | Parsean y conservan `standard = 1`. |

Las capturas se guardaron en `/tmp/opencode/` (no se versionan).

### 14.6 Pendientes de esta capa

1. **`default_app` como código** dentro de `configurar_sitio_sv`, con vista previa e idempotencia (P0).
2. **Subida web de JSON (KF-11)**: es la acción primaria real de la bandeja. Hoy la bandeja solo explica la ingesta (P0 para la demo).
3. **Datos de demostración** en `kf.localhost` (0 empresas, 0 DTE) o usar `demo.localhost` con su contraseña; sin datos el panel no muestra cifras (P0 para la demo).
4. **Título duplicado** "KontaFlow SV" en la cabecera y en el contenido: ajustar `title` del Workspace o el bloque de encabezado (P2).
5. **Traducción del microtexto de ERPNext** con la sección nueva del glosario (P1).
6. **Commit** de la capa (5 archivos nuevos de la app más `hooks.py`) y de este documento: requiere autorización de la persona responsable (proceso).

### 14.7 Cómo reproducirlo en otro sitio

```bash
# 1. Importar los documentos estándar (workspace, sidebar y dock)
~/frappe-kf/tools/venv/bin/bench --site <sitio> migrate

# 2. Dejar KontaFlow como app por defecto (mientras no esté en configurar_sitio_sv)
~/frappe-kf/tools/venv/bin/bench --site <sitio> console
# >>> frappe.db.set_single_value("System Settings", "default_app", "kontaflow_sv")
# >>> frappe.db.commit()

# 3. Refrescar el navegador con Ctrl+Shift+R
```

Si se quiere volver atrás: `frappe.db.set_single_value("System Settings", "default_app", "")` y recargar. El workspace, el dock y la sidebar se pueden ocultar con `is_hidden = 1` sin borrarlos.

---

*Documento de asesoría. Las decisiones de §10 y el orden de §11 son propuestas para discutir con la persona responsable y el auditor antes de convertirlas en encargos.*
