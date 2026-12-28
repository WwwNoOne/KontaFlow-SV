# Tablero de KontaFlow SV

Lee primero el [contexto actual](CONTEXTO_ACTUAL.md). Los encargos al ejecutor están en [`docs/encargos/`](encargos/); el orquestador los delega con `codex exec` y registra aquí las entregas y los dictámenes de revisión. Las rondas de KF-01 a KF-03 están en el [historial](HISTORIAL_KF01_KF03.md).

## Ubicación del código (actualizado el 2026-11-19)

- **Actualización 2026-11-30:** `main` contiene KF-01 a KF-06.2 y el bench carga la app desde la carpeta de `main` (symlink `~/frappe-kf/kf-bench/apps/kontaflow_sv` y `kontaflow_sv.pth` apuntan aquí; copia previa del `.pth` apuntaba a `vivid-delphinium`). Los worktrees de `~/.claudette/workspaces/KontaFlow-SV/` ya no se usan para el bench. Texto anterior: `main` (esta carpeta) avanzó por fast-forward hasta `7f165d2` e incluye la app `kontaflow_sv` completa (KF-01 a KF-04.3). Antes solo tenía la documentación inicial (`10032fe`). No se ha hecho push: `main` va por delante de `origin/main`.
- Los worktrees siguen en `~/.claudette/workspaces/KontaFlow-SV/`. El bench (`~/frappe-kf/kf-bench`) carga la app desde `vivid-delphinium` (rama `claudette/kf-04-2-docs-review`, mismo código que `main`) mediante un symlink y `kontaflow_sv.pth`. Para que el bench use esta carpeta hay que actualizar ambos y verificarlo con `env/bin/python -c 'import kontaflow_sv;print(kontaflow_sv.__file__)'`. Es un cambio compartido y requiere autorización.
- Roles vigentes (los de [AGENTS.md](../AGENTS.md), aún sin commitear en `main`): Claude orquesta y planifica, Codex implementa y un revisor de solo lectura audita. KF-01 a KF-04.2 se hicieron con el esquema anterior (Claude implementaba y Codex revisaba).

## Orden de trabajo vigente (propuesto el 2026-12-28)

Reemplaza el orden de las secciones de abajo. Sale de las respuestas del auditor ([consulta](CONSULTA_AUDITOR_MESES_ATRASADOS.md)). **Sin commit en el árbol:** solo `docs/VISION_SISTEMA_E_IA.md`, a propósito.

**Antes de la demo, en este orden:**

| # | Tarea | Estado | Por qué va aquí |
| --- | --- | --- | --- |
| 1 | **KF-29.2**, espacio por empresa ([encargo](encargos/KF-29.md), §6 a §10) | **Publicada, `242be0a`**, 2026-12-28 (ver «KF-29.2 · Entrega y revisión») | Toca los mismos archivos que las siguientes |
| 2 | **KF-14.3a**, excedente de retención y percepción ([encargo](encargos/KF-14.3.md)) | **Publicada el 2026-12-28** (ver «KF-14.3a · Entrega y revisión») | Corrige el IVA a pagar |
| 3 | **KF-14.3b**, F-07 presentado, arrastre y modificatorias | En curso desde el 2026-12-28, con Opus 5.6 en alto | Separa el IVA de la contabilidad |
| 4 | **KF-31**, mes de cada compra y venta ([encargo](encargos/KF-31.md)) | Lista tras la 3 | Usa la modificatoria |
| 5 | **KF-32**, partida de liquidación de IVA ([encargo](encargos/KF-32.md)) | Lista tras la 3 | Si falta tiempo, puede ir después de la demo |
| 6 | **KF-14.1 parte 2b**, interfaz de la sala de impuestos ([encargo](encargos/KF-14.1.md), §9.8) | Detallada; lista tras la 4 | Muestra todo lo anterior |
| 7 | **KF-21.3**, textos en «usted» ([encargo](encargos/KF-21.3.md)) | Lista tras la 6 | Cubre también las pantallas nuevas |
| 8 | **KF-30**, datos y ensayo ([encargo](encargos/KF-30.md)) | Lista tras la 7 | Cierra la demo |

**Después de la demo** ([fichas](encargos/DESPUES-DE-LA-DEMO.md), no son encargos todavía): KF-33 (cierre del ejercicio, nueva) → KF-12 → KF-14.2 → KF-18 → KF-22 → KF-20 → KF-19 → KF-15 → KF-16 y KF-17.

**Preguntas abiertas para el auditor** (ninguna bloquea la demo): anexo 7 y F-14; código 8 del anexo 3; codificación del CSV; métodos de valuación; descuadre en partidas manuales; tributos que van al gasto; tipo de contribuyente; términos del glosario; casilla 165 y meses siguientes a una modificatoria; reserva legal ya cubierta.

## Pendiente de la sesión del 2026-12-18 (histórico, superado el 2026-12-28)

Estado al cerrar la sesión del 2026-12-18. Todo publicado en `origin/main` (KF-29.1 en `1067f09` y su anotación en el tablero). El árbol de trabajo está limpio, salvo `docs/VISION_SISTEMA_E_IA.md`, que sigue fuera a propósito.

**Terminado en la sesión del 2026-12-18.** Cada entrega pasó por encargo, Gemini, doble revisión, suite completa, mutaciones, restos y recorrido en la demo.
- **KF-14.1 parte 1**, anexos 1, 2, 3 y 5 del F-07 (`1ffb69e`). Decisiones de ese día:
  - anexo 3, columna O, sin IVA;
  - anexo 1, columna P, sin IVA;
  - CSV con nombre corto `F07_A{n}_AAAAMM.csv`.
- **KF-14.1 parte 2a**, sala de impuestos en el servidor (`9f345b2`).
- **Consulta al auditor sobre meses atrasados y cierres** (`aef28e7`). Bloquea la parte 2b.
- **KF-26**, panel del despacho (`91d4ff7`). Es el nuevo inicio de KontaFlow.
- **Decisión de la opción B para KF-29:** un solo sitio y cada empresa con su espacio cerrado. Encargo `KF-29.md`, aprobado.
- **KF-29.1**, perfiles y usuarios del despacho (`1067f09`).

**Siguiente:**
1. **KF-29.2, espacio de trabajo por empresa** (encargo §6 a §10). **Precisada el 2026-12-21** e implementada después, sin commit. Decisiones de ese día:
   - la franja muestra solo la empresa y su color; el «mes de trabajo» espera la respuesta del auditor sobre meses atrasados, pero el código queda preparado (`contexto_trabajo` con la clave `periodo` reservada, franja por segmentos, default `kf_periodo_trabajo` reservado);
   - el control es una función aparte (`verificar_empresa_trabajo`) y `_tiene_acceso` no se toca, porque la usa la validación del proveedor, que es compartido;
   - sin empresa de trabajo (consola, pruebas, `Administrator`) todo funciona como hoy; un usuario del despacho que entra sin ella debe elegirla antes de ver las pantallas de KontaFlow;
   - las pantallas de Administración y el panel no se cierran por empresa; al dar de alta una empresa pasa a ser la de trabajo de quien la crea; la migración da color a las empresas existentes.

   Contenido:
   - empresa de trabajo por usuario (`kf_empresa_trabajo`);
   - franja fija con el color de la empresa, de una paleta de 8;
   - cierre estricto en las pantallas de KontaFlow (`permission_query_conditions` y `has_permission`), salvo el panel del despacho;
   - los enlaces del panel cambian la empresa de trabajo;
   - las confirmaciones nombran la empresa.

   Los dos puntos abiertos quedaron resueltos en el encargo: las pruebas existentes no cambian porque sin empresa de trabajo no se filtra, y el Auxiliar queda filtrado sin tocar sus `Custom DocPerm`, porque los hooks son por DocType.
2. **KF-30, datos y ensayo de la demo.** Anotado de KF-29.1:
   - el usuario «Administración Demo» de `demo.localhost` no tiene perfil: asignarle Administración;
   - crear un Contador y un Auxiliar de ejemplo;
   - en desarrollo el enlace de contraseña sale sin puerto.
3. **KF-21.3**, textos de Frappe en «usted». Notas en la fase 4 del «Plan hacia la próxima demo».
4. **Esperan al auditor:**
   - ~~KF-14.1 parte 2b~~: respondido el 2026-12-28; ver «Orden de trabajo vigente»;
   - KF-14.2;
   - las demás preguntas de la lista «Preguntas para el auditor».

**Trampas aprendidas el 2026-12-18** (detalle en la memoria del orquestador):
- el script de mutaciones dejaba `.pyc` mutados cuando la mutación tenía el mismo tamaño; ya está corregido, y si una prueba falla sin motivo tras mutar hay que borrar los `__pycache__`;
- las fechas `modified` de los JSON nunca pueden quedar en el futuro;
- un `Role Profile` guardado queda bloqueado hasta 3 horas si no hay worker;
- Frappe aplica los `User Permission` a las filas hijas;
- en v17 los perfiles están en la tabla `role_profiles`;
- el recorrido en el navegador se hace con el Playwright de Node de la caché de `npx`.

## Pendiente de la sesión del 2026-12-17 (histórico, superado el 2026-12-18)

Estado al cerrar la sesión del 2026-12-17. Publicado en `origin/main` hasta `3cf0151`. **Sin commit en el árbol de trabajo:** la parte 1 de KF-14.1 (entregada por Gemini, en revisión) y estos cambios del tablero y del encargo; `docs/VISION_SISTEMA_E_IA.md` sigue fuera a propósito.

**Terminado en la sesión del 2026-12-17** (cada una con encargo, Gemini, doble revisión, suite completa, mutaciones, restos y recorrido en la demo, salvo donde se indica):
- KF-13.1c, costo de venta con inventario (`103ec9c`);
- KF-M5, la nota de crédito de venta rebaja el saldo de la venta original (`83ba826`; recorrido omitido por decisión de la persona responsable);
- KF-13.2 parte 1, libros de ventas a contribuyentes y a consumidor final (`bb2c771`);
- KF-13.2 parte 2, Excel de los libros de ventas y congelado al cerrar (`2f16463`);
- **fase 2 (ventas) completa**;
- encargo KF-14.1, anexos 1, 2, 3 y 5 del F-07 (`3cf0151`).

**Siguiente: terminar la parte 1 de KF-14.1** (ver «KF-14.1 parte 1 · Entrega y revisión», más abajo):
1. **Decidido el 2026-12-18:** anexo 3, columna O «Total de compras» **sin IVA**, como dice la guía oficial («total de las operaciones de las columnas G a la M»). Los 22 registros del anexo 3 real del despacho (octubre de 2026) y la plantilla de `~/Descargas` la llevan con IVA (O = G…M + N); el código aún la suma con IVA y se corrige en la iteración 2 (encargo ya actualizado). Comprobado el 2026-12-18: que N es el crédito fiscal lo dicen la guía, el formulario oficial `700-DGII-FR-2021-12041.xls`, el anexo del despacho y la plantilla; la única diferencia es si O incluye la N. La persona responsable agregó [`GUIA_IMPUESTOS_ANEXOS_PLANILLA_SV.md`](GUIA_IMPUESTOS_ANEXOS_PLANILLA_SV.md), un resumen de apoyo (no oficial): ante una diferencia manda el manual F-07 v14.
2. ~~Iteración 2 con Gemini~~ hecha el 2026-12-18, con una iteración 3 de pruebas; doble revisión sin bloqueantes, suite completa OK y restos borrados (ver «KF-14.1 parte 1 · Entrega y revisión»).
3. ~~Integración, mutaciones, suite completa, restos y recorrido en `demo.localhost`~~ hechos el 2026-12-18; **parte 1 publicada (`1ffb69e`)**. **Siguiente: la parte 2 de KF-14.1**, redactada el 2026-12-18 en §9 del encargo, en dos encargos: **2a, servidor** (**publicada, `9f345b2`**, 2026-12-18; ver «KF-14.1 parte 2a · Entrega y revisión») y 2b, interfaz. **La parte 2b queda en espera del auditor** desde el 2026-12-18. El flujo real del despacho trabaja meses atrasados y cierra meses viejos después de la renta, y eso puede cambiar cuándo se congela el F-07 y de dónde sale el remanente. Ver [`CONSULTA_AUDITOR_MESES_ATRASADOS.md`](CONSULTA_AUDITOR_MESES_ATRASADOS.md), con la propuesta de separar el cierre del IVA (con el acuse) del cierre contable y las preguntas. Decisiones de la persona responsable (2026-12-18):
   - la sala de impuestos vive en el formulario del período (sección «Impuestos (F-07)»), sin página aparte;
   - el remanente del mes anterior se toma del período anterior cerrado; si no lo hay, lo indica el contador y queda en la bitácora;
   - el acuse no se exige para declarar, pero sin él no se cierra el período;
   - el resumen calcula débito, crédito, remanente e IVA del mes; retenciones y percepciones solo como información hasta que confirme el auditor.

## Pendiente de la sesión del 2026-12-14 (histórico, superado el 2026-12-17)

Estado al cerrar la sesión del 2026-12-14. Todo publicado en `main` y `origin/main`, con el árbol de trabajo limpio. **La fase 1 del «Plan hacia la próxima demo» está completa.**

**Terminado en la sesión del 2026-12-14** (cada una con encargo, Gemini, doble revisión, suite completa, mutaciones, restos y navegador):
- KF-05-6.1, clasificación del anexo 3 por proveedor y empresa (`8d7d3b4`);
- KF-05-6.2, clasificación en la bandeja y columnas Q, R, S y T del libro (`2d346ba`);
- KF-04.4.1, libro de compras definitivo y cierre verificado del período (`9c4e5f7`);
- KF-M3, menores de KF-09 a KF-10.3, KF-05-6 y KF-04.4.1 (`473b590`);
- KF-04.4.2, diálogo de verificación y confirmación en tres pasos antes de declarar y cerrar (`6f9d4fc`).

Antes, el 2026-12-10: KF-09 (`c4ee068`), KF-10.1 (`1b0576a`), KF-10.2 (`d5b098d`) y KF-10.3 (`7e9fe79`).

**Pendiente, en orden:**
1. **`demo.localhost` desplegado el 2026-12-16** (copias `20261216_093030` antes del `migrate` y `20261216_094123` antes de borrar).
   - Por decisión de la persona responsable se eliminaron «Comercial Demo» y «Distribuidora Ensayo», con sus 28 DTE y todos sus datos.
   - Quedan tres empresas ficticias, una por tamaño de contribuyente: Gasolinera (mediano), Tienda (otro, pequeña) y Carnitas (grande, con inventario perpetuo).
   - Cada una tiene su propio catálogo y su clasificación por defecto Q/R/S/T. Las tres se dieron de alta desde la página «Alta de empresa SV» en el navegador (Playwright), con 7 de 7 pasos.
   - Detalle, catálogos y capturas en `KF_Workspace/demo/` (`GUION_DEMO.md`, fuera del repo). Todavía no tienen DTE cargados.
   - **Hallazgos del alta, resueltos en KF-M4** (`6159cf4`; ver «KF-M4 · Entrega y revisión»):
     - (a) Con `bench serve` y sin worker, cada alta con catálogo deja unos 200 trabajos `delete_dynamic_links`. Al pasar de 600 en la cola compartida, guardar la empresa falla («Demasiados trabajos en segundo plano en cola»). En la demo hace falta un worker. `kf.localhost` acumula 450 trabajos sin procesar.
     - (b) En el paso 3 no se proponen «IVA percibido (1 %)» ni «IVA retenido a favor (1 %)» aunque existan cuentas con esos nombres. Si no se asignan a mano, las plantillas de percepción y retención se omiten en silencio, con solo una advertencia.
     - (c) La ficha del paso 1 muestra los códigos del catálogo (`CAT-019-47300`, `CAT-012-06`) en lugar de su descripción.
2. **Fase 2, ventas: completa el 2026-12-17.**
   - **KF-13.1** (ventas desde los DTE emitidos por el sistema del cliente, sin emisión propia): publicada. 13.1a `a326160`, 13.1b `9a3da8e` y 13.1c `103ec9c`.
   - **KF-M5** (la 05 rebaja el saldo de la venta original): publicada (`83ba826`, 2026-12-17). Encargo [`KF-M5.md`](encargos/KF-M5.md).
   - **KF-13.2** (libros de ventas a contribuyentes y a consumidor final): encargo [`KF-13.2.md`](encargos/KF-13.2.md), redactado el 2026-12-17, en dos partes. **Parte 1 publicada (`bb2c771`, 2026-12-17)**; **parte 2 publicada (`2f16463`, 2026-12-17)**; **KF-13.2 completa** (ver «KF-13.2 parte 2 · Entrega y revisión»). Decisiones de la persona responsable del 2026-12-17:
     - consumidor final: una fila por día, como el formato del despacho;
     - columna «IVA percibido (1 %)» junto a la retención;
     - los libros de ventas se congelan al cerrar el período, igual que el de compras, en la parte 2.
   - Una 05 cuya venta original no está en KontaFlow queda como saldo a favor del cliente, con aviso (decisión del 2026-12-17).
3. **Fase 3: KF-14.1**, anexos 1, 2, 3 y 5 del F-07: encargo [`KF-14.1.md`](encargos/KF-14.1.md), redactado el 2026-12-17, en dos partes (1: los cuatro anexos con validación, reporte, CSV y Excel de revisión; 2: sala de impuestos, estados, acuse y congelado). **Parte 1 entregada el 2026-12-17, en revisión** (ver «KF-14.1 parte 1 · Entrega y revisión»).
   - Fuente: «Manual de usuario para la carga de archivo de los anexos», F-07 v14 (Hacienda, 31/01/2025), y el formulario `700-DGII-FR-2021-12041.xls` (encabezados). Las plantillas CSV y el «manual técnico» de `~/Descargas` no se usan: el manual técnico contradice al oficial (códigos de documento y columnas del anexo de compras).
   - Decisiones de la persona responsable (2026-12-17): seguir el manual oficial **al pie de la letra: el portal no acepta variantes** (los anexos del despacho con guiones y otro orden no sirven de modelo); tipo de operación (Renta) de las ventas automático según los importes y tipo de ingreso por empresa (campo nuevo `kf_renta_tipo_ingreso`; 7 o 9 en las exportaciones); CSV para el portal y Excel de revisión; anexos primero y sala de impuestos después.
   - Comprobado contra los anexos reales del despacho (solo forma y aritmética, sin copiar datos): el total incluye el IVA (anexo 1: P = J…O; anexo 3: O = G…M + N) y no hay negativos. **Superado el 2026-12-18:** el anexo 3 (O) y el anexo 1 (P) van sin IVA.
4. **Fase 4:**
   - KF-26, panel del despacho;
   - KF-29, usuarios y empresas del despacho; ya tiene anotados la cuenta de gasto por empresa (los roles de Contabilidad solo leen Supplier) y que Accounts User no puede eliminar facturas de compra;
   - KF-30, datos y ensayo de la demo.
5. **Para KF-21.3 (traducción)**, notas de KF-M3:
   - literales `MENSAJE_LOTE_*` duplicados;
   - variables pasadas a `_()` en `clasificacion/servicio.py` (~280 y ~287);
   - `MENSAJE_CLASIFICACION_MANUAL_NO_SUSTITUYE` sin traducir en `clasificacion/lote.py`;
   - cerrar `frappe.confirm` con la X o con Escape, sin verificar;
   - `cuenta_gasto_proveedor` sin llamada desde el JS.
6. **KF-14.2** espera al auditor. **Preguntas para el auditor:**
   - meses atrasados, partida de cierre, renta y cierre del IVA frente al cierre contable: las siete preguntas de [`CONSULTA_AUDITOR_MESES_ATRASADOS.md`](CONSULTA_AUDITOR_MESES_ATRASADOS.md) (2026-12-18; bloquea KF-14.1 parte 2b);
   - las cuatro de «Plan hacia la próxima demo»;
   - el plazo de traslado de un DTE (art. 64 de la Ley de IVA; hoy, el mes de emisión y los tres siguientes, `PLAZO_MESES_TRASLADO`).
   - codificación del CSV de los anexos: KontaFlow genera Windows-1252 con CRLF (lo que produce Excel en Windows). ¿Es la que usa el despacho?
7. **Entorno.**
   - Al empezar, MariaDB y Valkey pueden estar caídos (`~/frappe-kf/tools/arrancar-servicios.sh`, en segundo plano).
   - gossipcat sigue desconectado: las revisiones de diciembre no están en su panel.
   - Gemini (`agy`) en modo `plan` no lee archivos fuera del repositorio salvo que la configuración lo permita con `read_file(<carpeta>)`, sin `/**`.
   - Gemini (`agy`) en modo sin interfaz deniega cualquier comando no permitido y termina sin cambios. El encargo debe decirle qué comandos puede usar y que liste y busque con sus herramientas de lectura.
   - Después de cambiar un JS, ejecutar `bench --site kf.localhost clear-cache` antes de probarlo en el navegador.

## Pendiente de la sesión del 2026-12-10 (histórico, superado el 2026-12-14)

Estado al cerrar la sesión del 2026-12-10. Todo publicado en `main`; árbol de trabajo limpio. Publicadas el 2026-12-10:
- KF-09, proveedor desde el DTE (`c4ee068`);
- KF-10.1, vista previa de la partida (`1b0576a`);
- KF-10.2, factura de compra en borrador y control antes de contabilizar (`d5b098d`);
- KF-10.3, aprobación en lote desde la bandeja (`7e9fe79`).

Antes, el 2026-12-08: KF-M1 (`7412f1d`), KF-25.1 (`9fa8e6a`), KF-25.2 (`ec7319d`), KF-11 (`73c7d2e`), KF-27.1 (`72b9783`), KF-27.2 (`5f9089e`), KF-M2 (`b5b7014`) y KF-08.1b (`6ebe73e`).

1. **Siguiente: KF-05-6** (clasificación del anexo 3, columnas Q/R/S/T), sin encargo todavía. Redactarlo y lanzarlo con el mismo ciclo: encargo → Gemini → verificación (suite, mutación, restos) → doble revisión → navegador → commit con autorización.
2. **Faltan 8 tareas para la demo:**
   - fase 1: KF-05-6 y KF-04.4 (libro de compras definitivo);
   - fase 2: KF-13.1 y KF-13.2 (ventas);
   - fase 3: KF-14.1 (sala de impuestos, anexos 1, 2, 3 y 5);
   - fase 4: KF-26, KF-29 y KF-30.
3. **Menores acumulados**: **KF-M3 hecha y publicada** (`473b590`, 2026-12-14; encargo [`KF-M3.md`](encargos/KF-M3.md); ver «KF-M3 · Entrega y revisión») con los de KF-09, KF-10.1, KF-10.2, KF-10.3, KF-05-6 y KF-04.4.1; va antes de KF-04.4.2 por decisión de la persona responsable. Para KF-29 quedan anotados: la cuenta de gasto por empresa (los roles de Contabilidad solo leen Supplier) y que Accounts User no puede eliminar facturas de compra.
4. **Para el auditor:** las cuatro preguntas de «Plan hacia la próxima demo» y el plazo de traslado de un DTE (art. 64 de la Ley de IVA; hoy el mes de emisión y tres siguientes, `PLAZO_MESES_TRASLADO`).
5. **Entorno:**
   - al empezar, MariaDB y Valkey pueden estar caídos (`~/frappe-kf/tools/arrancar-servicios.sh`, en segundo plano);
   - gossipcat se desconectó en esta sesión: las revisiones del 2026-12-10 no quedaron en su panel.

## Pendiente para la próxima sesión (pausa del 2026-11-20, segunda)

Estado al **2026-11-30**: KF-06.2, los menores de KF-06.1 y KF-04-R están **cerradas y commiteadas en `main`**. La lista de abajo es el historial de la pausa anterior; lo vigente son «Deudas abiertas» y el encargo `KF-07.md`. Texto de la pausa del 2026-11-20: **KF-06.2 entregada y con doble revisión aprobada, sin commit**, y las observaciones menores de KF-06.1 hechas en una rama aparte, también con doble revisión aprobada y sin commit. Falta cerrar ambas y recorrer Desk. Detalle en «KF-06.2 · Entrega y revisión» y «Menores de KF-06.1 · Entrega y revisión».

1. **HECHO el 2026-11-30 (sin commit):** menores acumulados aplicados. En `kf-06-1-menores`: mensaje de rechazo con el valor original y dos pruebas nuevas (20 unitarias de `TestNotasV4` en verde, ruff limpio). En `vivid-delphinium`: docstring de `exportar_libro_compras` actualizado. Texto original del pendiente:
   - Rama `kf-06-1-menores`: en `kontaflow_sv/ingesta/dte_compra.py:~398` mostrar `it["numeroDocumento"]!r` (valor original) en el mensaje de rechazo; añadir la prueba del espacio solo en `documentoRelacionado` (ítem `"00017"` contra relacionado `"00017 "`).
   - `vivid-delphinium` (KF-06.2): docstring de `kontaflow_sv/api.py:18` dice «borradores de CCF»; debe decir que incluye 03, 05 y 06.
2. **HECHO el 2026-11-30 (orquestador, sobre `kf.localhost`):** línea base verde (vista previa 16, consulta 15, signos 3, reporte 12, exportación 15 con unitarias). Las tres mutaciones fueron detectadas: (1) vista previa sin signo → falla `vista_previa` y `reporte`; (2) quitar el 06 de `TIPOS_DTE` → fallan `vista_previa`, `consulta` y `reporte`; (3) totales con `float` → fallan `vista_previa` (5) y `reporte` (8). Archivos restaurados con hash idéntico al previo. Pendiente original: Sol pidió evidencia de las siete mutaciones del encargo (Codex las reportó 7/7, cuatro con pruebas puras y tres con un adaptador SQLite, no con el sitio real). Correr al menos las tres que requieren Frappe (vista previa sin signo, quitar el 06 de `TIPOS_DTE`, suma con `float`) sobre `kf.localhost` y registrar el resultado.
3. **HECHO el 2026-11-30 (orquestador):** recorrido en Desk con `playwright-core` y el Chromium en caché (el MCP de Playwright no conectó), con `bench serve` y datos ficticios (CCF 03 ×2, NC 05, ND 06; empresas A y B; usuario Accounts User limitado a A). Resultados: vista previa con `tipo_dte` y `documento_relacionado`; NC −100,00 / IVA −12,00 y ND +100,00 / IVA +12,00; total 300,00 gravadas y 38,00 IVA; el XLSX descargado coincide (TOTAL 300 / 38 / 338, NC en negativo); período vacío `2026-10` muestra «No hay borradores del Libro de Compras…» y exportar no sale del reporte; el enlace abre el borrador en estado Borrador en el panel lateral; el usuario limitado ve la empresa A, recibe `PermissionError` en la B y HTTP 403 al exportarla. Truco usado: Desk redirigía a `setup-wizard/0`; se puso `is_setup_complete=1` en `frappe` y `kontaflow_sv` solo durante la prueba y se devolvió a 0 (sin completar el asistente, por lo que KF-04-R sigue abierta). Datos ficticios eliminados (0 empresas, 0 DTE). Sin recorrer aún en Desk: ingesta de NC y ND (se probó por API y consola). Texto original del pendiente: **Recorrido en Desk con Playwright** de KF-06.2 (vista previa con 03, 05 y 06, columnas `tipo_dte` y `documento_relacionado`, descarga, período vacío con el mensaje nuevo, usuario limitado) y, de paso, una NC y una ND ingeridas (pendiente de KF-06.1).
4. **Suite completa de la rama `kf-06-1-menores`** en `kf.localhost`. Nunca dos suites a la vez. El bench carga la app desde `vivid-delphinium`: para probar la rama de menores hay que integrarla primero o apuntar el bench (cambio compartido, requiere autorización). Las 18 unitarias de `test_notas_v4.py` ya pasan con el worktree en `sys.path`.
5. **HECHO el 2026-11-30:** la persona responsable autorizó los commits. En `main`: `3c77353` (KF-06.1-M, cherry-pick de `8b69db2`) y `3fd4bcb` (KF-06.2, cherry-pick de `488bbcf` en `vivid-delphinium`). Sin push. Texto original: **Autorización de la persona responsable** para commitear: KF-06.2 en `vivid-delphinium` (luego `cherry-pick` a `main`) y la rama `kf-06-1-menores` (integrar en `main`). Sin push.
6. **Deudas abiertas (2026-11-30):** la duda de las referencias repetidas se resolvió con la opción B (se guarda una sola, KF-06.3); KF-04-R cerrada; los menores de KF-04.3 y KF-05-3 atendidos solo en la guarda de doble clic y el indicador rojo, el resto se descarta (prueba de `dxfId`, prueba automatizada del JS y regex del `filename`, sin efecto real); KF-07 con encargo en borrador y tres decisiones pendientes; push de `main` autorizado el 2026-11-30.
7. **Riesgos del entorno:** el ejecutor en sandbox no puede correr la suite de Frappe (`logs/bench.log` de solo lectura): la ejecuta el orquestador. No ejecutar dos suites a la vez sobre `kf.localhost`. Al empezar, MariaDB y Valkey pueden estar caídos: `setsid nohup bash ~/frappe-kf/tools/arrancar-servicios.sh > /tmp/servicios.log 2>&1 < /dev/null &`. Los subagentes Sonnet no tienen `frappe` en su entorno: usan `/home/miranda/frappe-kf/tools/venv/bin/ruff` y el python del bench (`kf-bench/env/bin/python`, `frappe.init('kf.localhost')` con el worktree en `sys.path`).

## Tareas

| ID | Responsable | Estado | Entrega |
| --- | --- | --- | --- |
| KF-01 / KF-01-R | Claude / Codex | Hecha | Entorno local y app base sobre Frappe y ERPNext. |
| KF-02 / KF-02-R | Claude / Codex | Hecha | Ingesta de CCF v3 en borrador. |
| KF-03 / KF-03-R | Claude / Codex | Hecha | Ingesta de CCF v4 y convivencia con v3. El mismo código en otra versión de la misma empresa reporta conflicto y conserva el primer borrador. |
| KF-04.1 | Claude | Hecha (aprobada por la persona responsable el 2026-11-09; Codex la cubre en KF-04-R) | Consulta de borradores por empresa y mes con permisos y orden estable: `kontaflow_sv/libro_compras/consulta.py`. |
| KF-04.2 | Claude | Hecha | Filas, advertencias y totales exactos para la vista previa: `kontaflow_sv/libro_compras/vista_previa.py`. Revisada por Codex en `668659f`. |
| KF-04.3 | Codex (ejecutor) | Hecha (commit `7f165d2`; dos revisiones sin defectos y suite completa en verde el 2026-11-19) | Reporte en Frappe Desk con filtros, totales y enlace al borrador: `kontaflow_sv/kontaflow_sv/report/vista_previa_del_libro_de_compras/` y `kontaflow_sv/tests/test_libro_compras_reporte.py`. |
| KF-05 | Codex Sol 6.2 (ejecutor) | Hecha (commit `5a674bf` en `vivid-delphinium`, 2026-11-20; doble revisión sin defectos bloqueantes, recorrido en Desk y XLSX abierto en una hoja de cálculo) | Exportación a Excel del Libro de Compras de CCF sobre la plantilla contable `docs/formato-libros-contables.xlsx` (hoja `LibroCompras`). Ver «KF-05». |
| KF-05-3 | Codex Sol 6.2 (ejecutor) | Hecha, aprobada por la doble revisión (2026-11-19); commit `5a674bf` junto con KF-05 | Período vacío sin salir de Desk, formato condicional de duplicados con más de 35 filas y pluralización de la nota. La fila de TOTAL no cambia. Encargo [`KF-05-3.md`](encargos/KF-05-3.md). |
| KF-05-R | sonnet-reviewer + Codex Sol 6.2 (doble revisión) | Hecha (2026-11-20). Rondas 1 y 2 y KF-05-3 cerradas; recorrido en Desk y XLSX abierto en una hoja de cálculo por la persona responsable | Revisar columnas, signos, totales exactos, permisos y el archivo generado. |
| KF-06.1 | Codex Sol 6.2 (ejecutor) | Hecha (2026-11-20; commit `60bc1d3` en `vivid-delphinium`, `f9ec664` en `main`; doble revisión: Sonnet aprueba, Sol pide iteración 3 por el recorte de espacios en referencias, aprobada por la persona responsable con ese punto como tarea posterior; suite 102 unitarias y 117 de integración en verde) | Ingesta de notas de crédito (05) y débito (06) v4 como borradores, con documento relacionado; importes en positivo. Encargos [`KF-06.md`](encargos/KF-06.md) y [`KF-06-2.md`](encargos/KF-06-2.md). |
| KF-06.2 | Codex Sol 6.2 (ejecutor) | Hecha (2026-11-30; commit `3fd4bcb` en `main`, `488bbcf` en `vivid-delphinium`; doble revisión aprobada, siete mutaciones y recorrido en Desk verificados por el orquestador) | Consulta, vista previa y exportación a Excel de 05 y 06 con la matriz de signos de «KF-05». Encargo [`KF-06.2.md`](encargos/KF-06.2.md). |
| KF-06.1-M | sonnet-implementer ×5 (low) | Hecha (2026-11-30; commit `3c77353` en `main`, `8b69db2` en la rama `kf-06-1-menores`) | Los cinco menores de KF-06.1 más el mensaje de rechazo con el valor original y la prueba del espacio solo en `documentoRelacionado`. |
| KF-06.3 | Claude (orquestador) | Hecha (2026-11-30) | Referencias repetidas deduplicadas al ingerir 05 y 06; botón de exportar con guarda contra doble clic y advertencias en rojo en el reporte. |
| KF-05-4 | Codex Sol 6.2 (ejecutor) | Hecha (2026-11-30; commit `7b1abb5` en `main`; doble revisión y archivo comprobado en una hoja de cálculo por la persona responsable) | Exportación a la plantilla nueva `LibroCompras` A:AE para 03, 05 y 06: datos como valores exactos, fórmulas vivas en N.º, O y totales, fila de control que avisa de ediciones a mano y resaltado de duplicados. Encargo [`KF-05-4.md`](encargos/KF-05-4.md). |
| KF-05-5 | Gemini (ejecutor) | Hecha (2026-11-30; commit `41a35f1` en `main`); doble revisión aprobada (Sonnet y Gemini low); suite 135 unitarias y 128 de integración en verde; migración aplicada en `kf.localhost`. Encargo [`KF-05-5.md`](encargos/KF-05-5.md) | Guarda `descuGravada`, `descuExenta` y `descuNoSuj` del CCF; vista previa y J/G del libro netas de descuento global (decisión de la persona responsable). |
| KF-07 | Codex Sol 6.2 (ejecutor) | Hecha (2026-11-30; commit `2c43d75` en `main`; doble revisión con iteración 2; suite 127 unitarias y 126 de integración en verde; migración aplicada). Recorrido en Desk con un 14 hecho el 2026-11-30 (ver «KF-07 · Recorrido en Desk») | Factura de sujeto excluido (14) v2: ingesta como borrador (empresa = emisor, proveedor = receptor, normalizado a `emisor_*`/`receptor_*`), vista previa con «Compras a sujetos excluidos» separada de las gravadas, y exportación con Q = `subTotal`, AB = `reteRenta`, AC, E/F/AE. Encargo [`KF-07.md`](encargos/KF-07.md). |
| KF-07-1 | Gemini (ejecutor) | Hecha (2026-11-30; commit `5cfe791` en `main`); doble revisión aprobada; recorrido en Desk hecho; suite 137 unitarias y 128 de integración en verde. Encargo [`KF-07-1.md`](encargos/KF-07-1.md) | Formulario: etiquetas de proveedor y empresa normalizadas; columna `compra` en los ítems del 14 en lugar de `venta_gravada`; `depends_on` en la fila del ítem. |
| KF-07-2 | Gemini (ejecutor) | Hecha (2026-11-30; commit `24ad35c` en `main`); doble revisión aprobada e iteración 2; suite 142 unitarias y 128 de integración en verde. Encargo [`KF-07-2.md`](encargos/KF-07-2.md) | Deudas 2 y 3 de KF-07: advertencia si la `compra` de un ítem del 14 no cuadra y si el DUI o NIT del proveedor no tiene formato. Deuda 4 cerrada (la persona responsable deja «Retención de renta» para todos los tipos); deuda 5 cerrada (confirmación); deuda 1 cerrada (ver «KF-07 · Deuda 1»). |
| KF-03-1 | Gemini (ejecutor) | Hecha (2026-11-30; commit `4c74361` en `main`); doble revisión aprobada; suite 152 unitarias y 129 de integración en verde; muestra real 69 de 69. Encargo [`KF-03-1.md`](encargos/KF-03-1.md) | Aceptar el DTE envuelto en `dteJson` (sobre de exportación de algunos sistemas, con firma y respuesta de Hacienda): desenvolver y procesar el DTE interior con las mismas reglas. Es el único CCF v3 de la muestra que hoy se rechaza (68 de 69 aceptados). Soporte de versiones: la persona responsable confirma que los CCF v1 y v2 ya no circulan; se mantienen solo v3 y v4. |
| KF-04-R | Revisor | Hecha (cerrada el 2026-11-30 por decisión de la persona responsable) | El recorrido en Desk se hizo sin completar el asistente inicial (indicador `is_setup_complete` de `frappe` y `kontaflow_sv` en 1 solo durante la prueba) y cubrió filtros, totales, advertencias, enlace, período vacío y usuario limitado. No se probó el flujo de un usuario nuevo con el asistente completo. |
| KF-08.1 | Gemini (ejecutor) | Hecha (2026-11-30; commit `6a2630a` en `main`); doble revisión aprobada; suite 163 unitarias y 133 de integración en verde; 939 registros sincronizados en `kf.localhost`. Encargo [`KF-08.1.md`](encargos/KF-08.1.md). Pendientes menores en «KF-08.1 · Entrega y revisión» | Catálogos de Hacienda como DocTypes con datos instalables (CAT-002, 012, 013 con los municipios de 2024, 014, 015, 019, 022). |
| KF-08.2 | Gemini (ejecutor) | Hecha (2026-12-01; commit `fb43b0b` en `main`); dos iteraciones con doble revisión aprobada; suite 180 unitarias y 140 de integración en verde; recorrido en Desk. Encargo [`KF-08.2.md`](encargos/KF-08.2.md) | Campos fiscales SV en Company, Supplier y Customer (NRC, actividad CAT-019, tipo de contribuyente, tipo de documento CAT-022, departamento y municipio), como campos propios de la app. **Proveedores y clientes compartidos entre empresas** (decisión de la persona responsable, 2026-12-01). |
| KF-08.3 | Gemini (ejecutor) | **Hecha** (2026-12-01; commit `55d2097` en `main`). Tres iteraciones, doble revisión aprobada, suite en verde e importación real verificada. Encargo [`KF-08.3.md`](encargos/KF-08.3.md); ver «KF-08.3 · Entrega y revisión» | Catálogo de cuentas **propio de cada empresa** (confirmado por el auditor): **importador desde Excel** (`id_cuenta`, `nombre_cuenta` y, si viene, `categoria`), con la jerarquía deducida por prefijo del código. Debe admitir niveles de 1, 2, 4, 6, 8 y 10 dígitos y catálogos que repiten una cuenta rellenada con ceros (`1100`, `110000`, `11000000`, `1100000000`). Cuenta de grupo o de detalle según tenga hijas. Plantilla base SV opcional para empresas sin catálogo. |
| KF-08.4 | Gemini (ejecutor) | **Hecha** (2026-12-07; publicada, `eb84c69`). Tres iteraciones; la iteración 3 (marca `kf_plantilla_kontaflow`, no toca plantillas ajenas ni deshabilitadas, diferencias en la vista previa, savepoint) tiene doble revisión **APROBADA** (Sonnet low y Gemini low, solo notas menores); suite completa en verde el 2026-12-07 (152 + 125 unitarias y 185 de integración, con esquemas), `ruff` limpio y el sitio sin restos de prueba. Ver «KF-08.4 · Entrega y revisión». Encargo [`KF-08.4.md`](encargos/KF-08.4.md) | Plantillas de impuestos y categorías fiscales SV (IVA 13 %, exento, no sujeto, exportación 0 %, retención 1 %, percepción 1 %, renta 10 %, FOVIAL, COTRANS). IVA 13 %, pago a cuenta 1,75 %, retención 1 % y renta 10 % ya confirmados por el material del auditor. |
| KF-08.5 | Claude (planifica) | **Hecha** (2026-12-07): sus tres partes (08.5a, 08.5b y 08.5c) están cerradas. Dividida el 2026-12-07 por decisión de la persona responsable | Alta de empresa SV reproducible, sin consola y sin pasar el asistente a mano. **Hallazgos de KF-08.4 (2026-12-04):** el sitio no tiene años fiscales (hay que crearlos por empresa); con inventario perpetuo activo ERPNext exige la cuenta «Stock Received But Not Billed» aun sin artículos de inventario, así que las empresas **sin inventario** (las pequeñas) deben tenerlo **desactivado**; las listas de precios estándar y la moneda global del sitio están en INR y arrastran las facturas a INR; ERPNext **exige la cuenta de redondeo** de la empresa para guardar cualquier factura (en KF-08.6 es opcional y el catálogo de Vértice no tiene candidata): el alta debe asignarla o crearla. **Redondeo (auditor, 2026-12-07):** dejar `round_row_wise_tax = 0` y desactivar el total redondeado (`disable_rounded_total`) como código; la cuenta de redondeo se asigna porque ERPNext la exige, pero no debe recibir movimientos (ver «Respuesta del auditor sobre el redondeo»). |
| KF-08.5a | Gemini (ejecutor) | **Hecha** (2026-12-07; publicada, `558985c`). Cuatro iteraciones, doble revisión aprobada, suite completa en verde con el sitio configurado; probada en un sitio nuevo desechable (Desk abre sin asistente) y aplicada en `kf.localhost`. Ver «KF-08.5a · Entrega y revisión». Encargo [`KF-08.5a.md`](encargos/KF-08.5a.md) | **Configuración SV del sitio por código**, una vez por sitio, idempotente, con vista previa y solo `System Manager`: país, `es-SV`, `America/El_Salvador`, `dd-mm-yyyy`, USD, **redondeo comercial** (decisión del 2026-12-07), total redondeado desactivado, IVA sin redondeo por fila, datos base de ERPNext en español, listas de precios en USD, modos de pago `Banco` y `Caja chica`, años fiscales enero-diciembre para todas las empresas y **asistente marcado como completado** sin ejecutarlo. |
| KF-08.5b | Gemini (ejecutor) | **Hecha** (2026-12-07; publicada, `b4e7788`). Una iteración, doble revisión aprobada, suite completa en verde; recorrido completo hasta `completa = True` con factura de compra en borrador. Ver «KF-08.5b · Entrega y revisión». Encargo [`KF-08.5b.md`](encargos/KF-08.5b.md). Cuenta de redondeo por defecto: papel «Gastos por clasificar» o la que elija el contador (decisión de la persona responsable, 2026-12-07); empresa creada con el catálogo estándar y reemplazada con KF-08.3 | **Alta de empresa por API** con lista de pasos y su estado: crear la `Company` (USD, El Salvador, campos fiscales de KF-08.2, inventario perpetuo **desactivado** salvo que se pida), importar el catálogo (KF-08.3), cuentas de enlace (KF-08.6), IVA crédito (KF-08.7), **cuenta y centro de costo de redondeo** (sin movimientos, por la regla del descuadre), impuestos (KF-08.4) y cuentas de `Banco` y `Caja chica` en sus modos de pago. |
| KF-08.5c | Gemini (ejecutor) | **Hecha** (2026-12-07; publicada, `565eecd`). Dos iteraciones, doble revisión aprobada, recorrido en el navegador hasta «Alta completa» y suite completa en verde (152 unitarias, 197 de integración y 168 sin categoría). Ver «KF-08.5c · Entrega y revisión». Encargo [`KF-08.5c.md`](encargos/KF-08.5c.md). Diseño elegido por la persona responsable: lista de pasos con panel, y aviso «Alta SV: N de 7 · Continuar» en el formulario de la empresa | **Página guiada «Alta de empresa SV»** en Desk que recorre los pasos de 08.5b con vista previa en cada uno. Absorbe **KF-08.3b** (subir el catálogo) y **KF-08.6b** (proponer y asignar las cuentas SV). |
| KF-08.6 | Gemini (ejecutor) | **Hecha** (2026-12-04; commit `fea8cb5` y el siguiente con las iteraciones 3 y 4 de las cuentas de IVA). Cuatro iteraciones, doble revisión aprobada, suite en verde; propuesta probada con el catálogo real. Ver «KF-08.6 · Entrega y revisión». Encargo [`KF-08.6.md`](encargos/KF-08.6.md). Resuelve también el menor 1 de KF-08.2 (registro único de campos `kf_`) | **Cuentas de enlace por empresa**: qué cuenta del catálogo es Proveedores (CxP), Clientes (CxC), IVA crédito fiscal, IVA débito a contribuyentes y a consumidor final, IVA retenido y percibido, retención de renta, pago a cuenta, Banco, Caja chica, Inventario, Costo de venta y «Gastos por clasificar». Las partidas automáticas usan solo estas cuentas. |
| KF-08.7 | Gemini (ejecutor) | **Hecha** (2026-12-04; commit siguiente a `c081996`). Dos iteraciones, doble revisión aprobada, suite en verde; opciones probadas con el catálogo real. Ver «KF-08.7 · Entrega y revisión». Encargo [`KF-08.7.md`](encargos/KF-08.7.md) | **Crear la cuenta «IVA crédito fiscal»** cuando el catálogo no la tiene: como cuenta de mayor `1106`/`1107` o como subcuenta de «Pagos anticipados» o «Impuestos por recuperar» (decisión de la persona responsable), con vista previa y asignación al papel `iva_credito`. |
| KF-23 | Gemini (ejecutor) | **Hecha** (2026-12-07; encargo [`KF-23.md`](encargos/KF-23.md); ver «KF-23 y KF-21.2 · Entrega y revisión»; aplicada en `demo.localhost`) | **Capa de navegación de la auditoría**: workspace «KontaFlow SV», barra lateral en español, riel, logo y bandeja de DTE sin «Agregar» (`AUDITORIA_MODULOS_E_INTERFACES.md` §14; hoy instalada en `kf.localhost`, sin commitear y sin revisión). Antes de integrarla: «Mi mes» pasa a «Inicio» hasta que exista el panel del despacho (KF-26); quitar el enlace repetido al libro de compras; fechas `modified` de los JSON sin adelantar; `default_app = kontaflow_sv` como código dentro de `configurar_sitio_sv`, con vista previa e idempotencia, en lugar de fijarlo a mano. Doble revisión, suite y aplicación en `demo.localhost`. |
| KF-21.2 | Gemini (ejecutor) | **Hecha** (2026-12-07; encargo [`KF-21.2.md`](encargos/KF-21.2.md); ver «KF-23 y KF-21.2 · Entrega y revisión») | **Tono «usted» y microtexto** (decisión de la persona responsable, 2026-12-07). Todos los mensajes de la app en usted: hoy el alta mezcla «Elige una empresa» y «¿Desea crear…?». Los mensajes del servidor sin nombres técnicos: la etiqueta del papel en lugar de `proveedores` o `Company.default_payable_account`. Tipos raíz en español (Activo, Pasivo, Patrimonio, Gastos, Ingresos). Sección «Microtexto de interfaz» en el glosario y traducción de los textos de ERPNext 17 que salen en inglés o mal concordados («Ningún Empresa creado», «A legal entity with its own books…»). Selector de empresa del alta más ancho. |
| KF-08.1b | Gemini (ejecutor) | **Hecha y publicada** (`6ebe73e`) (2026-12-08; ver «KF-08.1b · Entrega y revisión»; encargo [`KF-08.1b.md`](encargos/KF-08.1b.md)). Decisión del 2026-12-08: el distrito se filtra **por departamento** (el catálogo oficial agrupa los 262 distritos por departamento y no trae su municipio nuevo) | **CAT-008 Distrito** en los catálogos de Hacienda y campo distrito en Company, Supplier y Customer, filtrado por municipio. La recepción de DTE v4 ya funciona y lee el distrito (`test_dte_compra_parser_v4`); hace falta para guardar la dirección completa del proveedor que crea KF-09. Los demás catálogos 2.0 (CAT-023, 027, 028, 033) solo hacen falta para emitir, que queda fuera. |
| KF-25 | Gemini (ejecutor) | **KF-25.1 hecha (`9fa8e6a`); KF-25.2 hecha y publicada (`ec7319d`)** (2026-12-08; ver «KF-25.2 · Entrega y revisión»; ver «KF-25.1 · Entrega y revisión»; encargo [`KF-25.md`](encargos/KF-25.md)). Decisiones del 2026-12-08: un DTE de un mes declarado o cerrado entra al primer período posterior abierto, marcado «fuera de período»; al cerrar se bloquea ERPNext con su `Accounting Period`. KF-25.2 (libro por período) va después | **Período contable**: `KontaFlow Período` (empresa + año + mes, único) con estados Abierto → En revisión → Declarado → Cerrado, checklist calculado (compras revisadas, ventas cargadas, libros y anexos generados), totales congelados al cerrar y reapertura con motivo y bitácora. Un período cerrado no admite documentos nuevos; un DTE atrasado entra marcado «fuera de período». La bandeja, los libros y el F-07 se eligen por período en lugar de escribir `AAAA-MM`. |
| KF-27 | Gemini (ejecutor) | **Hecha: KF-27.1 (`72b9783`); KF-27.2 publicada (`5f9089e`)** (2026-12-08; ver «KF-27.2 · Entrega y revisión»; ver «KF-27.1 · Entrega y revisión»; encargo [`KF-27.md`](encargos/KF-27.md)). Decisiones del 2026-12-08: mover un DTE solo entre su mes de emisión y tres meses después (pendiente de confirmar con el auditor, art. 64 de la Ley de IVA); descartar y restaurar solo Accounts Manager; el original se descarga desde el registro, sin adjunto. KF-27.2 (interfaz) va después | **Bandeja de compras**: estados del DTE recibido (Recibido · En revisión · Aprobado · Contabilizado · Descartado) sin tocar la inmutabilidad del contenido; acciones (descartar con motivo, ver el original, descargar el JSON); el JSON original también como **archivo adjunto** (conservación de 10 años); filtros por período y advertencias; importes de los ítems en `Currency` en lugar de `Float`. La subida web (KF-11) es su acción principal y la revisión es en dos paneles (DTE ∣ partida) cuando exista KF-10.1. |
| KF-M2 | Gemini (ejecutor) | **Hecha y publicada** (`b5b7014`) (2026-12-08; encargo [`KF-M2.md`](encargos/KF-M2.md); ver «KF-M2 · Entrega y revisión») | Menores de KF-25, KF-11 y KF-27: la ingesta bloquea el período frente al cierre (deuda de KF-25.1 y KF-27.1), `_server_messages` legibles, lectura local fallida en la subida, mensajes traducibles, `set_only_once` en el período y `tipo_dte` como lista. |
| KF-04.4 | Gemini (ejecutor) | **KF-04.4.2 hecha y publicada** (`6f9d4fc`, 2026-12-14; interfaz de verificación y confirmación; ver «KF-04.4.2 · Entrega y revisión»). **KF-04.4.1 hecha y publicada** (`9c4e5f7`, 2026-12-14; encargo [`KF-04.4.md`](encargos/KF-04.4.md)). Dos iteraciones, doble revisión aprobada con menores, suite completa en verde y recorrido en el navegador; ver «KF-04.4.1 · Entrega y revisión». **Orden decidido el 2026-12-14:** encargo intermedio de menores (KF-M3) → KF-04.4.2. Con KF-04.4.2, los botones «Marcar como declarado» y «Cerrar período» abren el diálogo de verificación y confirmación: la fase 1 queda completa y ya se puede desplegar en `demo.localhost` (copia de seguridad antes). Decisiones del 2026-12-14: libro definitivo solo de DTE «Contabilizado»; no se declara ni se cierra con DTE sin contabilizar o contabilizados sin clasificar; un solo reporte con filtro «Modo»; congelado = el libro del período ya no puede modificarse, con muchas alertas y varios pasos de verificación y confirmación | **Libro de compras definitivo**: sale de lo **contabilizado**, no de borradores; se genera por período con las columnas Q, R, S y T de KF-05-6 y se congela al cerrar el período. La vista previa actual queda como modo «borrador». Hallazgo de la auditoría: un libro sacado de borradores no se puede defender en una fiscalización. |
| KF-14.1 | Claude (planifica) / Gemini (ejecutor) | Encargo [`KF-14.1.md`](encargos/KF-14.1.md), redactado el 2026-12-17, en dos partes; **parte 1 publicada** (`1ffb69e`, 2026-12-18); **parte 2a publicada** (`9f345b2`); falta la **2b, interfaz**, detallada el 2026-12-28, después de KF-14.3 y KF-31 | **Sala de impuestos del período**: resumen del F-07 (débito, crédito, percibido, retenido, IVA a pagar) y **anexos 1, 2, 3 y 5** en CSV sin encabezados con el formato de los archivos del auditor; validación antes de descargar y estado de cada anexo (Vacío · Con errores · Válido · Descargado). La app **prepara el archivo y guarda el acuse**; no presenta la declaración. |
| KF-14.3 | Claude (planifica) / Gemini (ejecutor) | Encargo [`KF-14.3.md`](encargos/KF-14.3.md), 2026-12-28; **14.3a publicada** ese día; **14.3b en curso, con Opus 5.6 en alto** | **F-07 presentado**: excedente de retención y percepción (14.3a); versiones presentadas, arrastre desde el acuse y modificatorias (14.3b). |
| KF-31 | Claude (planifica) / Gemini (ejecutor) | Encargo [`KF-31.md`](encargos/KF-31.md), 2026-12-28; sin delegar | **Mes de cada documento**: compras hasta 3 meses después; ventas y compras 14 solo en su mes; venta omitida con modificatoria. |
| KF-32 | Claude (planifica) / Gemini (ejecutor) | Encargo [`KF-32.md`](encargos/KF-32.md), 2026-12-28; sin delegar | **Partida mensual de liquidación de IVA** desde el F-07 presentado. |
| KF-33 | Claude (planifica) | [Ficha](encargos/DESPUES-DE-LA-DEMO.md), 2026-12-28 | **Cierre del ejercicio**: reserva legal, ISR, pérdidas y ganancias. Después de la demo. |
| KF-14.2 | Claude (planifica) | Pendiente; espera al auditor | Anexos restantes del F-07 (7 y siguientes), F-930 y F-14. **Confirmar antes con el auditor el «anexo 7»**: según la auditoría, en el F-07 es la retención del 1 % efectuada al declarante, y las retenciones de renta van en el F-14, no en el F-07. |
| KF-26 | Claude (planifica) / Gemini (ejecutor) | Encargo [`KF-26.md`](encargos/KF-26.md), aprobado el 2026-12-18; **publicado, `91d4ff7`**, 2026-12-18 (ver «KF-26 · Entrega y revisión») (fase 4) | **Panel del despacho** (inicio del workspace): una fila por empresa con el estado de su período y contadores (DTE por revisar, con advertencias, facturas sin contabilizar, IVA del mes, anexos listos), cada uno con enlace a su pantalla. Sustituye el «Inicio» provisional de KF-23. |
| KF-21.3 | Claude (planifica) | Encargo [`KF-21.3.md`](encargos/KF-21.3.md), 2026-12-28; sin delegar | **Textos de Frappe y ERPNext en «usted»** en las pantallas del recorrido de la demo. La traducción `es` de Frappe tutea (p. ej. «Begin typing for results.» → «Empieza a escribir para ver resultados.» en todo campo de enlace; unas 73 cadenas solo con «Empieza», «Escribe», «Selecciona», «Haz clic» y «Elige»). Se fijan en la sección «Microtexto de interfaz» del glosario las que salgan en el guion, no todas. |
| KF-29 | Claude (planifica) | Encargo [`KF-29.md`](encargos/KF-29.md) aprobado el 2026-12-18; **29.1 publicada, `1067f09`**, 2026-12-18 (ver «KF-29.1 · Entrega y revisión»); **29.2 publicada, `242be0a`**, 2026-12-28 (ver «KF-29.2 · Entrega y revisión»); dos partes: 29.1 perfiles y usuarios, 29.2 espacio por empresa (fase 4) | **Usuarios y empresas del despacho** sin consola, con **espacio de trabajo cerrado por empresa** (opción B, decidida el 2026-12-18; ver «Empresa de trabajo»): roles Administración del despacho, Contador, Auxiliar y Solo lectura, y matriz usuarios × empresas sobre `User Permission`. Incluye lo que dejó KF-23: el rol solo oculta KontaFlow del selector de apps, pero `default_app` lleva a **todos** los usuarios al inicio de KontaFlow al iniciar sesión (Frappe no lo filtra); decidir si el workspace lleva roles o si cada usuario tiene su propia app por defecto. Incluye lo que dejó KF-09 (decisión del 2026-12-10): en ERPNext los roles de Contabilidad solo **leen** Supplier, así que el contador no puede asignar la cuenta de gasto por empresa (`kf_cuentas_gasto`); hay que darle esa vía al rol Contador. Además (2026-12-10, KF-10.2): Accounts User crea, valida y cancela facturas de compra pero no las elimina; solo Accounts Manager. |
| KF-30 | Claude (planifica) | Encargo [`KF-30.md`](encargos/KF-30.md), 2026-12-28; sin empezar | **Datos y ensayo de la demo**: una o dos empresas ficticias dadas de alta con la página; al menos 15 DTE de compra (12 aprobados y contabilizados) y 5 de venta cargados por la subida web; libros de compras y de ventas y anexos 1, 2, 3 y 5 descargados; todo cuadrando al centavo y con permisos por empresa. Ensayo completo en `demo.localhost` y guion actualizado (`KF_Workspace/demo/GUION_DEMO.md`). |
| KF-09 | Gemini (ejecutor) | **Hecha y publicada (2026-12-10, `c4ee068`)**; doble revisión aprobada con menores, suite y navegador OK; ver «KF-09 · Entrega y revisión · 2026-12-10» ([`KF-09.md`](encargos/KF-09.md)). Decisiones del 2026-12-08: el proveedor se crea o empareja **al cargar el DTE**; sin cuenta de gasto en la empresa, se propone **«Gastos por clasificar»** | Proveedores desde el DTE: crear o emparejar el Supplier por NIT/NRC al ingerir, sin duplicados (proveedores compartidos). Cada proveedor tiene, **por empresa**, su cuenta por pagar y su **cuenta de gasto por defecto** (pedido del auditor: «según los proveedores registrados»). |
| KF-10 | Claude (planifica) | Dividida el 2026-12-01 en KF-10.1 y KF-10.2 | Partida de compra desde el DTE. **Sin IA en la primera versión** (decisión del 2026-12-01): la cuenta del Debe sale de reglas y precedentes (KF-22). |
| KF-10.1 | Gemini (ejecutor) | **Hecha y publicada (2026-12-10, `1b0576a`)**; ver «KF-10.1 · Entrega y revisión» ([`KF-10.1.md`](encargos/KF-10.1.md)). Vista previa calculada al vuelo, sin guardar nada; funciones puras reutilizables por KF-10.2; tributos distintos del IVA al gasto; DTE descartado sin partida | **Vista previa de la partida** en el DTE de compra (pedido del auditor), antes de contabilizar: Debe = gasto por defecto del proveedor (o «Gastos por clasificar») + IVA crédito fiscal (+ FOVIAL/COTRANS al gasto); Haber = **Proveedores (CxP)** siempre, porque al registrar no se sabe si se pagará por banco o caja. Retención y percepción en sus cuentas. NC en sentido inverso. Funciones puras y tabla en el formulario. **Descuadre (auditor, 2026-12-07):** si la partida propuesta no cuadra o no coincide al centavo con el DTE, la vista previa la marca como descuadrada y muestra la causa y las cifras. |
| KF-10.2 | Gemini (ejecutor) | **Hecha y publicada (2026-12-10, `d5b098d`)**; ver «KF-10.2 · Entrega y revisión» ([`KF-10.2.md`](encargos/KF-10.2.md)). La aprobación en lote pasó a KF-10.3 | **Factura de compra en borrador** desde el DTE con esa partida; el contador la revisa (ERPNext ya trae la vista previa del mayor en borradores) y la valida. Enlace DTE ↔ factura, sin duplicados; estados del DTE «Aprobado» (borrador) y «Contabilizado» (validada), y vuelta a «En revisión» al eliminar o cancelar. **Descuadre (auditor, 2026-12-07):** antes de contabilizar se rechaza la factura si Debe ≠ Haber o si difiere del DTE, con un mensaje que explique la causa. ERPNext lleva en silencio a la cuenta de redondeo diferencias de hasta $0.50 en facturas de compra; el control va antes del mayor. |
| KF-10.3 | Gemini (ejecutor) | **Hecha y publicada (2026-12-10, `7e9fe79`)**; ver «KF-10.3 · Entrega y revisión» ([`KF-10.3.md`](encargos/KF-10.3.md)); separada de KF-10.2 el 2026-12-10 (fase 1) | **Aprobación en lote** desde la bandeja (pedido de la auditoría): crear y validar las facturas de los DTE sin advertencias y con la partida cuadrada; los que no califican se saltan con su motivo. Anotado para esta tarea: que la lista de comprobación del período avise de DTE «Aprobado» sin contabilizar. |
| KF-11 | Gemini (ejecutor) | **Hecha y publicada** (`73c7d2e`) (2026-12-08; ver «KF-11 · Entrega y revisión»; encargo [`KF-11.md`](encargos/KF-11.md)). Decisiones del 2026-12-08: solo `.json` (sin ZIP), hasta 500 por subida, enviados en tandas de 10 desde el navegador, cada DTE en su propia transacción | Subida web de JSON para contadores (varios archivos, por empresa y período, con resumen de creados, existentes, rechazados y advertencias). Es la acción principal de la bandeja (KF-27) y la entrada de los DTE emitidos de KF-13.1. Es también la entrada de lo que produzca Oculus v2. |
| KF-12 | Claude (planifica) | Pendiente, sin encargo | DTE recibidos que faltan: 01 Factura (compra sin crédito fiscal, el IVA va al gasto) y 07 Comprobante de retención (IVA retenido por cobrar contra Clientes; alimenta el anexo 7 art. 162). |
| KF-13 | Claude (planifica) / Gemini (ejecutor) | **KF-13.1 dividida el 2026-12-16 en 13.1a, 13.1b y 13.1c.** **13.1a publicada** (`a326160`, 2026-12-16; ver «KF-13.1a · Entrega y revisión»; encargo [`KF-13.1a.md`](encargos/KF-13.1a.md): DTE de venta, cliente y página «Subir DTE de venta»). **13.1b publicada** (`9a3da8e`, 2026-12-16; ver «KF-13.1b · Entrega y revisión»; encargo [`KF-13.1b.md`](encargos/KF-13.1b.md), en dos partes: 1, cuentas nuevas, partida, vista previa, bandeja y checklist; 2, factura de venta, control y lote). **13.1c publicada** (`103ec9c`, 2026-12-17) (ver «KF-13.1c · Entrega y revisión»; [`KF-13.1c.md`](encargos/KF-13.1c.md), 2026-12-16, en dos partes: 1, método de valuación y almacén en el alta, costo en la partida, vista previa y marca de devolución; 2, factura con salida de inventario, control, devolución contra la venta original y lote cronológico). KF-M5 publicada (`83ba826`). **13.2 publicada** (parte 1 `bb2c771`, parte 2 `2f16463`, 2026-12-17; [`KF-13.2.md`](encargos/KF-13.2.md)). **Fase 2 completa.** **Sin emisión propia** (2026-12-07): las ventas entran como los DTE que emite el sistema actual del cliente, subidos por KF-11 | **13.1** Ventas desde los DTE emitidos (01, 03, 05, 06, 11) como factura de venta: Debe **Clientes (CxC)**, Haber Ventas + IVA débito; si hay inventario, la partida aparte de **Costo de venta contra Inventario**. **13.2** Libro de Ventas a Contribuyentes y a Consumidor Final con el formato de los libros del despacho. |
| KF-14 | Claude (planifica) | Dividida el 2026-12-07 en KF-14.1 (sala de impuestos y anexos 1, 2, 3 y 5, para la próxima demo) y KF-14.2 (resto, tras confirmar el anexo 7 con el auditor) | Anexos del F-07 en el **formato exacto de los archivos del auditor** (CSV/Excel sin encabezados): anexo 1 ventas a contribuyentes, consumidor final, anexo 3 compras, anexo 5 sujetos excluidos, anexo 7 retenciones art. 162 y retenciones de renta; informe F-930 según el manual de la DGII. |
| KF-05-6 | Gemini (ejecutor) | **KF-05-6.1 hecha y publicada (`8d7d3b4`); KF-05-6.2 hecha y publicada (`2d346ba`)** (2026-12-14; ver «KF-05-6.2 · Entrega y revisión»; doble revisión «aprobado con menores», suite, mutaciones y navegador OK; ver «KF-05-6.1 · Entrega y revisión»; encargo [`KF-05-6.md`](encargos/KF-05-6.md)). Decisiones del 2026-12-14: propuesta desde el proveedor en la empresa y, si no, desde la empresa; sin clasificar **no se aprueba ni se contabiliza** (tampoco en lote); desde el DTE se puede guardar como predeterminada del proveedor en esa empresa. Anexo 5 (DTE 14) lleva las mismas columnas. KF-05-6.2 (clasificar en lote desde la bandeja) va después | Clasificación de cada compra para el anexo 3 y el libro del despacho: **tipo de operación, clasificación, sector y costo/gasto** (columnas Q, R, S y T del anexo), con los códigos del manual de anexos de la DGII (ver «Códigos del anexo 3»). Por defecto desde el proveedor, editables por compra. |
| KF-18 | Claude (planifica) | Pendiente, sin encargo (nueva, 2026-12-01) | **Reportes contables con el formato del despacho** (modelos 2025 del auditor): 18.1 Balanza de comprobación; 18.2 Balance general y Estado de resultados comparativos; 18.3 Libro diario de partidas **por módulo** (compras, ventas, bancos, caja); 18.4 Resumen de impuestos del mes (IVA a pagar = débito − crédito − percibido − retenido; pago a cuenta 1,75 % + retenciones de renta). |
| KF-19 | Claude (planifica) | Pendiente, sin encargo; **prioridad baja** (nueva) | **Inventario**: las compras de mercadería aumentan el inventario y las ventas lo disminuyen con su costo de venta (inventario perpetuo de ERPNext). Requiere emparejar los ítems del DTE con artículos. **Solo los clientes grandes llevan inventario**; las empresas pequeñas manejan solo compras y ventas (auditor, 2026-12-01), así que el inventario se activa por empresa y está desactivado por defecto. |
| KF-20 | Claude (planifica) | Pendiente, sin encargo (nueva) | **Cobros, pagos y caja chica**: liquidar Proveedores y Clientes contra Banco (varias facturas a la vez) y registrar gastos menores contra Caja chica. ERPNext ya lo hace con Entradas de pago; la tarea es configurarlo, simplificarlo y documentarlo. |
| KF-22 | Claude (planifica) | Pendiente de definir con la persona responsable (nueva, 2026-12-01) | **Comodidad y eficiencia en lugar de IA** en la primera versión: **partidas sugeridas** sin IA (cuenta por defecto del proveedor y la última cuenta aprobada para ese proveedor y concepto), atajos de teclado en la revisión, aprobación en lote de las compras del mes, partidas recurrentes con plantilla (alquiler, planilla, depreciación) y panel del mes por empresa (pendientes, advertencias, proveedores sin cuenta). Lista abierta: se prioriza con la persona responsable. |
| KF-21 | Gemini (ejecutor) | **Hecha** (2026-12-01; commit `74c2deb` en `main`). Dos iteraciones, doble revisión aprobada, suite en verde. Encargo [`KF-21.md`](encargos/KF-21.md); ver «KF-21 · Entrega y revisión» | **Traducción a español salvadoreño**: idioma propio `es-SV` (derivado de `es`) con `translations/es-SV.csv`, generado del [glosario](glosario-es-SV.md). Primera entrega: los 43 términos que cubre el glosario del auditor (corrige errores como «General Ledger» → «Balance general», que debe ser «Libro mayor»); los pendientes (Item, Stock, Submit, Tax Id…) se verán con el auditor. |
| KF-15 | Claude (planifica) | Pendiente, sin encargo | Despliegue en VPS con **`frappe_docker`**; **proveedor decidido: Contabo** (VPS, 2026-12-04). **No se contrata todavía:** el auditor quiere ver antes una versión funcional en local. Requisitos (2026-11-30): Ubuntu 24.04 o Debian 12, MariaDB 11.8, HTTPS, región de EE. UU. (más cerca de El Salvador), copias diarias **fuera de Contabo**, entorno de pruebas; esquemas de Hacienda disponibles para las pruebas sin depender de esta computadora. |
| KF-16 | Persona responsable (Oculus) / Claude (contrato) | Pendiente | Oculus v2, proyecto aparte: convierte en **JSON oficial del DTE** los DTE que algunas empresas aún entregan en papel o en PDF sin JSON, fuera del ERP. Entran por el parser actual (identidad por `codigoGeneracion`) mediante la API o la subida web (KF-11); falta definir la marca de procedencia (OCR) y su paso por revisión. |
| KF-17 | Pendiente de diseño | Pendiente (anotada el 2026-11-30) | **Ingesta automatizada de datos** (descarga de correos). Oculus descarga todos los adjuntos y luego filtra JSON y PDF, lo que es riesgoso (adjuntos maliciosos), y no logró distinguir los correos ya leídos o etiquetados. Ver «Ingesta automatizada de datos (pendiente)». |

Estados de trabajo: **Lista para iniciar**, **En curso**, **En revisión**, **Bloqueada** y **Hecha**. Si una tarea depende de otra, habilítala cuando su dependencia quede cerrada. Cada entrega registra la base de Git, los archivos y las verificaciones en este tablero.

## Hoja de ruta hacia la integración de IA (2026-11-30)

**Decisiones de la persona responsable (2026-11-30):**
1. **Servidor en VPS.** Se desarrolla en esta computadora (personal) y se despliega en un VPS. Por eso **toda la configuración SV va dentro de la app como código** (fixtures, parches, instalación), nunca configurada a mano en el sitio: al instalar la app en el VPS, la configuración llega sola.
2. **El ERP solo recibe JSON.** Los PDF y las fotos de documentos contables los convierte en JSON **Oculus v2**, un proyecto aparte de la persona responsable, para no cargar el ERP con OCR ni visión. KontaFlow ya procesa los JSON de DTE (03, 05, 06, 14, con o sin sobre `dteJson`).
3. **La integración de IA (clasificación contable) y las revisiones del contador** las explicará la persona responsable cuando la base esté lista. Hasta entonces, las tareas preparan el terreno sin diseñar la clasificación.

**Orden y dependencias:**
- **Base SV (requisito de todo):** KF-08.1 → KF-08.2 → KF-08.3 y KF-08.4 → KF-08.5. Sin catálogo de cuentas ni impuestos no hay dónde clasificar.
- **Listo para la IA:** KF-09 (proveedores) y KF-10 (asiento determinista con «Gastos por clasificar» y punto de enganche). Con KF-10, el Diario y el Mayor salen de ERPNext.
- **Entrada:** KF-11 (subida web), que también recibe lo de Oculus v2 (KF-16).
- **Ciclo de IVA completo:** KF-12 (01 y 07 recibidos), KF-13 (ventas y Libro de Ventas), KF-14 (anexos F-07).
- **Despliegue:** KF-15 en paralelo, para probar la instalación en el VPS desde temprano.
- **Después de la IA:** formato legal de Diario y Mayor, estados financieros NIIF para PYMES, bancos y conciliación, activos fijos (art. 30 LISR) y planilla (requiere la app HRMS). Sin tareas todavía.

**Requisitos del VPS (referencia):** 4 vCPU y 8 GB de RAM como mínimo (recomendado 16 GB), SSD de 100–200 GB que crezca con los archivos, Ubuntu Server 24.04 LTS o Debian 12, MariaDB 11.8, Redis/Valkey, Nginx con HTTPS, copias diarias de base de datos y archivos fuera del VPS. Sin GPU: la IA se consume por API.

**Respuestas de la persona responsable (2026-11-30):**
1. **Oculus v2** existe porque algunas empresas aún entregan los DTE **en papel o en PDF sin JSON**: los convierte en el JSON oficial del DTE, que trae `codigoGeneracion` y entra por el parser actual. Los documentos que no son DTE (tiquetes, pólizas, vouchers) quedan fuera por ahora. Falta definir en KF-16 la marca de procedencia OCR y su revisión.
2. **Multiempresa: un solo sitio.** Una persona (administración del despacho) tiene acceso a todas las empresas y cada contador recibe solo la empresa que se le delegue, con permisos de usuario por empresa (`User Permission` sobre Company, el mismo mecanismo que ya usan la ingesta, la vista previa y la exportación). **Punto a decidir en KF-09:** en ERPNext los maestros Supplier, Customer e Item no pertenecen a una empresa y por defecto se comparten entre todas; hay que decidir si los proveedores se comparten (el NIT de un proveedor no es secreto) o se restringen por empresa.
3. **VPS:** `frappe_docker` en **Contabo Cloud VPS 8** (8 vCPU, 24 GB de RAM y 300 GB de SSD según Contabo; holgado frente a los requisitos). Elegir región de EE. UU. y montar copias fuera de Contabo.
4. **Validación profesional:** no hay contador; un **auditor** ayudará a confirmar tasas vigentes y formularios antes de KF-08.3, KF-08.4 y KF-14.

## Plan hacia la próxima demo (decidido el 2026-12-07)

Sale de la [auditoría de módulos e interfaces](AUDITORIA_MODULOS_E_INTERFACES.md) (2026-12-07) y reemplaza el orden del «Plan de entregas al auditor» de abajo. La lista de menores **KF-M1** de esa sección sigue vigente.

**Decisiones de la persona responsable (2026-12-07):**
1. **La primera versión es para el despacho contable**: muchas empresas y muchos meses, revisión por excepción y avance por empresa.
2. **La próxima demo muestra compras, ventas y F-07 de punta a punta**, con interfaz propia y sin consola.
3. **La app trata al contador de «usted».**
4. Fuera de la próxima demo: emisión propia de DTE (las ventas entran como DTE emitidos por el sistema actual del cliente; la pasarela se evaluará después), planilla, activos fijos, punto de venta, tesorería y estados financieros (demo 2).

**Recorrido que debe funcionar en la demo.** El contador entra al panel del despacho y elige una empresa y su mes. Sube los JSON de compra y los de venta. Revisa la bandeja: cada DTE muestra su partida propuesta, aprueba en lote los que no tienen advertencias y contabiliza las facturas. Las que no cuadran se rechazan con su causa y sus cifras. Después abre la sala de impuestos, descarga los libros de compras y de ventas y los anexos 1, 2, 3 y 5 del F-07, y cierra el período.

**Fases y orden** (cada tarea con encargo, doble revisión, recorrido en el navegador y suite completa):

| Fase | Tareas, en orden | Producto visible |
| --- | --- | --- |
| **0 · Coherencia** (≈ 1 semana) · **hecha** | KF-23 (navegación) · KF-21.2 (usted y microtexto) · KF-M1 (menores) | Se entra por KontaFlow, todo en español y con un solo tono |
| **1 · Compras** (≈ 4 semanas) · **hecha el 2026-12-14** (`6f9d4fc`) | KF-25 (período) → KF-11 (subida web) → KF-27 (bandeja) → KF-08.1b (distrito) → KF-09 (proveedor) → KF-10.1 (vista previa de la partida) → KF-10.2 (factura y aprobación) → KF-05-6 (Q/R/S/T) → KF-04.4 (libro definitivo) | «Se sube el JSON y la compra entra sola», con su partida cuadrada |
| **2 · Ventas** (≈ 2 semanas) · **completa** (2026-12-17) | KF-13.1 (factura de venta desde el DTE emitido) → KF-13.2 (libros de ventas) | Ventas sin emisión propia |
| **3 · Impuestos** (≈ 2 semanas) | KF-14.1 (sala de impuestos, anexos 1, 2, 3 y 5) | Entregable fiscal del mes |
| **4 · Cierre de la demo** (≈ 1 semana) | KF-26 (panel del despacho) → KF-29 (usuarios y empresas) → KF-30 (datos, ensayo y guion) | Panel con cifras reales y demo ensayada |

**Criterio de «demo lista»** (KF-30):
- una empresa dada de alta sin consola;
- 15 DTE de compra cargados y 12 aprobados y contabilizados;
- 5 DTE de venta cargados y facturados;
- libros de compras y de ventas del período, y anexos 1, 2, 3 y 5 descargados;
- todo cuadrando al centavo, con permisos por empresa y el período cerrado.

**Decisiones de la persona responsable (2026-12-16):**
1. **Primero se termina todo lo de la demo** (fases 2, 3 y 4), una tarea a la vez, en este equipo.
2. **Después de la demo, el resto se separa en dos áreas** que se trabajan en paralelo: una en este equipo y otra en un segundo equipo de la persona responsable, con su propio sistema de prueba. El reparto se decide al terminar la demo; cada área en su rama, integrada en `main` tras su doble revisión.
4. **Ventas (KF-13.1), decisiones del 2026-12-16:**
   - Se divide en tres encargos: 13.1a (DTE de venta, cliente y subida), 13.1b (bandeja, partida, factura de venta y lote) y 13.1c (costo de venta con inventario).
   - **Página aparte** «Subir DTE de venta». Solo `.json`: algunas empresas entregan Excel, pero esa lectura queda para más adelante.
   - **Costo de venta (13.1c):** el producto del DTE se busca en el inventario de la empresa por su código, con el **prefijo de la empresa** (código «001» de Carnitas → artículo «CAR-001», «Lomo de res»). Se toma el costo registrado en inventario. Ejemplo: 3 unidades a $7 → costo de venta $21 contra inventario. Lo calcula ERPNext al descontar existencias (inventario perpetuo; en Carnitas, 4201 contra 110403).
   - **Decisiones de 13.1c (2026-12-16):**
     - el método de valuación es el campo nativo de ERPNext 17 `Company.valuation_method`: PEPS, UEPS o promedio ponderado. Se elige en el alta, sin valor por defecto, y ERPNext no deja cambiarlo con movimientos;
     - el costo estándar no entra, porque ERPNext solo lo tiene por producto;
     - productos y existencias iniciales se cargan **a mano en ERPNext**;
     - un producto inexistente o sin existencias **bloquea** la partida («incompleta», con su mensaje);
     - en la nota de crédito, el contador **marca** si hubo devolución de producto. Con la marca, las existencias vuelven al costo de la venta original (`return_against`); sin ella, solo se rebaja el ingreso;
     - el ingreso se reparte por producto (tasa truncada a centavos y una fila de ajuste), para que el total coincida al centavo.
   - **Método de valuación por empresa:** se elige al configurar la empresa, entre los que ofrece ERPNext por artículo: PEPS (FIFO), UEPS (LIFO), promedio ponderado y costo estándar. Los artículos de la empresa heredan ese método. **Confirmar con el auditor qué métodos admite la ley en El Salvador** (art. 143 del Código Tributario) antes de ofrecerlos todos.
   - **Cuentas de la partida de venta (13.1b):** una sola cuenta «Ventas» para lo gravado, exento, no sujeto y exportación (el detalle queda en el DTE y en los libros). Tres papeles de enlace nuevos: «Tributos especiales por pagar» (FOVIAL, COTRANS, ad-valorem, turismo), «IVA percibido por pagar (1 %)» y «Renta retenida a favor»; el IVA que retiene el cliente usa «IVA retenido a favor (1 %)».
   - Sin existencias suficientes no se factura (el sitio no admite inventario negativo). Para la demo, el inventario inicial se carga con la conciliación de inventario de ERPNext.
3. **Empresa de trabajo** (idea del 2026-12-16, entra en KF-29): modelo híbrido ya decidido el 2026-11-30 (la administración ve todas las empresas; cada contador, solo las suyas) más una franja fija con la empresa y el mes en curso («Gasolinera, S.A. de C.V. · noviembre 2026 · Cambiar»), y las pantallas abiertas ya filtradas por esa empresa. No se adelanta: va después del flujo contable.
   **Decisión del 2026-12-18 (opción B): cada empresa con su espacio de trabajo cerrado, dentro de un solo sitio.** La persona responsable quiere que cada empresa tenga «su interfaz», separada de las demás, para evitar errores humanos como confundir una empresa con otra. Se descartó la opción A, un sitio con base de datos propia por empresa: multiplica actualizaciones, copias y usuarios, rompe los proveedores y clientes compartidos (decisión del 2026-12-01) y complica el panel del despacho. Para KF-29:
   - al entrar se elige la empresa de trabajo; desde ahí bandeja, libros, períodos, anexos y partidas quedan limitados a ella, y otra empresa solo se ve cambiándola de forma explícita;
   - cada empresa lleva identidad visual propia: nombre y color en una franja fija;
   - las confirmaciones importantes (declarar, cerrar, contabilizar) nombran la empresa;
   - el filtro no es solo visual: el servidor ya restringe por empresa (`User Permission` y `_tiene_acceso`), y las pantallas nuevas deben respetar la empresa de trabajo también en sus consultas;
   - si algún día una empresa necesita estar totalmente aparte, se puede sacar a su propio sitio.
   **Decisiones del 2026-12-18 para el encargo:** el espacio es estricto en las pantallas de KontaFlow (el servidor solo devuelve la empresa de trabajo, salvo el panel del despacho), mientras que en las de ERPNext solo se filtra por defecto; el perfil de solo lectura para clientes queda para después de la demo; el color sale de una paleta fija de 8, con asignación automática en el alta; la contraseña inicial se da con un enlace de un solo uso que la administración copia.

**Después de la demo:** KF-14.2 (anexo 7 y siguientes, F-930, F-14), KF-12 (01 y 07 recibidos), KF-22 (sugerencias y atajos), KF-18 (estados financieros), KF-20 (cobros y pagos), KF-19 (inventario), emisión por pasarela y KF-15 (VPS).

**Correcciones del orquestador a la auditoría** (verificadas contra el código y los esquemas):
- El riesgo del distrito está exagerado para la recepción: la ingesta ya acepta y prueba DTE v4 con distrito. CAT-008 hace falta para guardar la dirección del proveedor (KF-08.1b) y para emitir.
- El encabezado de la auditoría dice que no se modificó código, pero su §14 instaló la capa de navegación; esa capa entra por KF-23.
- Las tasas, plazos, precios del mercado y numeración de anexos son referencia: se confirman con el auditor antes de construir sobre ellos.

**Preguntas para el auditor en la próxima visita:**
1. «Anexo 7»: ¿solo la retención del 1 % efectuada al declarante?, ¿las retenciones de renta van en el F-14?
2. ¿La regla del descuadre vale también para las partidas manuales?
3. Opciones de «Tipo de contribuyente» y términos pendientes del glosario.
4. En la partida de compra, ¿todos los tributos que se suman al total (turismo, ad valorem, D4, D5…) van al gasto como FOVIAL y COTRANS? (KF-10.1 lo hace así, decisión del 2026-12-10).
5. Código 8 del anexo 3 («operaciones informadas en más de un anexo»): ¿en qué columnas va y en qué casos de compra se usa? KF-05-6 lo deja fuera; el 9 va en las cuatro columnas.
6. Métodos de valuación de inventario (KF-13.1c): ¿cuáles admite la ley en El Salvador (art. 143 del Código Tributario)? ¿PEPS, promedio, UEPS, costo estándar? KontaFlow dejará elegir el método por empresa.

## Plan de entregas al auditor (decidido el 2026-12-04)

> **Reemplazado el 2026-12-07** por «Plan hacia la próxima demo». Se conserva por la lista de menores KF-M1.

El auditor quiere ver una versión funcional **antes de contratar el VPS** (Contabo, KF-15). Se le entregan dos demos en local (`demo.localhost`, datos ficticios), en este orden:

**Demo 1 · Compras y ventas.** Una empresa SV dada de alta sin consola, su catálogo importado, y los DTE de compra y de venta convertidos en partidas con vista previa antes de contabilizar.
1. Base contable: KF-08.7 (crear «IVA crédito fiscal», en curso) → KF-08.4 (impuestos SV) → KF-08.5 (alta de empresa).
2. Pantallas para no usar la consola: **KF-08.5c** está hecha (página guiada del alta, que absorbe KF-08.3b y KF-08.6b); falta KF-11 (subida web de JSON).
3. Compras: KF-09 (proveedor y su cuenta de gasto por empresa) → KF-10.1 (vista previa de la partida) → KF-10.2 (factura de compra en borrador y aprobación).
4. Ventas: KF-13.1 (factura de venta desde el DTE emitido, con su vista previa) → KF-13.2 (libros de ventas a contribuyentes y a consumidor final).
5. **KF-M1 · Menores:** corregir y agregar los menores pendientes de las entregas anteriores (lista abajo), antes de la demo.
6. Ensayo completo en `demo.localhost` y guion de la demo.

**Demo 2 · Flujo completo.** Lo anterior más: KF-12 (DTE 01 y 07 recibidos), KF-05-6 (clasificación del anexo 3), KF-20 (cobros, pagos y caja chica), KF-18 (balanza, estados financieros, diario por módulo y resumen de impuestos con sus formatos), KF-14 (anexos del F-07), KF-19 (inventario, solo empresas grandes) y KF-22 (comodidad: partidas sugeridas, atajos, aprobación en lote). Después, KF-15 (VPS).

**KF-M1 · Menores pendientes** (detalle en la sección de cada entrega):
- KF-08.1: reactivación de códigos desactivados a mano (confirmar intención); pruebas de actualización de `departamento`, `seccion` y `notas`, de hooks registrados y de permisos; aserción redundante en `test_recuentos_esperados`.
- KF-08.2: opciones de `kf_tipo_contribuyente` (esperan al auditor, pregunta A1); prueba de que la sección contiene solo los campos `kf_`; `tax_id` sin `kf_tipo_documento` sin validar.
- KF-08.3: mensajes de `xlrd`/`openpyxl` mostrados tal cual; pruebas de fallo a mitad de `create_charts` y de JSON inválido en `mapa_clases`/`excluir_clases`.
- KF-08.6: crear cuentas que falten además del IVA crédito (p. ej. «Gastos por clasificar»); una hoja bajo un grupo intermedio deshabilitado pierde la herencia del marcador (seguro, pero puede dejar sin propuesta).
- KF-08.7: concurrencia sin bloqueo; prueba unitaria del aviso de grupo «IVA crédito fiscal».
- KF-21: términos pendientes del glosario (Item, Stock, Submit, Tax Id…), con el auditor.

## Plan tras la visita del auditor (2026-12-01)

> **Decisión de la persona responsable (2026-12-01): la primera versión no incluye IA.** Se prioriza la experiencia del contador: partidas sugeridas por reglas y precedentes, atajos y funciones que den comodidad y eficiencia (KF-22). La propuesta de arquitectura de IA (`arquitectura_ia_contable_erpnext.txt`, fuera del repositorio) queda para una versión posterior. El análisis del orquestador sigue valiendo: la IA, si llega, decidiría solo la cuenta del Debe y los códigos del anexo 3 sobre las mismas plantillas deterministas.

El auditor vio la demo en `demo.localhost` (datos ficticios) y entregó material real, guardado **fuera del repositorio** en `KF_Workspace/auditor/material-2026-12-01/`. Contiene base legal (Código Tributario y su Reglamento, leyes de IVA y Renta, Código de Comercio, F-07 v14, manual del F-930), anexos del F-07 de un mes, el libro de trabajo mensual de un cliente, un catálogo de cuentas y la balanza, el balance y el estado de resultados de 2025. Son datos de clientes: **no se copian al repositorio ni a las pruebas**. Se usan solo para conocer formatos y crear datos ficticios equivalentes.

**Flujo contable que pide (tomado de un ERP por módulos que usa el despacho):**
1. **Compras:** a un proveedor registrado, la partida se hace de una vez. El Haber va siempre a **Proveedores (CxP)**, porque al registrar no se sabe si se pagará por banco o caja. Las compras de mercadería aumentan el inventario.
2. **Ventas:** el Debe va a **Clientes (CxC)**. Si hay inventario, se genera aparte la partida de **Costo de venta contra Inventario**.
3. **Liquidación:** Proveedores y Clientes se liquidan contra **Banco**. Los gastos menores se pagan con **Caja chica**.
4. **Todo cae en la contabilidad central:** mover una cuenta afecta a lo demás (mayor único). Se quieren **reportes de partidas por módulo**.
5. **Vista previa** de la partida de compra y venta generada desde el JSON antes de contabilizar.
6. Interfaz en **español salvadoreño**.

ERPNext ya funciona así: la factura de compra genera CxP, la de venta genera CxC y el costo de venta con inventario perpetuo, la entrada de pago liquida, y todo va al libro mayor. El trabajo de KontaFlow es el **puente DTE → documentos de ERPNext** con las cuentas correctas, y las **salidas con formato salvadoreño**.

**Lo que confirma el material (respuestas parciales al cuestionario):**
- Estructura del catálogo: niveles de 1, 2, 4, 6, 8 y 10 dígitos. 1 Activo, 2 Pasivo, 3 Patrimonio, 4 Egresos, 5 Ingresos, 6 Liquidadora. IVA débito separado por consumidor final y contribuyentes. FOVIAL/COTRANS al gasto. Cuotas patronales ISSS, AFP e INSAFORP.
- Cálculo mensual: IVA a pagar = débito − crédito − percibido − retenido; pago a cuenta = 1,75 % de las ventas + retenciones de renta.
- El libro de compras del despacho añade cuatro columnas de clasificación (tipo de operación, clasificación, sector, costo/gasto), que corresponden a Q, R, S y T del anexo 3.

**Fases y orden:**
- **A · Base contable:** KF-08.3 (catálogo) → KF-08.6 (cuentas de enlace) → KF-08.4 (impuestos) → KF-08.5 (alta de empresa).
- **B · Compras automáticas:** KF-09 (proveedor y su cuenta de gasto por empresa) → KF-10.1 (vista previa de la partida) → KF-10.2 (factura de compra en borrador y aprobación). En paralelo, KF-05-6 (clasificación para el anexo 3). Después de KF-10.2 vienen las **partidas sugeridas y la comodidad** (KF-22); la IA queda fuera de la primera versión.
- **C · Ventas:** KF-13.1 (factura de venta desde el DTE) → KF-13.2 (libros de ventas); KF-12 (01 y 07 recibidos).
- **D · Salidas:** KF-18.1 a 18.4 (balanza, estados financieros, diario por módulo, resumen de impuestos) y KF-14 (anexos F-07).
- **E · Operación:** KF-19 (inventario) y KF-20 (cobros, pagos y caja chica).
- **En cualquier momento:** KF-21 (traducción), KF-11 (subida web), menores de KF-08.1 y KF-08.2. KF-15 (VPS) sigue esperando la elección del proveedor.

**Respuesta del auditor sobre el redondeo (2026-12-07):**
- Los importes de la partida se redondean a **2 decimales**. Si queda un **descuadre**, la partida **no se contabiliza**: queda marcada y se rechaza hasta que el contador la ajuste. **No se cuadra sola.**
- El rechazo lleva un **mensaje que explica la causa** y las cifras. Por ejemplo: «La partida no cuadra: Debe 113,00 y Haber 112,99 (diferencia 0,01). Ajusta los importes antes de contabilizar.» o «El IVA de la partida (13,07) no coincide con el IVA del DTE (13,06); diferencia 0,01. Corrige la fila de IVA crédito fiscal.»
- **Consecuencia técnica:** ERPNext, por defecto, manda a la cuenta de redondeo de la empresa las diferencias de hasta 0,50 en facturas (0,05 en partidas de diario y pagos) sin avisar (`general_ledger.py`, `process_debit_credit_difference`), y ajusta el total redondeado de la factura (`rounding_adjustment`). KontaFlow debe impedirlo: validar antes de contabilizar que Debe = Haber exactos y que los importes coinciden con el DTE, y rechazar con el mensaje. La cuenta de redondeo puede seguir configurada porque ERPNext la exige, pero no debe recibir movimientos.
- El IVA se calcula **sobre el total** del documento y se redondea una sola vez (igual que el CCF y el parser). `round_row_wise_tax` de Accounts Settings debe seguir en 0.
- **Pendiente de confirmar:** si la regla vale también para las partidas manuales (diario, pagos) o solo para las que salen de un DTE. Propuesta del orquestador: para todas.

**Respuestas del auditor (2026-12-01):**
- **Cada empresa tiene su propio catálogo de cuentas.** KF-08.3 es un importador por empresa. Llegó un segundo catálogo con columna `categoria` y cuentas repetidas rellenadas con ceros.
- **Solo los clientes grandes llevan inventario.** Las empresas pequeñas manejan solo compras y ventas: sin inventario por defecto, KF-19 con prioridad baja, y KF-13.1 genera costo de venta solo si la empresa lleva inventario.
- Los códigos del anexo 3 están en el manual de anexos de la DGII `700-DGII-MN-2021-26031.pdf`, página 22, numerada 20. Es un escaneo sin texto: hay que leerlo como imagen.
- Llegaron también un glosario contable (insumo para KF-21) y la norma NIIF para las PYMES (referencia para KF-18).

**Códigos del anexo 3 (manual de la DGII, págs. 20–21):**
- **Q · Tipo de operación:** 1 Gravada, 2 No gravada, 3 Excluido o no constituye renta, 4 Mixta.
- **R · Clasificación:** 1 Costo, 2 Gasto.
- **S · Sector:** 1 Industria, 2 Comercio, 3 Agropecuaria, 4 Servicios, profesiones, artes y oficios.
- **T · Tipo de costo/gasto:** 1 Gastos de venta sin donación, 2 Gastos de administración sin donación, 3 Gastos financieros sin donación, 4 Costo de artículos producidos o comprados (importaciones e internaciones), 5 Costo de artículos producidos o comprados (interno), 6 Costos indirectos de fabricación, 7 Mano de obra.
- **U · Número de anexo:** 3.
- **Notas:** si una operación se informa en más de un anexo, se usa el código **8** («Operaciones informadas en más de 1 anexo»). Instituciones públicas, municipalidades y operaciones no deducibles para Renta usan **9** en las cuatro columnas.

- **IVA crédito fiscal: cuenta `110600` «IVA, CRÉDITO FISCAL»** (respuesta del auditor). KF-08.6 la propone por defecto si existe en el catálogo de la empresa y deja elegir otra.
- Segundo catálogo: las clases 6 y 7 son **cuentas contingentes y de orden**, no la liquidadora del primero. Por eso el importador usa un mapa de clases configurable.
- **Traducción:** se traduce ya lo que cubre el glosario ([`glosario-es-SV.md`](glosario-es-SV.md)) y el resto se verá después (persona responsable).

**Preguntas abiertas:**
1. Términos pendientes del glosario (Item, Stock, Warehouse, Submit, Tax Id, Posting Date, roles).
2. Formato de los reportes que aún va a enviar (diario por módulo, mayor).

**Encargos listos (2026-12-01):** [KF-08.3](encargos/KF-08.3.md) (importador de catálogo) y [KF-21](encargos/KF-21.md) (traducción `es-SV`). Son independientes y se pueden delegar en paralelo.

### Ingesta automatizada de datos (pendiente)

Anotada a pedido de la persona responsable, sin diseño todavía. Problemas conocidos de Oculus: descarga **todos** los adjuntos y después separa JSON y PDF (riesgo de archivos maliciosos), y no encontró forma de procesar solo los correos ya leídos o etiquetados por el usuario. Ideas para cuando se diseñe:
- Leer el correo por IMAP o por la API del proveedor (Gmail, Microsoft Graph) **sin descargar** los adjuntos que no interesan: filtrar por tipo y extensión antes de bajar, con límite de tamaño, y comprobar el contenido (un JSON debe parsear; un PDF debe empezar por `%PDF`); nunca abrir ni ejecutar otros archivos.
- Elegir correos por **etiqueta o carpeta** (Gmail: etiquetas; Microsoft: categorías o carpetas; IMAP: carpetas y marcas como `\Seen`) y guardar el UID de cada correo ya procesado. La identidad por `codigoGeneracion` ya hace que reprocesar sea inofensivo.
- Ejecutarlo fuera del ERP (en Oculus v2 o un servicio aparte), que entregue solo JSON a KontaFlow.

### KF-14.3a · Entrega y revisión · 2026-12-28 · publicada

**Ejecutor:** Gemini (`gemini-4-neon-medium`), dos iteraciones. **Revisores:** Helium y Astra; los dos aprueban en la segunda ronda.

**Qué cambia:**
- El F-07 lleva dos saldos separados: remanente de crédito fiscal y excedente de retención y percepción. El IVA a pagar ya resta lo retenido, lo percibido y el excedente anterior; el total a pagar suma el IVA de terceros.
- **El excedente del mes anterior es obligatorio** para declarar y cerrar (0.00 si no tiene). Se toma del mes anterior si se cerró con esta regla (`f07_regla` = 2); si no, lo indica el contador.
- Los meses cerrados con la regla anterior no se recalculan y muestran «—» en los datos que no existían.
- El panel muestra el total a pagar o, si no hay nada que pagar, el remanente y el excedente.
- `indicar_remanente_anterior` acepta `excedente`; la bitácora nombra siempre los dos saldos.

**Comprobado:**
- Fuera del repositorio, la función da los mismos resultados que las 20 liquidaciones reales del material del auditor, al centavo.
- Suite completa: 1.572 pruebas, 0 fallos, 23 omitidas (esquemas de Hacienda, como siempre).
- Fallos a propósito: 30 de 30 detectados (14 de cálculo, bloqueos y panel; 16 de cierre, reapertura, bitácora y protección).

**Para KF-14.3b:** un mes cerrado **sin acuse** (anterior a KF-14.1) se recalcularía con la regla nueva. Hoy no existe ninguno y no se puede cerrar sin acuse; tenerlo en cuenta en la migración.

**Menor pendiente:** con IVA de terceros por pagar, el panel muestra solo «A pagar» y no los saldos que pasan al mes siguiente. El detalle va en KF-14.1 parte 2b.

`demo.localhost` se migró con KF-29.2 (copia previa del 2026-12-28); le falta migrar esta parte.

### KF-29.2 · Entrega y revisión · 2026-12-28 · publicada (`242be0a`)

**Ejecutores:** Gemini (`gemini-4-neon-medium`) y, para la sincronización de la franja, Opus 5.6 en alto. **Revisores (a prueba en esta tarea y fijos desde entonces):** `gemini-helium-high` y `gpt-6.3-astra` en bajo, cinco rondas sobre lo corregido cada vez. Última ronda: Helium aprueba; Astra deja un detalle menor.

**Qué se corrigió el 2026-12-28:**
- **Sincronización de la franja, reescrita.** Cada pestaña hace un cambio a la vez y, si algo falla o llega en desorden, toma lo que diga el servidor. Antes la franja podía quedar en una empresa y el servidor en otra.
- **Permisos sin caché.** La empresa vigente se lee de `DefaultValue` en la base: Frappe limpia `defaults::{usuario}` antes del commit y una lectura simultánea podía reponer la anterior.
- **Registro de campos.** `kf_color` y `kf_renta_tipo_ingreso` (este ya publicado) faltaban en `CAMPOS_KF_VIGENTES` y `instalar_campos_fiscales` los borraba. Por eso las pruebas de esta tarea se omitían en la suite completa sin avisar; ahora fallan si falta el campo.
- Compartir documentos de KontaFlow uno por uno queda bloqueado (`DocShare`), también al asignarlos.
- Se quitó una mutación olvidada el 2026-12-21 en `proveedores/servicio.py`.

**Comprobado:**
- Suite completa: 1.550 pruebas, 0 fallos, 23 omitidas (esquemas de Hacienda, como siempre), sin restos.
- Fallos a propósito: 32 distintos, todos detectados. Uno se escapó al principio (períodos destino de un DTE) y se añadió su prueba.
- Simulador de la franja: 35 de 35 casos (24 de 35 antes de la última corrección).
- Navegador, en una copia de la demo: selector obligatorio, dos pestañas, documento de otra empresa, X y Escape, cambios seguidos con red lenta, corte y reconexión, reportes, pérdida de acceso, usuario con una sola empresa y Administrator. `demo.localhost` se migró después, el mismo día, con copia previa.

**Menores pendientes (ninguno muestra ni guarda datos en otra empresa):**
1. Tras un cambio fallido, si otra pestaña elige esa misma empresa sin conexión, la franja se corrige pero no avisa (`empresa_sin_respuesta`).
2. Con el diálogo «Cambiar» abierto, perder el acceso a la empresa no lo vuelve obligatorio.
3. Al perder el acceso a todas las empresas, la pantalla de subida sigue mostrando la anterior; el servidor rechaza la subida.
4. «Filter missing» puede salir en la consola del navegador (límite de 300 ms de Frappe).

El simulador, los recorridos y las capturas están en `KF_Workspace/pruebas-kf-29.2/`, fuera del repositorio.

### KF-29.1 · Entrega y revisión · 2026-12-18 · publicada (`1067f09`)

Perfiles y usuarios del despacho, en tres iteraciones de Gemini.

**Iteración 1:**
- rol «Auxiliar KontaFlow» y tres `Role Profile` (Administración del despacho, Contador y Auxiliar), creados en `after_install` y `after_migrate`; los perfiles se restauran si alguien los cambia a mano;
- `Custom DocPerm` de solo lectura para el Auxiliar en 12 DocTypes de ERPNext;
- `ROLES_CONTABILIZACION` separado de `ROLES_REVISION`;
- página «Usuarios del despacho» con matriz usuarios × empresas y enlace de contraseña de un solo uso;
- endpoints de cuenta de gasto del proveedor para el Contador.

**Integración:** 5 de 7. Las dos fallas mostraron:
- **un defecto real anterior:** Frappe aplica los `User Permission` de Company a las filas hijas, así que un Contador limitado a A no podía leer un proveedor con cuenta de gasto en B;
- **un artefacto del entorno:** `migrate` sin worker deja el `Role Profile` bloqueado.

**Doble revisión, aprobada con cambios y sin bloqueantes.** Las dos coincidieron en el hallazgo principal: el Auxiliar podía escribir en el proveedor con `guardar_en_proveedor`.

**Iteración 2:**
- `ignore_user_permissions` en `company` de «KontaFlow Proveedor Cuenta», como ERPNext en Party Account;
- `doc.unlock()` en la prueba;
- `guardar_en_proveedor` y el traslado de período exigen contabilización;
- la marca de devolución sigue siendo del Auxiliar, porque es clasificación (decisión del orquestador);
- `cint` en los valores booleanos y pruebas que faltaban.

El orquestador amplió los tipos de `asignar` y `enabled` en `api.py` y corrigió una transición inválida en una prueba.

**Segunda revisión de Sonnet:** con `ignore_user_permissions`, un usuario limitado a A con escritura en Supplier por otro rol podía editar filas de B desde el formulario.

**Suite de la iteración 2:**
- 9 pruebas existentes esperaban la lista de roles anterior o vieron fechas `modified` en el futuro (puestas por el orquestador);
- `test_firma_no_expone_parametros_inyectables` detectó un parámetro nuevo;
- 1 falla venía de un `.pyc` mutado que dejó `mutar.sh`: una mutación del mismo tamaño aplicada y restaurada en el mismo segundo. Se borraron los `__pycache__` y se corrigió el script.

**Iteración 3:**
- las pruebas existentes se actualizaron y además exigen que el Auxiliar no escriba ni borre;
- funciones aparte `validar_acceso_tanda_*_contabilizacion`, sin tocar la firma vigilada;
- `validar_proveedor_doc` rechaza filas nuevas o modificadas de empresas sin acceso.

El orquestador corrigió la preparación de `test_9`: en v17 hay que vaciar `role_profiles` para que se conserve un rol añadido a mano.

**Verificación:**
- integración de usuarios 9/9, navegación 4/4 y panel 6/6;
- suite completa: 152 unitarias, 510 de integración y 843 sin categoría, todas OK;
- 12 mutaciones detectadas:
  - Auxiliar con Accounts User;
  - contabilización con Auxiliar;
  - `guardar_en_proveedor` sin rol;
  - degradar al último administrador;
  - cuenta de gasto sin `only_for`;
  - sin `ignore_user_permissions` (mutado en la base);
  - endpoints de usuarios sin `only_for`;
  - `User Permission` sin `apply_to_all_doctypes`;
  - traslado con Auxiliar;
  - formulario sin control de fila nueva o editada;
  - todas las filas tratadas como sin cambios;
  - tanda de compras con roles de revisión.

**Recorrido en `demo.localhost`:**
- Preparación: copia `20261218_173021`, `migrate` y `bench serve`.
- Un administrador temporal crea desde la pantalla un Contador y un Auxiliar con Carnitas. El diálogo muestra el enlace, «Copiar» y el aviso; la matriz marca Carnitas.
- Con el enlace, el primer uso fija la contraseña (200) y el segundo da 410.
- Los dos ven solo Carnitas en el panel, ven KontaFlow en `get_apps`, entran a «Subir DTE de compra» y reciben el rechazo en «Usuarios del despacho».
- En el período, el Contador ve «Pasar a revisión» y el Auxiliar no ve botones.
- Al terminar se borraron los tres usuarios, sus permisos y contactos, se limpiaron sus trabajos de la cola (incluidos los `update_all_users` que dejó `migrate`) y se apagó el servidor.

**Observaciones para KF-30:**
- En desarrollo el enlace sale sin puerto (`http://demo.localhost/update-password?...`), porque Frappe usa el nombre del sitio. En el VPS saldrá con el dominio.
- El usuario «Administración Demo» de la demo aparece «Sin perfil»: hay que asignarle el perfil Administración al preparar los datos.

### KF-26 · Entrega y revisión · 2026-12-18 · publicada (`91d4ff7`)

Panel del despacho, en tres iteraciones de Gemini.

**Iteración 1:**
- página `panel-despacho`, que pasa a ser el inicio: `add_to_apps_screen` y riel con «Inicio» y «Accesos»;
- módulo `kontaflow_sv/panel/` con consultas agrupadas por empresa y reglas puras;
- `panel_despacho` y `panel_despacho_impuestos`, este último tomado de `estado_impuestos_periodo`;
- pruebas unitarias y de integración.

El orquestador agregó una llamada de calentamiento en la prueba de número de consultas: la primera llamada tras crear empresas llena cachés de Frappe (de 8 a 37 consultas sin bucle).

**Doble revisión (Sonnet y Gemini low): aprobada con cambios, sin bloqueantes ni fallos de seguridad.**
- Coincidieron en que la prueba de consultas toleraba +2 y no detectaba un bucle de una consulta por empresa.
- Menores: doble carga al abrir, doble aviso de error, roles duplicados y falta de prueba del texto del IVA.
- La suite encontró además el icono inexistente `grid-soft` en «Accesos» y dos pruebas de navegación con la ruta vieja.

**Iteración 2:** corrige todo lo anterior.
- Tolerancia de consultas ≤ 1.
- Una sola carga al abrir; `fetch` también en la carga principal, para que Frappe no abra su diálogo.
- `ROLES_ACCESO_APP` único y prueba de los mismos roles.
- Casos de IVA a pagar y de remanente.
- Icono `studio-soft`.
- Rutas esperadas `/desk/panel-despacho`.
- El orquestador subió el `modified` del riel para que `migrate` tomara el icono.

**Iteración 3 (solo JS y CSS, tras el recorrido en el navegador):** a 1440 px no cabían «IVA del mes» y «Anexos», y sobraba una franja vacía sobre los encabezados. Ahora los encabezados van en dos líneas, las celdas son compactas y caben las diez columnas.

**Verificación:**
- integración del panel (6) y de navegación (4) OK;
- suite completa: 152 unitarias, 501 de integración y 824 sin categoría, todas OK;
- mutaciones detectadas: «Contabilizado» como por revisar, `get_all` en vez de `get_list`, meses atrasados con el mes elegido (regla pura), mes por defecto igual al actual, una consulta por empresa e IVA recalculado. La misma mutación en la consulta SQL es equivalente: la regla pura vuelve a filtrar.

**Recorrido en `demo.localhost`:**
- Preparación: copia `20261218_145549`, `migrate` y `bench serve` sin workers. Navegador: Playwright de Node de la caché de `npx` con su Chromium, porque Chrome no está instalado.
- Un usuario sin restricción ve las 3 empresas. Carnitas aparece con «Abierto», «Falta remanente» y «2 por descargar · 2 vacíos»; Gasolinera y Tienda, con «Sin movimientos en el mes».
- Un usuario con `User Permission` solo sobre Carnitas ve solo su fila.
- Los 11 enlaces abren su pantalla con los filtros correctos, incluido el reporte de anexos con el período (no hubo carrera).
- El mes queda en la URL. En pantalla estrecha la tabla se desplaza.
- Sin errores de consola del panel; solo `socket.io`, que `bench serve` no levanta.
- Al terminar se borraron los dos usuarios de prueba y sus permisos, y se apagó el servidor. De la cola compartida se quitaron sin ejecutar los dos `create_contact` de esos usuarios y se ejecutaron sus cinco `delete_dynamic_links`.

### KF-14.1 parte 2a · Entrega y revisión · 2026-12-18 · publicada (`9f345b2`)

Servidor de la sala de impuestos (§9.1–§9.7 del encargo), en tres iteraciones de Gemini.
- **Iteración 1:**
  - resumen del F-07 (`anexos_f07/resumen.py`), remanente (período anterior cerrado o indicado a mano), DocType `KontaFlow Descarga Anexo` y estado de cada anexo;
  - acuse PDF (`registrar_acuse_f07`), reglas nuevas de verificación, congelado de los CSV y del resumen al cerrar, y reapertura;
  - API: `indicar_remanente_anterior`, `registrar_acuse_f07`, `estado_impuestos_periodo`.
- **Iteración 2:**
  - corrigió sus pruebas: PDF de prueba válidos y percepción con las rutas reales del JSON;
  - creó auxiliares de prueba en `tests/utilidades_periodo.py`;
  - adaptó 36 pruebas existentes que declaran o cierran períodos, sin cambiar lo que comprueban. Valores esperados cambiados: bitácora de 6 a 8 filas (remanente y acuse), archivos al cerrar de 3 a 5 (anexos 1 y 2) y motivo de reapertura con anexos y acuse.
- **Doble revisión** (Sonnet y Gemini low): aprobada con cambios, sin bloqueantes. Hallazgos confirmados:
  - un CSV congelado con «Ñ» fallaba al descargarse, porque Frappe lo decodificaba como windows-1250 (reproducido);
  - el resumen de un período cerrado se recalculaba, y un 0.00 congelado se perdía por un `or`;
  - los períodos cerrados antes de 2a descargaban anexos vacíos;
  - menores: el acuse de un cerrado se podía borrar, el tamaño se comprobaba después de leer, el remanente no tenía tope y faltaban pruebas.
- **Iteración 3:**
  - lee los bytes crudos con `get_content(encodings=())`;
  - congela el origen del remanente (campo nuevo `f07_remanente_origen`), y un cerrado muestra su resumen congelado;
  - un cerrado sin acuse (anterior a 2a) genera los anexos en vivo y no registra la descarga;
  - corrige los menores y agrega una prueba por corrección.
  - El orquestador corrigió dos defectos de las pruebas nuevas: un remanente indicado a mano con el mes anterior cerrado, y un PDF falso que Frappe rechazaba antes de la validación.
  - Sonnet revisó la iteración 3: aprobada.
- **Verificación:**
  - `migrate` en `kf.localhost`;
  - suite completa con 152 unitarias, 495 de integración y 799 sin categoría, todas OK;
  - 9 mutaciones detectadas: informativos restados, remanente sin valor absoluto, «Descargado» con otra huella, cierre sin acuse, anexo con errores sin bloquear, cerrado regenerado en vez del congelado, reapertura sin vaciar el acuse, y lectura decodificada del CSV y del acuse.
- **Recorrido en `demo.localhost`** (copia `20261218_133017` con archivos, `migrate`), con Carnitas, noviembre de 2026:
  - el resumen da débito 10.40 (8.32 + 2.08), crédito 0.00 y, con remanente 0.00, IVA a pagar 10.40;
  - los anexos 1 y 2 pasan a «Descargado» y los 3 y 5 quedan «Vacío»;
  - cerrar sin acuse queda bloqueado; con el acuse, cierra y congela los anexos 1 y 2 y el resumen;
  - la descarga del período cerrado es idéntica byte a byte a la de antes del cierre;
  - borrar el acuse del período cerrado queda bloqueado;
  - la reapertura vacía lo congelado y el acuse, conserva el remanente y deja la bitácora;
  - al final se hizo rollback: la demo quedó como estaba y sin archivos nuevos.
- **Pendiente para decidir en 2b:** si se reabre un mes cuyo mes siguiente ya está cerrado, el siguiente conserva el remanente viejo sin aviso. Propuesta: avisar al reabrir.

### KF-14.1 parte 1 · Entrega y revisión · 2026-12-17 y 2026-12-18 · publicada (`1ffb69e`)

- **Entrega (Gemini, una iteración):** paquete `kontaflow_sv/anexos_f07/` (`formato`, `renta`, `anexo1`, `anexo2`, `anexo3`, `anexo5`, `servicio`), reporte «Anexos del F-07» con enlace en «Impuestos», `public/js/anexos_f07.js`, API `exportar_anexo_f07`, campo de la empresa `kf_renta_tipo_ingreso` (instalado en `after_install`, `after_migrate` y validado en `Company.validate`) y pruebas `test_anexos_f07_unit.py` y `test_anexos_f07_integracion.py`. Libros y clasificación de compras sin cambios.
- **Verificado por el orquestador:** `bench migrate` y `bench build`; unitarias OK; integración de anexos 4/4; libros de ventas, de compras y clasificación OK. Falta la suite completa.
- **Restos:** la integración de anexos deja dos proveedores de prueba en `kf.localhost` («PROVEEDOR EXCLUIDO DE PRUEBA» y «PROVEEDOR DE PRUEBA, S.A. DE C.V.»): corregir su limpieza en la iteración 2 y borrarlos.
- **Revisión** (Sonnet y Gemini low, contra el texto oficial guardado en `KF_Workspace/referencias_hacienda/guia_F07_v14_anexos_1_2_3_5.txt`). Para la **iteración 2**, todo según la guía:
  - anexo 3, columna O: **sin IVA**, G…M sin la N (decisión del 2026-12-18; punto 1 de arriba);
  - anexo 1, columna P: **sin IVA**, J + K + L + N sin los débitos M y O (decisión del 2026-12-18; la guía oficial no dice qué suma, el resumen de apoyo sí);
  - nombre del CSV: `F07_A{n}_<AAAAMM>.csv`, de 25 caracteres o menos y sin la empresa (decisión del 2026-12-18); el Excel de revisión conserva el nombre largo;
  - anexo 2, columna O: añadir EL SALVADOR al área centroamericana (la guía la incluye);
  - anexo 5, columna D: la fecha debe ser del mes del período (la guía no admite los tres meses anteriores del anexo 3);
  - sello de recepción vacío (anexos 1 y 5): error de la fila; también código de generación vacío (los cuatro anexos) y número de control vacío (anexo 1);
  - anexo 5, columna G: usar `sub_total` (neto de descuento, como el libro de compras), con prueba con descuento y control contra el libro;
  - columnas de Renta en «0» para períodos anteriores a enero de 2025 (anexos 1 y 2) y a febrero de 2024 (anexos 3 y 5), sin exigir el tipo de ingreso ni la clasificación;
  - NIT, NRC y DUI: quitar también plecas (`/`), aceptar solo dígitos y validar 14 dígitos (NIT) y 9 (DUI); si no, error;
  - menores: sumar los totales (P, T, O) con los importes ya cuantizados; el sello en mayúsculas y sin espacios; quitar tabuladores y caracteres de control de los textos; separar las pruebas que mezclan reglas y añadir las que faltan (FEX con tipo de ítem 3, códigos 7 y 9 en el anexo 2, El Salvador, períodos anteriores, sello vacío);
  - actualizar el encargo (§2, §5, §6 y §7) con estas correcciones antes de pasarlo.
- **Dudas del ejecutor resueltas por la revisión:** el sello vacío es error; el anexo 5 usa `sub_total`.
- **Iteración 2 (Gemini, 2026-12-18):** los 11 puntos de «Iteración 2: cambios» del encargo. 78 unitarias OK, `ruff` OK, integración 4/4. Doble revisión (Sonnet y Gemini low): sin bloqueantes; ninguna regla perdió su prueba al separar las 15 de la iteración 1. Hallazgos verificados: faltaban pruebas de los bordes de renta (enero de 2025 y febrero de 2024), del documento del sujeto en el anexo 5, del plazo de tres meses en `construir_anexo3` y de la agrupación del anexo 2 por tipo, operación e ingreso el mismo día; y una FEX con `tipoItemExpor` desconocido antes de 2025 salía en cero sin error.
- **Iteración 3 (Gemini, 2026-12-18):** ese error de la FEX en cualquier período y 19 pruebas nuevas. 97 unitarias OK. Mutaciones a mano: bordes de renta, plazo del anexo 3 y clave de agrupación del anexo 2 detectadas; la de la clave no se detectaba (la 01 y la 11 de la prueba también diferían en el tipo de ingreso) y el orquestador corrigió la prueba (empresa con tipo de ingreso 7).
- **Menores aceptados sin cambio:** el control del Excel compara importes redondeados contra el libro exacto (un DTE con más de dos decimales podría dar «No cuadra» por un centavo; es un control informativo); un NIT de 9 dígitos se trata como DUI (así lo dice §2).
- **Suite completa** (2026-12-18): 152 unitarias, 484 de integración y 757 sin categoría, todas OK. Corrió en parte antes de la iteración 3; lo que ésta tocó (anexos) se volvió a correr aparte: 97 unitarias y 4/4 de integración.
- **Restos:** los dos proveedores de la iteración 1 se borraron el 2026-12-18 con autorización de la persona responsable; la integración volvió a pasar y no dejó proveedores ni direcciones «DE PRUEBA».
- **Recorrido en `demo.localhost`** (2026-12-18, copia previa `20261218_110124`, `migrate` y `clear-cache`). Por decisión de la persona responsable, Carnitas quedó con «Tipo de ingreso de las ventas (Renta)» = «3 - Actividades Comerciales». Noviembre de 2026 de Carnitas (4 ventas contabilizadas: una 01, dos 03 y una 05; sin compras):
  - anexo 1: 3 filas, 20 campos; P sin IVA (30.00, 10.00 y 44.00), M = 13 % de L, la 05 en positivo, G y Q vacías, R = 1 y S = 3;
  - anexo 2: 1 fila del día, 23 campos, D a G en «N/A», N con IVA (18.08) y T = K…S;
  - anexos 3 y 5: CSV vacío (0 bytes) y Excel «Sin operaciones en el período»;
  - CSV `F07_A{n}_202611.csv` (17 caracteres), `;`, CRLF, ASCII; los cuatro Excel «Cuadra con el libro» y «Sin errores ni avisos»; cotejado contra los DTE (03: 74.00 y 9.62 de IVA; 05: 10.00 y 1.30; 01: 18.08).
- **Defecto encontrado en el recorrido y corregido por el orquestador:** la carpeta del reporte era `anexos_del_f07` (así lo pedía el encargo), pero Frappe la busca con `scrub(«Anexos del F-07»)` = `anexos_del_f_07`; la pantalla «Anexos del F-07» no cargaba los filtros y fallaba al generar (las descargas sí funcionaban). Se renombró la carpeta y sus tres archivos, se corrigió el encargo y la integración abre ahora el reporte con `frappe.desk.query_report.run` (mutación comprobada: con el nombre viejo falla). Integración 4/4 y el reporte corre en la demo con los cuatro anexos.
- **No cubierto en el recorrido:** la demo no tiene usuarios con permiso sobre Carnitas (solo Administrator); los permisos por empresa están en la integración.
- **Publicada** el 2026-12-18 (`1ffb69e`), con autorización de la persona responsable. Siguiente: la parte 2.

### KF-13.2 parte 2 · Entrega y revisión · 2026-12-17 · publicada (`2f16463`)

- **Entrega (Gemini, dos iteraciones):** `libro_ventas/exportacion.py` (Excel de los dos libros con openpyxl, sin plantilla: cabecera con NIT, NRC y giro, encabezado según modo y estado, fórmulas, fila de control, resumen de §4 en contribuyentes y línea de firma), API `exportar_libro_ventas`, `public/js/libro_ventas.js` y botón «Descargar Excel» en los dos reportes; seis campos nuevos en `KontaFlow Periodo` (`libro_ventas_contrib_*` y `libro_ventas_consumidor_*`), protegidos; el cierre congela los dos libros de ventas junto al de compras en la misma transacción y limpia todos los archivos si algo falla; la reapertura los vacía y conserva los `File` históricos.
- **Revisión:** Sonnet y Gemini low, sin bloqueantes. Sonnet halló un mayor: un período cerrado antes de esta versión daba el error falso de «huella alterada» (su afirmación de que la demo tenía un período así era falsa; el fallo, cierto). Iteración 2: mensaje propio («Este período se cerró antes de que KontaFlow guardara los libros de ventas…»), la bitácora de reapertura anota también los dos libros de ventas con su huella, y pruebas de período cerrado en Borrador, del cierre previo y de un fallo en el guardado tras crear los tres archivos. El orquestador ajustó la aserción exacta de la bitácora en `test_periodo_integracion` (cambio deliberado; también en `test_libro_definitivo_integracion`). Aceptado sin cambios: si `File.insert` escribe a disco y luego falla, ese archivo no se limpia (heredado de compras).
- **Verificación:** integración `libro_ventas_congelado` 10/10, `libro_ventas` 4/4, `libro_definitivo` 21/21, `periodo_integracion` 16/16, pruebas del libro de compras OK; 4 mutaciones detectadas (huella no comprobada al descargar, limpieza parcial tras un fallo, cierre previo tratado como huella alterada, reapertura sin vaciar un campo de ventas); suite completa 152, 480 y 679, todo OK; sin restos.
- **Recorrido en `demo.localhost`** (copia `20261217_163538` con archivos, restaurada al terminar): Carnitas, noviembre de 2026. El botón descarga los cuatro Excel (PRELIMINAR y BORRADOR con el período abierto); cuadran con la pantalla (contribuyentes 64.00 + 8.32 = 72.32; consumidor 18.08; resumen 80.00 y 10.40), con cabecera, control, resumen y firma. Al cerrar se guardan los tres libros; la descarga en Definitivo entrega el archivo guardado (misma huella `f44ae876e727`). La reapertura deja la bitácora con los tres libros y sus huellas. Con los campos vaciados a mano, la pantalla muestra el mensaje nuevo. No hay LibreOffice para recalcular las fórmulas; se revisaron leyéndolas.
- **Siguiente:** fase 2 cerrada; ver los pendientes del tablero.

### KF-13.2 parte 1 · Entrega y revisión · 2026-12-17 · publicada (`bb2c771`)

- **Entrega (Gemini, una iteración):** paquete `kontaflow_sv/libro_ventas/` (`_comun`, `signos`, `consulta`, `contribuyentes`, `consumidor`, `vista_previa`), reportes «Libro de Ventas a Contribuyentes» y «Libro de Ventas a Consumidor Final», enlaces en «Ventas» (sidebar y workspace) y pruebas `test_libro_ventas_unit.py` y `test_libro_ventas_integracion.py`. Compras no cambia. El resumen de operaciones se muestra en el mensaje del reporte de contribuyentes (tabla de 9 filas) y en cuatro tarjetas con los totales del período.
- **Revisión:** Sonnet y Gemini low, sin bloqueantes ni mayores. Corregidos por el orquestador: lectura de importes `NULL` como cero en la vista previa; comentario del `float` de las tarjetas (`report_summary` exige número; valor ya cuantizado); la integración comprueba el signo por fila de la 05 y la 06 (los totales solos no detectaban un intercambio). Aceptados sin cambios: los totales se suman sin redondear (los campos son de 2 decimales); los números de control irregulares van después de los regulares del mismo día y tipo; faltan integraciones de Borrador y de avisos del consumidor en el reporte (las cubren las unitarias y la consulta).
- **Verificación:** unitarias OK; integración del libro de ventas 4/4; pruebas del libro de compras sin cambios y OK; 5 mutaciones detectadas (05 en positivo, «Del No.» alfabético, agrupar sin punto de venta, IVA de los 01 recalculado entre 1.13, Definitivo con borradores); sin restos en `kf.localhost`.
- **Recorrido en `demo.localhost`** (copia `20261217_150155`, migración y menús importados): Carnitas, noviembre de 2026, Definitivo. Contribuyentes: 03 30.00, 05 −10.00, 03 44.00, total 64.00 con débito 8.32. Consumidor final: un 01 de 18.08, con IVA 2.08 tomado del DTE. Resumen: total del período 80.00 y débito 10.40. Los dos enlaces aparecen en «Ventas».
- **Suite completa:** 152, 470 y 670, todo OK; sin restos.
- **Siguiente:** la parte 2 (Excel y congelado).

### KF-M5 · Entrega y revisión · 2026-12-17 · publicada (`83ba826`)

Encargo [`KF-M5.md`](encargos/KF-M5.md): la 05 rebaja el saldo de la venta original. Ejecutor: Gemini, dos iteraciones.

**Iteración 1.** Gemini implementó:
- la resolución de la venta original para toda 05 (casos A a E y §3);
- `return_against` con `update_outstanding_for_self` = 0;
- avisos y línea informativa en la vista previa;
- el control antes de contabilizar y la bitácora;
- 559 líneas de unitarias y 556 de integración.

Problemas que corrigió el orquestador:
- **Regresión:** el §4 del encargo decía, por error de redacción del orquestador, que el lote no omite DTE con avisos. Gemini quitó la regla de 13.1b (el lote omite los DTE con avisos: revisión por excepción) y borró sus dos pruebas. Se restauraron la regla y las pruebas, se añadió el caso del aviso nuevo y se corrigió el encargo.
- El módulo de integración importaba dos auxiliares inexistentes. Se cambiaron por `_habilitar_inventario_empresa` y `_crear_producto_prueba`.

**Iteración 2.** La integración daba 3 de 7. Gemini corrigió los datos de las pruebas (importes de la plantilla y cuentas de enlace de la empresa con inventario): 7 de 7.

**Revisión.** Sonnet y Gemini low, sin bloqueantes ni mayores. Menores verificados contra el código:
- Los dos revisores coinciden en un menor: los mensajes del control llevaban «(Update Outstanding for Self)». Se quitó el inglés.
- Sonnet:
  - si dos borradores de 05 se crean contra la misma venta y la suma supera su saldo, el segundo se rechaza sin explicar la causa. El mensaje ahora indica que se elimine el borrador y se cree de nuevo;
  - faltaba la integración de una 05 sin devolución contra un 03 que movió inventario. El orquestador la añadió: rebaja el saldo y no mueve existencias. 8 de 8;
  - una 05 ya contabilizada sin rebajar saldo no muestra aviso en la vista previa. Se acepta: coherente con «no migrar»;
  - `borrar_pagos` borra todo el libro mayor de las empresas de prueba. Se acepta: está acotado a ellas y la suite queda sin restos.

**Verificación del orquestador:**
- **Integración:**
  - `test_nc_rebaja_saldo_integracion` 8 de 8;
  - facturas de venta 25, inventario 27 y bandeja de ventas 6, todo OK.
- **Suite completa:** 152, 466 y 652, todo OK y sin restos (empresas, usuarios, clientes, artículos, facturas, pagos y contactos).
- **Mutaciones, 5 de 5 detectadas en unitarias e integración:**
  - marca a 1 en el caso A;
  - sin `return_against` en el caso A;
  - caso E tratado como incompleto;
  - control sin comparar la marca;
  - cliente distinto aceptado.
- **Recorrido en `demo.localhost`:** omitido por decisión de la persona responsable (2026-12-17). La integración cubre el saldo, el asiento y la ausencia del aviso de ERPNext, y la demo queda como se aprobó para el auditor.

### KF-13.1c · Entrega y revisión · 2026-12-16 y 2026-12-17 · publicada (`103ec9c`)

**Parte 1** (método de valuación y almacén de ventas en el alta, costo en la partida, vista previa con la tabla «Productos» y marca de devolución en la 05). Ejecutor: Gemini, dos iteraciones.

**Revisión.** Sin bloqueantes. Los dos revisores coincidieron en un mayor:
- `get_stock_balance` exige permiso de lectura sobre `Item`, que Accounts Manager no tiene, así que la vista previa fallaba para un contador. Se cambió por `get_previous_sle`, que no comprueba permisos, y una prueba lo cubre con un usuario que solo tiene Accounts Manager y Accounts User.

Sonnet añadió otro mayor:
- la 05 con devolución estimaba el costo como una salida. Se adelantó la regla del §7: el costo sale de los `Stock Ledger Entry` de la venta original.

Menores resueltos en la iteración 2:
- un 11 sin `tipoItemExpor` deja la partida incompleta;
- también la deja incompleta un producto con costo cero;
- la hora se normaliza en una función única;
- los mensajes usan etiquetas cortas;
- las pruebas se dividieron, una regla por prueba, con una prueba simulada que fija los argumentos de `_get_incoming_rate`;
- se quitó una rama redundante del JS.

Pasan a la parte 2:
- la factura debe usar la misma `posting_time` que la vista previa;
- en la 05, descontar lo ya devuelto por otras notas de crédito;
- la venta original debe ser de tipo 01, 03 o 11;
- faltan pruebas de la 05 con varias filas y de capas de costo.

**Verificación del orquestador:**
- **Inventario por defecto en las empresas de prueba:** ERPNext crea las empresas con `enable_perpetual_inventory` 1 por defecto. Las empresas de prueba de 13.1b quedaban como empresas con inventario y fallaban 19 pruebas. El fixture ahora las crea con 0; el alta real ya lo fija según lo que elige el contador (en la demo solo Carnitas tiene 1).
- **Limpieza de clientes:** el fixture solo borraba los clientes que seguían enlazados a un DTE, y las pruebas de facturas e inventario borran sus DTE antes. Quedaban clientes de prueba que rompían dos pruebas de 13.1a según el orden de la suite. Ahora las clases de integración de ventas registran las claves de los clientes ficticios (`CLAVES_CLIENTES_PRUEBA`) y se borraron los restos.
- **Integración:** inventario 13, alta 4, bandeja de ventas 6, facturas de venta 25, partida 8 y subida de ventas 15, todo OK.
- **Suite completa:** 152, 444 y 607, todo OK y sin restos.
- **Mutaciones:** 11 de 12 detectadas (clasificación de líneas, 06, 05 sin marca, sin inventario, prefijo, espacios, existencias, devuelto mayor que vendido, lado y signo del costo). Sobrevive el costo cero en la 05 con devolución; su prueba pasa a la parte 2.

**Parte 2** (factura con salida de inventario, control antes y después de contabilizar, devolución contra la venta original y lote cronológico). Ejecutor: Gemini, tres iteraciones.

**Primera entrega.** En la integración fallaron 9 pruebas nuevas de inventario, sin errores de lógica contable:
- **Permiso:** ERPNext exige permiso de lectura sobre `Item` para crear una `Sales Invoice` con productos (`get_item_details.py:132`); Accounts Manager no lo tiene y Accounts User sí.
- **Datos de prueba:** un JSON de nota de crédito era inválido.
- **Prueba del lote:** creaba los DTE sin confirmarlos (commit).

**Revisión.** Sonnet y Gemini low, sin bloqueantes, coinciden en dos mayores:
- sin `sales_invoice_item`, ERPNext mostraba un aviso falso («Returned Item … does not exist») y no validaba cantidades por fila;
- con promedio ponderado, ERPNext devuelve al promedio vigente y no al costo de la venta original.

**Iteración 2:**
- el permiso se comprueba antes de crear la factura, con un mensaje claro (rol «Accounts User» o «Stock User»), también en el lote;
- `sales_invoice_item` se llena repartiendo la cantidad entre las filas originales;
- un precio devuelto mayor que el original deja la partida incompleta, salvo con promedio ponderado;
- la vista previa con promedio ponderado estima igual que ERPNext;
- el redondeo usa `flt` igual que ERPNext;
- el lote se ordena por la fecha y hora contables;
- el control comprueba el signo de los `Stock Ledger Entry`;
- se añadieron pruebas;
- el orquestador corrigió una clave de cuenta en una prueba.

**Iteración 3.** Sonnet, en su segunda ronda, pidió que la 05 tome el costo del `Stock Ledger Entry` de su fila original (`voucher_detail_no`) y no el promedio del producto. Además se añadieron dos pruebas cuyas mutaciones sobrevivían, y la vista previa usa el mismo redondeo que la factura.

**Verificación del orquestador:**
- **Integración, tras la iteración 3:** inventario 27 y facturas de venta 25, todo OK y sin restos. Antes ya habían pasado, tras la iteración 2, bandeja de ventas, subida de ventas, lote de compras y fixtures.
- **Suite completa tras la iteración 2:** 152, 458 y 635, todo OK y sin restos.
- **Mutaciones de la parte 2:** 9 de 9 detectadas (truncado, salto de las líneas de costo en el mapeo, `update_stock`, control de `update_stock`, orden del lote, hora en el orden, `return_against`, fila de ajuste y costo por fila).
- La **suite completa final tras la iteración 3** la detuvo la persona responsable al cerrar la sesión: está **pendiente**.

**Demo** (`demo.localhost`, copia `20261216_183935` antes de migrar):
- migrada con el código de 13.1c;
- en Carnitas: método PEPS, almacén de ventas «Productos terminados - CAR» y la cuenta ficticia nueva «3107 - AJUSTES DE INVENTARIO INICIAL - CAR» (patrimonio, contrapartida de las existencias iniciales);
- productos CAR-001 Lomo de res, CAR-002 Costilla de res y CAR-003 Carne molida (unidad libra);
- existencias iniciales: `MAT-STE-2026-00001` del 1 de noviembre (lomo 50 a $7.00, costilla 40 a $5.50, molida 60 a $4.25) y `MAT-STE-2026-00002` del 5 de noviembre (lomo 20 a $7.60, para mostrar PEPS);
- todavía no se ha subido ninguna venta.

**Cierre del 2026-12-17 (orquestador):**
- **Suite completa final, primera pasada:** 152 y 458 OK, pero 1 error en la última fase (639). La prueba `test_servicio_05_moving_average_llama_get_incoming_rate_y_usa_respaldo_si_da_cero` (iteración 3) simulaba `frappe.db` sin simular `precision_y_redondeo_factura_venta`. Con el meta de `Sales Invoice Item` fuera de la caché, `frappe.get_meta` lo carga con `frappe.db.get_value(fieldname=…)` y la simulación falla. Se reprodujo siempre con `clear-cache` y el módulo solo. Corrección solo en la prueba: simula esa función, como la prueba vecina. Con la caché fría pasa, y la mutación (anular la rama de promedio ponderado) se sigue detectando.
- **Suite completa final, tras la corrección:** 152, 458 y 639, todo OK y sin restos (empresas, usuarios, clientes, proveedores, artículos y contactos en cero).
- **Recorrido en el navegador** (`demo.localhost`, copia `20261217_120705` antes de empezar; capturas en `KF_Workspace/demo/capturas_ventas_inventario_2026-12-16/`):
  - **Subida:** el 03 de lomo, el 01 de costilla y el 03 de molida y lomo se crean. La 05 fue rechazada porque su `resumen.totalIva` quedó en 13.00, el valor de la plantilla. La regla está bien: en las notas, el IVA sale de `totalIva`. Se corrigió el generador ficticio (`generar_ventas_carnitas.py`) y la 05 se creó al volver a subirla. Los otros tres salen como «Ya existía».
  - **Vista previa del 03:** partida cuadrada, costo $21.00 (3 × $7.00), existencias 70.
  - **Factura** `ACC-SINV-2026-00033`, a las 09:00 del DTE: lomo de 70 a 67 y de $502 a $481.
  - **05 marcada como devolución**, partida con costo $7.00. Nota de crédito `ACC-SINV-2026-00034` contra la 00033:
    - el `Stock Ledger Entry` entra 1 lb a $7.00 (lomo 68, $488);
    - en el mayor: Ventas $10 y IVA $1.30 al debe, Clientes $11.30 al haber, Inventario $7 al debe y Costo $7 al haber.
  - **Lote** del 01 y el 03 restantes: 2 contabilizados, `00035` y `00036`, con la hora de cada DTE. PEPS cuadra:
    - costilla 38, −$11.00;
    - molida 56, −$17.00;
    - lomo 66, −$14.00 (2 × $7.00).
- **Hallazgos menores del recorrido** (no bloquean):
  - (a) Al validar la nota de crédito, ERPNext muestra «Vemos que Credit Note se ha creado contra… desmarque la casilla “Actualización pendiente para mí”». Mezcla inglés y confunde al contador. Sale porque la nota se crea con `update_outstanding_for_self` = 1: la devolución queda como saldo propio y no rebaja el pendiente de la factura original. **Decisión contable pendiente de la persona responsable.**
  - (b) La tabla «Productos» muestra la unidad del producto en inglés («Pound»); va a KF-21.3.
  - (c) Las ventas ficticias traen como emisor «EMPRESA DE PRUEBA, S.A. DE C.V.» (plantilla de las pruebas), no Carnitas. Hay que cuidarlo en los datos de KF-30.

**Decisiones de la persona responsable (2026-12-17):**
- **Datos de la demo:** se quedan todos, es decir, las existencias iniciales y las cuatro ventas de Carnitas con la devolución. Anotado en `KF_Workspace/demo/GUION_DEMO.md`.
- **Punto (a):** la 05 debe rebajar el saldo pendiente de la venta original (`update_outstanding_for_self` = 0). Va al encargo menor **KF-M5** ([`KF-M5.md`](encargos/KF-M5.md)). Si la venta original no está en KontaFlow, la nota queda como saldo a favor del cliente, con aviso.
- **Commit y push** de KF-13.1c autorizados. El borrador `docs/VISION_SISTEMA_E_IA.md` queda fuera, sin seguimiento.

**Para KF-29:** los contadores de empresas con inventario necesitan el rol «Accounts User» además de «Accounts Manager».


### KF-13.1b · Entrega y revisión · 2026-12-16 · publicada (`9a3da8e`)

**Parte 1** (cuentas nuevas, partida de venta, vista previa, bandeja y checklist). Ejecutor: Gemini (`gemini-4-neon-medium`), una iteración.

**Entrega.**
- Tres papeles nuevos, con propuesta automática y exclusiones cruzadas.
- `partida/venta.py` (`construir_partida_venta`, `signo_venta`) y `partida/servicio_venta.py`.
- Renderizado compartido de la partida en `public/js/partida_propuesta.js`, usado por los formularios de compra y de venta.
- `bandeja/servicio.py` admite un parámetro `doctype`, limitado a los dos DTE; cuatro API de ventas.
- Siete comprobaciones de ventas en la checklist del período.

**Revisión.** Sonnet y Gemini low, sin bloqueantes ni mayores. Los menores pasan a la parte 2:
- una prueba del 03 que mezcla varios motivos;
- pruebas de JS que solo buscan cadenas;
- tres pruebas sin docstring de mutación;
- `DOCTYPE_DTE_VENTA` repetido en tres archivos;
- la propuesta de «Tributos especiales» sin exclusión de IVA, percepción ni retención;
- una prueba de integración que deja una cuenta en el cliente.

**Verificación del orquestador.**
- Integración: bandeja de ventas 6, bandeja de compras 20, período 16 y partida 8, todo OK. `test_cuentas_enlace_integracion` tenía fijo el número de campos de cuentas: el orquestador lo pasó de 13 a 16 (y de 12 a 15), y entonces pasó.
- Suite completa: 152, 406 y 524, todo OK y sin restos.
- 11 mutaciones detectadas: base del 01, IVA del 01 a contribuyentes, retenciones al Haber, percepción al Debe, identidades del 01 y del 11, tributo 20 sumado, signo de la 05 y dos de la propuesta.
- Navegador en `demo.localhost` (copia `20261216_141831`): partidas del 01, 03, 05 (lados invertidos) y 11 (flete y seguro). El formulario de compras sigue igual con el JS compartido, y «Pasar a revisión» deja su entrada en la bitácora. Capturas en `KF_Workspace/demo/capturas_ventas_partida_2026-12-16/`. Después se borró lo creado.

**Parte 2** (factura de venta, control antes de contabilizar y lote). Ejecutor: Gemini, dos iteraciones; la segunda, solo de pruebas.

**Entrega.**
- `factura_venta/` (`reglas.py`, `servicio.py` y `lote.py`) y campo `kf_dte_venta` en `Sales Invoice`.
- Campo de flujo `factura_venta` en el DTE.
- Hooks de `Sales Invoice`, que solo actúan con `kf_dte_venta`.
- `util_lote.py` admite los dos DocType, con compras sin cambios.
- Botones «Crear factura de venta» y «Aprobar en lote».
- La checklist usa el enlace real a la factura.
- Además, los menores de la parte 1, incluido `DOCTYPE_DTE_VENTA` definido una sola vez en `ingesta/dte_venta.py`.

**Revisión.** Sonnet y Gemini low, sin bloqueantes ni mayores en el código. Menores de pruebas, resueltos en la iteración 2:
- la prueba del control dependía de un rechazo de ERPNext («Due Date cannot be before Posting Date»);
- faltaban pruebas de rechazo de `crear_factura_venta` y de la cabecera;
- el lote tenía aserciones débiles;
- había pruebas con varios motivos.

**Verificación del orquestador.**
- En la integración de la iteración 1 fallaron 3 pruebas. Dos tenían datos de prueba que no cuadraban y la del control era la del rechazo de ERPNext. ERPNext acepta `Sales Invoice` sin `item_code`, y el libro mayor del 01, 05, 06 y 11 cuadró a la primera.
- Ajustes del orquestador, solo en pruebas:
  - **System Manager:** la prueba de «rol sin permiso» usaba un System Manager. Ese rol sí es de revisión, pero ERPNext no le da permiso para crear `Sales Invoice` (igual que `Purchase Invoice` en compras). Ahora la prueba comprueba ese rechazo y que el DTE no cambie.
  - **Limpieza sin confirmar:** la clase de integración no confirmaba su limpieza. Como el lote confirma (commit) cada DTE, quedaban empresas, facturas y clientes de prueba. Esos clientes sobrantes hacían fallar dos pruebas de 13.1a en la suite. Se añadió `frappe.db.commit()` a la limpieza, como en `test_factura_compra_lote_integracion`, y se borraron los restos de `kf.localhost`.
- Suite completa final: 152, 431 y 558, todo OK y sin restos.
- 8 mutaciones detectadas: retenciones en positivo, 05 sin invertir impuestos, 05 sin `is_return` y cuatro de elegibilidad del lote.
- Navegador en `demo.localhost`, con copias `20261216_141831` y `20261216_153632`:
  - Cuentas nuevas creadas a mano y asignadas en Gasolinera (210405 FOVIAL Y COTRANS POR PAGAR) y Carnitas (210405 IVA PERCIBIDO 1% POR PAGAR y 110604 RENTA RETENIDA A FAVOR), también en sus catálogos de Excel. La propuesta automática las encontró solas.
  - Gasolinera, 01 con FOVIAL y COTRANS: partida, «Crear factura de venta» y «Validar» en ERPNext. El DTE queda «Contabilizado» y el libro mayor da Clientes 48.20 al Debe; Ventas 40.00, IVA consumidor 5.20 y FOVIAL y COTRANS 3.00 al Haber.
  - Carnitas, «Aprobar en lote» de 4 DTE (03 con percepción y retenciones, 03, 05 y 11): 4 contabilizados. El libro mayor de cada factura es igual a su partida; el 03 reparte percepción, IVA retenido y renta retenida en sus cuentas, y la 05 queda invertida.
  - Capturas en `KF_Workspace/demo/capturas_ventas_factura_2026-12-16/`. Después se borró todo lo creado.

**Notas que quedan:**
- En la factura de ERPNext la columna «Elemento» sale vacía, porque no hay artículo; el concepto va en la descripción. Con 13.1c, las empresas con inventario usarán artículos.
- `saldoFavor`, sin modelar: un DTE con saldo a favor queda descuadrado y se revisa a mano.
- La factura de venta sigue el mismo diseño que compras: solo comprueba que la fecha de contabilización caiga en el período, no `due_date`.

### KF-13.1a · Entrega y revisión · 2026-12-16 · publicada (`a326160`)

**Ejecutor:** Gemini (`gemini-4-neon-medium`), dos iteraciones. Encargo [`KF-13.1a.md`](encargos/KF-13.1a.md): DTE de venta, cliente y subida.

**Entrega.**
- Parser `ingesta/dte_venta.py` para 01 v2, 03 v3 y v4, 05 y 06 v4 y 11 v3. Reutiliza los ayudantes de compras, que no cambian.
- Ingesta `ingesta/servicio_venta.py` con el mismo contrato que compras: período antes de escribir, «existente» o conflicto, concurrencia y permisos. Mensajes cruzados de compra y venta.
- Módulo `clientes/`: `kf_documento_normalizado` único en `Customer` con su parche de relleno; clave por tipo. En el 01 solo cuentan el NIT (36) y el DUI (13); sin ellos, «Consumidor final» único. En el 11, `EXT-{país}-{documento}`. Grupo y territorio hoja.
- DocType `KontaFlow DTE Venta` con cuatro tablas hijas propias, permisos idénticos a compras y solo lectura.
- Lote generalizado, API `ingestar_lote_dte_venta` y página «Subir DTE de venta». El JS de subida pasa a `public/js/subida_dte.js`, compartido con compras.
- Navegación de Ventas.

**Iteración 2** (integración y revisión de la 1):
- **Bloqueante por error del encargo:** se pedía la raíz «All Customer Groups» como grupo del cliente, y ERPNext exige un grupo hoja. Ahora se usa un grupo hoja.
- Parche para los `Customer` existentes (mayor, Sonnet).
- Pruebas de los cuadres que sobrevivían a la mutación (mayor, Sonnet).
- Pasaporte numérico tratado como DUI (menor).
- Pruebas separadas por regla, permisos en tres casos, cliente existente con advertencia y `Customer` duplicado (menores de los dos).

**Ajustes del orquestador:**
- orden fijo (`order_by`) al elegir el primer grupo y el primer territorio hoja;
- dos pruebas antiguas que apuntaban al lugar anterior: la pestaña fiscal de `Customer` ahora incluye `kf_documento_normalizado`, y el mensaje de lectura local está en el JS compartido.

**Doble revisión.**
- Ronda 1: Sonnet, 2 mayores y menores; Gemini low, 1 mayor (descartado, ver notas) y 1 menor.
- Ronda 2: los dos aprueban, sin hallazgos de peso.

**Verificación del orquestador.**
- Integración: ventas 15, subida de compras 6, proveedores 19, ingesta de compras 51, navegación 4 y campos fiscales 9, todo OK.
- Suite completa: 152, 400 y 503. Los dos únicos fallos eran las pruebas antiguas ya ajustadas, que se volvieron a correr en verde. Sin restos.
- Mutaciones detectadas:
  - quitar el cuadre de `totalGravada` del 11;
  - quitar el de `montoTotalOperacion` del 01;
  - quitar el de exenta o no sujeta del 01;
  - aceptar un ítem de nota fuera de `documentoRelacionado`;
  - aceptar un pasaporte como clave.
- Navegador en `demo.localhost` (copia `20261216_125746`), con JSON ficticios emitidos por Carnitas:
  - 6 creados (01 con y sin receptor, 03, 05, 06 y 11);
  - rechazos: compra subida a ventas, emisor ajeno y JSON inválido, cada uno con su mensaje;
  - los repetidos salen «Ya existía»;
  - lista y formulario de solo lectura;
  - la página de compras sin cambios;
  - navegación de Ventas.
  Después se borró todo lo creado y se vació la cola de la demo. Capturas en `KF_Workspace/demo/capturas_ventas_2026-12-16/`.

**Notas que quedan:**
- Para 13.1b: el formulario muestra códigos («Tipo de DTE: 11», «Tipo de documento: 37») en lugar de su nombre, y la ruta dice «KontaFlow DTE Venta».
- Cuadres del 11 (`montoTotalOperacion` con flete, seguro y `totalNoOnerosas`): solo se valida `totalGravada`. Confirmar con el manual o el auditor.
- Al corregir a mano el NIT de un cliente o de un proveedor, `kf_documento_normalizado` conserva el valor anterior: mismo diseño que KF-09. Decidir para los dos (Gemini low).
- Nombres «proveedor» reutilizados para clientes (`normalizar_documento_proveedor`, etc.): candidatos a un módulo neutro.
- Lectura de Excel, para más adelante.

### KF-M4 · Entrega y revisión · 2026-12-16 · publicada (`6159cf4`)

**Ejecutor:** Gemini (`gemini-4-neon-medium`), dos iteraciones. Encargo [`KF-M4.md`](encargos/KF-M4.md): hallazgos del alta de las tres empresas de `demo.localhost`.

**Entrega.**
- (b) Tres reglas nuevas en `proponer_cuentas_enlace`, que solo proponen con un único candidato:
  - `iva_percibido`: Activo, «PERCIBIDO/PERCIBIDA/PERCEPCION» con IVA propio o de la madre directa, sin «POR PAGAR» ni marcadores de retención;
  - `iva_retenido`: Activo, «RETENCION/RETENIDO/RETENIDA» con IVA, sin «RENTA», «POR PAGAR», «TERCEROS», marcadores de percepción ni de crédito fiscal;
  - `retencion_iva_por_pagar`: Pasivo, marcadores de retención con IVA, sin «RENTA» ni retenciones laborales (ISSS, AFP, INSAFORP, IPSFA, PLANILLA).
- 12 pruebas unitarias nuevas, cada una con la mutación que detecta (unitarias de enlace: 44).
- (c) La ficha del paso 1 muestra «código · descripción» de los cinco campos del catálogo de Hacienda, con una sola lectura; si falla, enseña el valor guardado.
- (a) Orquestador: sección «Cola de trabajos en segundo plano (worker)» en `DESARROLLO_LOCAL.md` y aviso en el guion de la demo.

**Iteración 2** (revisión de la 1): la lectura del catálogo con `frappe.db.get_list` no se resolvía nunca si la petición fallaba, así que la ficha quedaba en «Cargando…» (mayor, Sonnet); se pasa a `frappe.call` con `silent`, `error` y, por ajuste del orquestador, `always`, porque algunos manejadores de `request.js` (403 «Not permitted», timeouts de consulta) no llaman a `error` (lo señalaron los dos revisores en la ronda 2). Además, exclusiones cruzadas entre percepción, retención y crédito fiscal, y retenciones laborales fuera de `retencion_iva_por_pagar` (menores de Sonnet).

**Doble revisión.** Ronda 1: Sonnet, un mayor y dos menores; Gemini low, sin hallazgos. Ronda 2: los dos, el caso residual de `always` (corregido) y un menor aceptado: con 403, 404 o 500 Frappe sigue mostrando su diálogo de error aunque la ficha se pinte; `silent` no lo evita.

**Verificación del orquestador.**
- Mutaciones, todas detectadas: sin «RENTA» o sin las laborales en `retencion_iva_por_pagar`; sin exigir IVA en `iva_percibido`; proponer con dos candidatos; sin «TERCEROS», sin exclusión cruzada o sin la de crédito en `iva_retenido`; `iva_retenido` recorriendo pasivos.
- Propuestas en las empresas de la demo: Gasolinera 110602 y 110603; Tienda 110402; Carnitas 110602, 110603 y 210204. Las demás no cambian.
- Catálogo real del auditor (solo conteos): los tres papeles nuevos sin candidatos, sin regresión en los demás.
- Integración de alta: cuentas de enlace 8, alta 4, página 4, en verde.
- Suite completa: 152, 384 y 457, todo OK; ruff limpio. Sin restos de datos ni de archivos.
- Navegador (`demo.localhost`): ficha con «47300 · Venta de combustibles…», «06 · San Salvador», etc. en las tres empresas; con la lectura forzada a 500, 403 «Not permitted» y red caída, la ficha se pinta con el valor guardado.

**Notas que quedan:** las exclusiones laborales son por subcadena, así que un nombre como «RETENCION IVA 1% … PLANILLA DE PROVEEDORES» queda sin propuesta (falso negativo seguro: se asigna a mano). La cola de `kf.localhost` (unos 450 trabajos) sigue sin procesar, a decisión de la persona responsable.

### KF-04.4.2 · Entrega y revisión · 2026-12-14

**Entrega (Gemini, una iteración, sin dudas).**
- API `verificar_periodo`: importes como texto con dos decimales.
- JS compartido `public/js/libro_compras.js` (`kontaflow.descargar_libro_compras`), que usan el reporte y el diálogo.
- Diálogo de verificación al declarar y al cerrar: bloqueos, avisos, resumen y aviso de congelado. Para confirmar pide tres pasos: descargar el libro preliminar, marcar la casilla y escribir el nombre del período.
- Reapertura con avisos: desde «Cerrado» exige una casilla.
- Estado «bloquea», en rojo, en cuatro puntos de la lista de comprobación, con un verificador nuevo de DTE contabilizados sin factura validada.

**Ajustes del orquestador.**
- Tres pruebas antiguas adaptadas: dos estructurales del reporte, que buscaban el `fetch` en el JS del reporte, y una del lote, que esperaba `aviso`.
- Ayuda del campo de confirmación escapada.
- `secondary_action` en el diálogo con bloqueos: sin ella, Frappe deja oculto el pie y el botón «Cerrar» no aparecía, cosa que se vio en el navegador.

**Revisión.**
- Sonnet: aprobado con menores. Gemini low: aprobado.
- Menores aplicados: la ayuda sin escapar y el botón «Cerrar».
- Menores descartados:
  - el título del diálogo es correcto, porque Frappe lo pinta con `.html()`;
  - `flt` solo se usa para mostrar;
  - el serializador acepta valores no Decimal, que hoy no llegan.

**Verificación.**
- Suite completa: 152 / 384 / 445 en verde con un solo fallo, el de la prueba del lote que esperaba `aviso`; ajustada y repetida en verde.
- Mutaciones 3 de 3: la API devuelve `float`, el verificador nuevo siempre `ok` y el reporte sin la función compartida.
- Sin restos.

**Navegador** (empresa ficticia RP2, datos borrados al terminar).
- Lista de comprobación con dos puntos en rojo y la frase debajo.
- Diálogo con bloqueos: sin botón de confirmar y con «Cerrar».
- Sin bloqueos:
  - el botón se activa solo con los tres pasos; Enter no los salta, el nombre mal escrito tampoco, y se aceptan mayúsculas y espacios;
  - la descarga se llama `…_preliminar.xlsx`;
  - con un error simulado del servidor, el diálogo sigue abierto;
  - declarar y cerrar funcionan, y el cierre muestra el aviso.
- Reapertura desde «Cerrado»: exige la casilla, y Ctrl+Enter no la salta. Desde «Declarado»: muestra el aviso y no lleva casilla.
- Sin errores de JS.

**Notas.**
- «DTE sin clasificar para los anexos» cuenta todos los DTE no descartados, mientras que el bloqueo del servidor cuenta solo los contabilizados. No da falsos bloqueos, porque un DTE no contabilizado ya bloquea por otro punto.
- Las pruebas del JS son de texto, no de comportamiento. El comportamiento quedó comprobado en el navegador.

### KF-M3 · Entrega y revisión · 2026-12-14

**Ejecutor:** Gemini (`gemini-4-neon-medium`), una iteración. Encargo [`KF-M3.md`](encargos/KF-M3.md): 25 menores de KF-09, KF-10.1, KF-10.2, KF-10.3, KF-05-6 y KF-04.4.1.

**Entrega.**
- `util_traduccion._`, que importa `frappe` dentro de la función. `periodo/reglas.py` vuelve a ser puro. Los `MENSAJE_LOTE_*` se traducen como literales. `validar_acceso_tanda` ya no tiene parámetros inyectables.
- Bandeja:
  - confirmaciones en singular y plural, con el texto de «Aprobar y contabilizar» aclarado;
  - columnas del resumen compartidas;
  - guarda del lote con `finally`;
  - número escapado.
- Período y libro:
  - cuadre real, con un DTE pasado a otra empresa: lo atrapa el cuadre de filas del libro;
  - bloqueos en tres pruebas;
  - alteración real del archivo en disco;
  - pruebas de `_eliminar_archivo_huerfano`;
  - **punto 15: un usuario de otra empresa no puede leer el `File` congelado** (`has_permission` y `is_downloadable` en falso).
- Factura: bitácora de `sincronizar_dte_*` en una sola función, pruebas con mensajes completos, nota de crédito con signo y lista tras `clean_html`.
- Partida y lote: `cuentas=None` explícito, `patch` de permisos acotado a `Account`, docstring y `side_effect` por argumentos.
- Proveedores:
  - el mensaje de duplicado explica cómo resolverlo;
  - `cuenta_gasto_proveedor` responde igual si el proveedor no existe o si no hay permiso;
  - prefiltro SQL en la búsqueda de duplicados;
  - dos pruebas de edición.

**Ajustes del orquestador.**
- Prefiltro SQL `REGEXP_REPLACE(tax_id, '[^0-9]', '')`: no depende de qué espacios reconozca MariaDB, y Python sigue filtrando. Se añadió el caso del espacio duro. La mutación mostró que el MariaDB local ya reconoce U+00A0 con `[[:space:]]`, así que el cambio no corrige un fallo real; el docstring lo dice.
- La prueba unitaria fija el prefiltro.
- `al_confirmar` se protege para soltar la guarda si falla (menor de los dos revisores).
- La cabecera del nombre según el DTE pasa a «Emisor»: con «Proveedor» se repetía la de la columna del proveedor enlazado.

**Doble revisión.** Sonnet y Gemini low: **«aprobado con menores»**, sin bloqueantes. El único menor de código (`al_confirmar`) quedó corregido.

**Verificación del orquestador.**
- Integración de los módulos tocados en verde: proveedores 19, período 16, libro definitivo 19, factura 34, lote de facturas 9 y partida 8. Unitarias 189.
- Suite completa: 152, 382 y 442, todo OK. Sin restos de datos ni de archivos.
- Mutaciones:
  - sin prefiltro → la falla la unitaria;
  - `cuenta_gasto_proveedor` distingue «no existe» → falla;
  - sin el cuadre de filas del libro → fallan 2;
  - prefiltro con `[[:space:]-]` → solo lo detecta la unitaria (ver arriba).
- Navegador (empresa ficticia, 3 DTE, todo borrado):
  - con 1 DTE: «…para el DTE seleccionado si no tiene advertencias, tiene la clasificación de los anexos, su partida cuadra y su cuenta de gasto está asignada. Si no cumple, se saltará.»;
  - con 3: «…de los 3 DTE seleccionados…»;
  - igual en «Aplicar clasificación por defecto» y «Clasificar»;
  - la guarda queda libre tras cancelar y tras el lote;
  - cabeceras «Emisor» y «Proveedor», también tras refrescar;
  - sin errores de JS.

**Notas que quedan (no bloquean; para la revisión de traducciones, KF-21.3):**
- Los literales de `MENSAJE_LOTE_*` están duplicados en las constantes y dentro de `_()`. Una prueba compara los dos.
- `clasificacion/servicio.py` pasa variables a `_()` en dos puntos. `clasificacion/lote.py` no traduce `MENSAJE_CLASIFICACION_MANUAL_NO_SUSTITUYE`.
- No se comprobó si cerrar `frappe.confirm` con la X o con Escape llama a la rama «No». Si no la llama, la guarda queda activa hasta recargar; el comportamiento es anterior a este encargo.
- `cuenta_gasto_proveedor` no tiene llamador en el JS, así que no hubo aviso que revisar.

### KF-04.4.1 · Entrega y revisión · 2026-12-14

**Ejecutor:** Gemini (`gemini-4-neon-medium`), dos iteraciones. Encargo: sección KF-04.4.1 de [KF-04.4](encargos/KF-04.4.md).

**Entrega.**
- `consultar_dte_libro(company, periodo, modo)`: «Definitivo» solo lee DTE «Contabilizado» y «Borrador» queda como antes. `vista_previa`, `generar_libro_compras`, el reporte (filtro «Modo», por defecto «Definitivo») y `exportar_libro_compras` reciben el modo.
- Columnas Q, R, S y T en el reporte (texto) y en el Excel (AF a AI, código entero, fuera de totales y control).
- A1 y nombre del archivo según modo y estado: `_borradores`, `_preliminar` o `_definitivo`.
- `verificar_periodo` y bloqueos al declarar y al cerrar: DTE sin contabilizar, contabilizados sin clasificar, contabilizados sin factura validada y, al cerrar, cuadre del libro con los totales. Se evalúan después de bloquear el período, con `FOR UPDATE` sobre los DTE.
- Confirmación escrita (`confirmacion` = título del período) para «Declarado» y «Cerrado».
- Al cerrar se guarda el Excel definitivo como `File` privado con su SHA-256. La descarga de un período cerrado entrega ese archivo y comprueba la huella. El archivo no se puede borrar (también Administrator). Al reabrir se conserva como histórico y la bitácora lo anota.
- `_calcular_totales_periodo` cuenta ahora solo los DTE «Contabilizado» (coherente con el bloqueo).
- Iteración 2 (por la revisión): el archivo se borra del disco si el cierre falla después de crearlo. El libro congelado se lee sin permisos de usuario (`get_all`) y el cierre falla si sus filas no coinciden con los totales. Pruebas añadidas y siete pruebas de otros módulos adaptadas (`forzar_estado_periodo` donde la transición no es lo probado).

**Ajustes del orquestador (solo pruebas).** UOM «Nos» en `marcar_dte_contabilizado_para_prueba`; `test_libro_compras_periodo.py` adaptado al modo; parche de `exportacion._tiene_acceso` en `test_libro_compras_exportacion.py`; el doble de `get_list` de la prueba 12 solo vacía las lecturas con permisos (`get_all` delega en `get_list`).

**Doble revisión.** Iteración 1: Sonnet y Gemini low **aprueban con menores**; los dos mayores de Sonnet (archivo huérfano y libro dependiente de permisos) se corrigieron en la iteración 2, que Sonnet **aprueba con menores**.

**Verificación del orquestador.**
- `migrate` OK. Suite completa: 152 unitarias, 375 de integración y 428 sin categoría, todo OK.
- Mutaciones detectadas (6 de 6): sin filtro «Contabilizado»; sin bloqueo de DTE sin contabilizar; la descarga de un cerrado regenera; sin comprobar la huella; el congelado lee con permisos; sin borrar el archivo huérfano.
- Sin restos: empresas, DTE, facturas, períodos, `Accounting Period`, `File` y archivos `_definitivo` en disco. Los 20 `Error Log` son del 10 de noviembre.
- Navegador (`kf.localhost`, datos ficticios creados y borrados; junio de 2025 con dos DTE contabilizados y uno recibido):
  - «Definitivo» muestra 2 filas y «Borrador» 3, con las columnas Q a T; el filtro muestra «Junio 2025».
  - Descargas: `…_preliminar.xlsx` (A1 «PRELIMINAR (período «En revisión»…»), `…_borradores.xlsx` (A1 «BORRADOR…», tercera fila con AF:AI vacías) y, tras cerrar, `…_definitivo.xlsx` (A1 «LIBRO DE COMPRAS», huella igual a la guardada). AF:AI: `1 2 2 2` y `1 1 1 6`.
  - «Marcar como declarado» con el DTE recibido: «Hay 1 DTE sin contabilizar en el período (1 recibido)…». Tras descartarlo, sin confirmación: «Para declarar el período escriba su nombre exacto: «Junio 2025».»; con «  junio 2025 » declara.
  - Cerrado: mensaje «Libro congelado el … · SHA-256 4f16544c28a8.», campos de solo lectura llenos, `File` privado.
  - Reapertura: campos vacíos, `File` conservado y bitácora «… · Libro congelado anterior: …_definitivo.xlsx (SHA-256 4f16544c28a8)». Borrarlo, también como Administrator: «El libro de compras congelado de un período no se puede eliminar.» (con el período cerrado, Frappe lo impide antes por estar en el campo Attach).

**Pendientes (menores, al encargo intermedio KF-M3 antes de KF-04.4.2).**
1. `periodo/reglas.py` importa `frappe` y define su propio `_`; ya no es puro.
2. La prueba del cuadre (bloqueo 4) parchea `_calcular_totales_periodo`; no hay prueba de una diferencia real.
3. `test_bloqueos_al_declarar_pendiente_sin_clasificar_y_factura_cancelada` encadena tres bloqueos en una prueba.
4. La prueba de alteración en disco tiene dos ramas (archivo real o `get_content` parcheado) y no dice cuál corrió.
5. Falta una prueba directa de `_eliminar_archivo_huerfano` (otro `File` con la misma URL, error al borrar). El listado de `private/files` de la prueba atómica podría dar falsos fallos con escrituras en paralelo.
6. El `File` privado se puede bajar por `/private/files/` con permiso de lectura sobre el período, sin `export` ni verificación de huella; comprobar que las User Permissions por empresa lo cubren.
7. Decisión 8: Frappe no permite un título visible distinto del `name` del reporte; el menú ya dice «Libro de compras».

### KF-05-6.2 · Entrega y revisión · 2026-12-14

**Entrega (Gemini, una iteración).** Base `8d7d3b4`.
- `motivo_no_clasificable`, `aplicar_clasificacion_por_defecto_dte` y el módulo `clasificacion/lote.py`, con dos APIs:
  - `clasificar_lote_dte_compra`;
  - `aplicar_clasificacion_por_defecto_lote`.
- `validar_acceso_tanda` pasa a `util_lote.py`.
- JS compartido `public/js/clasificacion_anexos.js`, cargado con `app_include_js`, que ahora es una lista.
- Bandeja: el lote se generalizó en `ejecutar_lote` y `renderizar_resumen_lote`, con las acciones «Clasificar» y «Aplicar clasificación por defecto» y la columna «Origen de la clasificación».
- Los tres menores de 6.1.
- Pruebas nuevas: `test_clasificacion_lote.py` (5) y `test_clasificacion_lote_integracion.py` (7).

**Verificación del orquestador.**
- Suite completa: 152 OK, 360 OK y 416 con **1 fallo**. `test_kf_m2_unitarias` buscaba en `hooks.py` la línea literal `app_include_js = "…"`, que dejó de existir al pasar a lista. El orquestador corrigió la prueba: ahora lee el valor del hook y comprueba que incluye `mensajes_servidor.js`. Pasa, y falla si se quita ese JS del hook.
- Sin restos de datos. Los 20 `Error Log` del sitio son del 10 de noviembre, anteriores a esta tarea.
- Mutaciones, las tres detectadas:
  - sin el salto de los manuales en «aplicar» (lote y servicio) → falla en unitaria e integración;
  - sin el `rollback` del fallo inesperado → falla en integración;
  - sin la validación previa de la clasificación → error en la unitaria. Lo detecta, pero por un camino indirecto: el lote llega a `validar_acceso_tanda` con el `frappe` real sin sesión. Queda como nota.
- Navegador (empresa ficticia, usuario Accounts Manager, 4 DTE, uno manual):
  - «Aplicar por defecto» sin clasificación en la empresa: los 4 omitidos, cada uno con su motivo;
  - después de poner la clasificación de la empresa desde el cliente: 3 clasificados con origen «Empresa» (1-2-2-2) y el manual omitido;
  - «Clasificar» sobre 2: sin la casilla del proveedor, T filtrado (Costo/Comercio → 4, 5), 2 clasificados «Manual»;
  - la columna de origen se ve en la bandeja;
  - la confirmación de «Aprobar y contabilizar» no cambió;
  - con un rechazo simulado del servidor, el diálogo del formulario sigue abierto;
  - sin errores de JS. Datos borrados.

**Doble revisión.** Sonnet: «aprobado con menores». Gemini: «aprobado». Sin bloqueantes. Menores y notas:
1. `util_lote.validar_acceso_tanda` traduce una variable (`t(mensaje_sin_permiso)`): el extractor de cadenas no la ve. Efecto mínimo, porque el texto fuente ya está en español. La inyección de `modulo_frappe`, `traducir` y `tiene_acceso_fn` está de más.
2. En el JS de la bandeja, las columnas comunes se repiten en los constructores de columnas de aprobación y de clasificación.
3. La rama de `QueryDeadlockError` del lote solo cubre sus propias lecturas: el servicio ya convierte el conflicto en `ValidationError` con el mismo mensaje.
4. Falta una prueba del recálculo con origen «Proveedor». Sigue el mismo camino que «Empresa», que sí está probado.
5. Texto previo de KF-10.3/6.1: la confirmación de «Aprobar y contabilizar» dice «los 1 DTE seleccionados» y repite «clasificados»/«clasificado» (anexos y gasto). Revisar en KF-M3.

Van a KF-M3, junto con los menores de KF-09 a KF-10.3 y de KF-04.4.1 (encargo intermedio antes de KF-04.4.2, decisión del 2026-12-14).

### KF-05-6.1 · Entrega y revisión · 2026-12-14

**Entrega (Gemini, una iteración).** Base `38bdc7c`. Módulo nuevo `kontaflow_sv/clasificacion/` (`reglas.py`, `servicio.py`). Además:
- campos `clasif_*` en el DTE (campos de flujo) y acción «Clasificación» en la bitácora;
- las cuatro columnas en `KontaFlow Proveedor Cuenta`, con `cuenta_gasto` opcional;
- campos `kf_clasif_*` en Company, con su hook `validate`;
- propuesta al ingerir;
- API `clasificar_dte_compra`;
- botón y diálogo «Clasificar» en el formulario;
- bloqueo en `crear_factura_compra`, en `before_submit` y en el lote;
- verificador «DTE sin clasificar para los anexos».

Pruebas nuevas: `test_clasificacion_reglas.py` (20 unitarias) y `test_clasificacion_integracion.py` (19). Se ajustaron las pruebas de factura y de lote con el parámetro nuevo `clasificacion` de `FixturesDePrueba.empresa`.

**Verificación del orquestador.**
- `migrate` OK. `kf.localhost` no tiene DTE: el valor por defecto «Sin clasificar» para los DTE existentes se comprobará al migrar `demo.localhost`.
- Suite completa en verde (152 + 352 + 408) y sin restos.
- Mutaciones:
  - quitar el control de «Sin clasificar» en `before_submit` → falla `test_clasificacion_integracion`;
  - quitar los `clasif_*` de la comprobación de flujo → falla;
  - mezclar columnas en `resolver_clasificacion` → **no la detectaba**: con los datos de la prueba, la mezcla daba una combinación inválida y caía igual a la empresa. El orquestador cambió la fila parcial del proveedor (1-2-·-·) para que la mezcla sea válida, y ahora la detecta.
- Navegador (empresa ficticia, usuario Accounts Manager): indicador «Sin clasificar»; aprobar sin clasificar da el mensaje del encargo; el diálogo filtra T según R (Gasto → 1, 2, 3); con la casilla, la fila del proveedor se crea sin cuenta de gasto; la bitácora registra «Q-R-S-T: 1-2-2-2 (antes: sin clasificar)»; un DTE nuevo del mismo proveedor toma el origen «Proveedor»; el clasificado se aprueba; la lista de comprobación muestra «DTE sin clasificar para los anexos: 1, con aviso». Sin errores de JS. Datos borrados.

**Doble revisión.** Sonnet y Gemini: «aprobado con menores», sin bloqueantes. Menores verificados, para KF-05-6.2:
1. El diálogo «Clasificar» se oculta antes de la llamada: si el servidor rechaza, se pierde lo elegido. Debe ocultarse en el `callback`. El traslado de período tiene el mismo patrón.
2. `test_editar_clasif_directo_sin_bandera_flujo_se_rechaza` solo cambia `clasif_tipo_operacion`: debe recorrer los cinco campos con `subTest`.
3. Falta una prueba del camino `QueryDeadlockError`/`TimestampMismatchError` de `clasificar_dte_compra` (rollback total y mensaje de conflicto).
4. Nota: un cambio posterior de los predeterminados no se propaga a los DTE ya cargados. Es intencional: lo resuelve «Aplicar clasificación por defecto» de KF-05-6.2.

### KF-10.3 · Entrega y revisión · 2026-12-10

**Dictamen: hecha y verificada en dos iteraciones; doble revisión «aprobado con menores» en las dos.**

- **Iteración 1.** Gemini entregó `factura_compra/lote.py`, `util_lote.py` (helpers compartidos con la subida de KF-11), `motivo_no_elegible` y `normalizar_lista_dtes_lote` en `factura_compra/reglas.py`, la API `aprobar_lote_dte_compra`, la acción «Aprobar y contabilizar» en la bandeja y el verificador «DTE aprobados sin contabilizar».
  - El orquestador corrigió las pruebas de integración: `setUp` vacía `frappe.local.message_log`; un rechazo de una prueba anterior hacía fallar otras dos.
  - Suite completa en verde (871 pruebas), sin restos (tampoco facturas, GL, Payment Ledger ni años fiscales).
  - Mutación: sin el `rollback` del fallo en la validación, `test_fallo_en_validacion_…` falla (el DTE queda «Aprobado»).
- **Iteración 2** (menores visibles en la demo): guarda contra doble clic desde la confirmación; «X» oculta durante el lote; resumen en diálogo extra grande con «Motivo» legible; pruebas de usuario sin rol de revisión y de DTE inexistente en la tanda; `commit` en `_borrar_error_log`.
  - Pruebas del lote en verde (unitarias 20, integración 9). Mutación: sin la comprobación de rol, `test_usuario_sin_rol_…` falla.
  - Solo cambiaron el JS de la bandeja y las pruebas; no se repitió la suite completa.
- **Navegador** (empresa ficticia, 6 DTE, ya borrada): doble clic → una confirmación; progreso sin «X»; resumen con 3 contabilizados (dos elegibles y un borrador previo) y 3 omitidos con su motivo (advertencias, «Gastos por clasificar», descuadre de $0.01 con sus cifras); lista refrescada. Con un borrador aprobado, la lista de comprobación del período muestra «DTE aprobados sin contabilizar: 1», en aviso.

**Menores pendientes** (sin riesgo contable):
- Si `new frappe.ui.Dialog` o `dialogo.show()` lanzaran, la guarda `_kf_aprobando_lote` quedaría activa hasta recargar la lista (Sonnet y Gemini, iteración 2).
- Los motivos `MENSAJE_LOTE_*` de las reglas puras no pasan por `_()`; revisar con la traducción es-SV.
- Envoltorios `_limpiar_message_log` repetidos en `ingesta/lote.py` y `factura_compra/lote.py` (se conservan porque las unitarias parchean `frappe` en cada módulo).
- Las unitarias del lote dependen del orden de `frappe.db.get_value.side_effect`; la prueba de excepción inesperada lanza antes de escribir nada.
- Docstring ambiguo en `test_tanda_con_dte_inexistente_…`; el mensaje de `frappe.confirm` no se escapa (solo interpola un número).

### KF-10.2 · Entrega y revisión · 2026-12-10

Factura de compra en borrador y control antes de contabilizar (encargo [`KF-10.2.md`](encargos/KF-10.2.md), iteraciones 1 a 3). Ejecutor: Gemini (`gemini-4-neon-medium`).

**Hecho clave.** ERPNext lleva en silencio a la cuenta de redondeo diferencias de hasta $0.50 en facturas de compra (`get_debit_credit_allowance`). Por eso el control de KontaFlow va en `before_submit`, antes del mayor.

**Doble revisión y verificación** (cada hallazgo comprobado en el código).
- **Iteración 1.**
  - Gemini low: «requiere cambios». Sonnet: «aprobado con menores».
  - Error de premisa del encargo: `no_copy` no impide que una factura enmendada herede `kf_dte_compra`, porque Frappe copia esos campos al enmendar.
  - El control no veía lo que cambia el abono a Proveedores: redondeo, pago en la factura, write-off, retención automática, descuento y anticipos.
  - `on_submit` no revalidaba el DTE después de bloquearlo.
  - Faltaban pruebas.
- **Iteración 2.**
  - Se rechaza toda enmienda de una factura enlazada.
  - Comprobaciones de campos y comprobación general en el GL: el abono a Proveedores y cada papel de impuesto deben coincidir con la partida.
  - Gemini y Sonnet: «aprobado con menores».
  - El orquestador corrigió tres pruebas (enmienda con `docstatus`, dirección del proveedor y permiso). La de permiso no detectaba `ignore_permissions=True`; ahora niega solo `create` y sí lo detecta.
- **Iteración 3.**
  - El mensaje de rechazo pasa a lista HTML escapada y sin duplicados. Antes salía en un solo párrafo y con cuatro problemas para un solo cambio.
  - Gemini: «aprobado». Sonnet: «aprobado con menores».
- **Pruebas.** Unitarias 25, integración 35 y suite completa (152, 324 de integración y 368 unitarias), todo OK y sin restos: facturas, GL, Payment Ledger, documentos eliminados y años fiscales.
- **Mutaciones detectadas.**
  - Sin las comprobaciones de campos, el pago en la factura y el write-off los rechaza el control general del GL.
  - Insertar con `ignore_permissions=True` lo detecta la prueba de permiso.
  - Con el USD y su fracción de 0.01, desmarcar el total redondeado no genera ajuste, así que ese caso solo lo atrapa la comprobación de su campo.
- **Navegador** (`kf.localhost`). Accounts User sobre una empresa ficticia, borrada al terminar:
  - el botón «Crear factura de compra» abre el borrador y el DTE pasa a «Aprobado»;
  - la vista previa del mayor de ERPNext muestra Gasto 100.00 e IVA 13.00 al Debe y Proveedores 113.00 al Haber;
  - al validar, el DTE pasa a «Contabilizado»;
  - un borrador con el IVA alterado en 0.01 se rechaza con la lista de los dos problemas y el DTE sigue «Aprobado»;
  - cancelar la factura y eliminar el borrador devuelven el DTE a «En revisión», con la bitácora completa.

**Pendientes (menores).**
- En ERPNext, Accounts User crea, valida y cancela facturas de compra, pero **no las elimina**; solo Accounts Manager. Va a KF-29.
- `posting_date` editable en el borrador: ahora se rechaza si cae fuera del período del DTE.
- Rechazo del lado seguro si se reclasifica el gasto a la misma cuenta que un impuesto.
- Con un problema de campos, el control del GL se calla hasta corregirlo; la factura no se contabiliza igualmente.
- Pruebas que comprueban un texto corto («Declarado»). La prueba de nota de crédito no detecta comparar en valor absoluto. Ninguna prueba comprueba que `clean_html` conserva la lista.
- Las filas de la factura no llevan `item_code`: la columna «Elemento» sale vacía; el concepto va en el nombre y la descripción.
- Los tres `sincronizar_dte_*` repiten el bloque de bitácora.

### KF-10.1 · Entrega y revisión · 2026-12-10

Vista previa de la partida de compra (encargo [`KF-10.1.md`](encargos/KF-10.1.md), iteraciones 1 y 2). Ejecutor: Gemini (`gemini-4-neon-medium`).

**Doble revisión.**
- Iteración 1. Sonnet: «aprobado con menores». Gemini low: «requiere cambios».
  - Confirmados por el orquestador y corregidos en la iteración 2:
    - `get_party_account` exigía el permiso de lectura de la cuenta CxP; ahora se usa `find_party_account`;
    - las identidades del DTE solo se evaluaban si Debe ≠ Haber, así que un centavo de error en `monto_total_operacion` compensado en `total_pagar` salía «cuadrada»;
    - la identidad del FSE con tributos;
    - la firma de `cuentas`;
    - la prueba de `_tiene_acceso`, que no detectaba su mutación;
    - una nota de crédito con el tributo 20 en la tabla.
- Iteración 2. Gemini low: «aprobado». Sonnet: «aprobado con menores».

**Verificación del orquestador.**
- `migrate` OK. Unitarias de partida 20/20.
- Integración: partida 8/8, bandeja 20, interfaz de la bandeja 2 e ingesta 51.
- Mutación: volver a `get_party_account` la detecta `test_cxp_sin_permiso_de_lectura_sobre_account_obtiene_vista_previa`.
- Suite completa con esquemas: 152, 290 de integración y 343 unitarias, todo OK. Sin restos.
- Navegador (`kf.localhost`). Empresa ficticia sin cuenta de percepción y un Accounts User; todo borrado al terminar. Seis DTE:
  - proveedor con cuenta: «Cuadrada» con su cuenta de gasto;
  - proveedor sin cuenta: «Gastos por clasificar» y el aviso;
  - nota de crédito: invertida (Debe CxP 22.60);
  - nota de débito con FOVIAL: línea «FOVIAL (D1)» al gasto;
  - `total_pagar` incoherente en un centavo: «Descuadrada», con el mensaje de Debe, Haber y diferencia, y el de la identidad del total a pagar;
  - CCF con percepción: «Faltan cuentas» y «Sin cuenta asignada».

**Pendientes (menores).**
- `find_party_account` existe en ERPNext desde el commit `52e304e9e3`. Al fijar la versión de ERPNext del VPS (KF-15), comprobar que la incluye.
- La identidad del FSE no considera `iva_retenido`. El parser no lo emite en el 14, así que el riesgo es solo teórico.
- La prueba de la firma no pasa `cuentas=None` de forma explícita.
- El `patch` global de `frappe.has_permission` en la prueba de la cuenta CxP es frágil si se añaden más lecturas de `Account`.

### KF-09 · Entrega y revisión · 2026-12-10

Proveedor desde el DTE y cuenta de gasto por empresa (encargo [`KF-09.md`](encargos/KF-09.md), iteraciones 1 a 3). Ejecutor: Gemini (`gemini-4-neon-medium`). Publicada en `c4ee068`.

**Doble revisión.**
- Iteraciones 1 y 2. Sonnet: «aprobado con menores». Gemini low: «aprobado», sin hallazgos.
  - Hallazgos de Sonnet confirmados por el orquestador y corregidos en la iteración 3:
    - un Supplier creado a mano no se emparejaba;
    - los duplicados sin depurar de KF-09.1 generaban otro Supplier;
    - el aviso falso de «nombre distinto» con sufijo, recorte o saneamiento;
    - el parche KF-09.2 sin paginar y sin aislar fallos;
    - `has_permission` sin el documento.
  - Descartado: el choque de nombre informado como conflicto concurrente, que es lo que pide el encargo.
  - Las líneas que citó del parche KF-09.2 eran incorrectas, pero el fondo del hallazgo es real.
- Iteración 3. Sonnet y Gemini low: «aprobado con menores», sin bloqueantes.

**Verificación del orquestador.**
- La primera suite completa (iteraciones 1 y 2) dio 2 regresiones:
  - `test_hooks_registra_doctype_js_de_company`: `doctype_js` de Supplier ahora es una lista;
  - `test_seccion_datos_fiscales_contiene_solo_campos_kf_esperados`.
  - Se corrigieron en la iteración 3 (punto 7).
- El orquestador cambió el `insert_after` de `kf_documento_normalizado` a `kf_distrito`. Compartía ancla con `kf_nrc` y Frappe lo dejaba al final de la pestaña.
- `migrate` OK. Unitarias OK.
- Integración:
  - proveedores 16/16, fixtures 9/9, subida 6 e ingesta 51;
  - campos fiscales 9/9 y página de alta 4/4.
- `test_ingesta_concurrente` 7/7 y `test_bandeja_concurrente` 4/4 con `innodb_snapshot_isolation` OFF y ON (restaurado a ON).
- Mutación: buscar por `kf_documento_normalizado` con otro valor. La detectan 5 pruebas, entre ellas `test_segundo_dte_mismo_nit_empareja_sin_crear_otro`.
- Suite completa, con los esquemas de Hacienda: 152, 282 de integración y 323 unitarias, todo OK y sin omitidas.
- Sin restos de empresas, usuarios, Supplier, Address ni DTE. La primera suite (anterior al punto 6) dejó 3 Contact huérfanos `kf.*`, que borró el orquestador. La segunda no dejó ninguno.
- Navegador (`kf.localhost`). Empresa ficticia, un Accounts User y un Accounts Manager; todo borrado al terminar.
  - Al subir un DTE de un proveedor nuevo se crea el Supplier:
    - documento normalizado, NRC, departamento y grupo;
    - Address principal con el complemento.
  - El municipio v3 «14» no valida en CAT-013 y queda vacío; la ciudad cae al departamento.
  - Un segundo DTE del mismo NIT se empareja sin crear otro proveedor y sin advertencias.
  - La bandeja muestra la columna y el filtro «Proveedor». El formulario del DTE muestra el proveedor enlazado.
  - `cuenta_gasto_proveedor` devuelve «por_clasificar» y, tras asignar la cuenta, «proveedor».
  - El selector de cuenta filtra por empresa, Expense, no grupo y habilitada. Una cuenta de grupo se rechaza.
  - **Hallazgo de producto:** Accounts User y Accounts Manager solo **leen** Supplier en ERPNext. Escriben Purchase Manager y Purchase Master Manager. El contador no puede asignar la cuenta de gasto desde el formulario. Se verificó dándole al usuario de prueba el rol Purchase Master Manager. **Decisión de la persona responsable (2026-12-10): se resuelve en KF-29** (roles del despacho); hasta entonces, las cuentas las asignan los roles de Compras.

**Pendientes (menores).**
- Editar un Supplier con duplicado sin depurar queda bloqueado por el mensaje de duplicado, también para deshabilitarlo. **Decisión de la persona responsable (2026-12-10): se deja así**; el contador corrige antes el NIT.
- El mensaje de duplicado no explica cómo depurar.
- Faltan pruebas de editar un Supplier existente que choca y de la exclusión del propio documento.
- Los DTE que quedaron sin proveedor por duplicados sin depurar no se reenlazan solos: solo el parche, en la siguiente migración.
- `cuenta_gasto_proveedor` distingue «no existe» de «sin permiso».
- `_proveedores_sin_normalizar_con_documento` lee todos los pendientes en cada alta.
- El parche KF-09.2 no libera los savepoints de los DTE correctos (los libera el `commit` del lote). Un error 1020 dentro del parche haría fallar el rollback al savepoint con el error 1305.
- La cabecera de la columna del título en la bandeja se corta («bre del prove»).

### KF-08.1b · Entrega y revisión · 2026-12-08

**Ejecutor:** Gemini (`gemini-4-neon-medium`), una iteración. Encargo: [KF-08.1b](encargos/KF-08.1b.md).

**Entrega.**
- El generador lee **CAT-008 Distrito** del libro oficial: 262 distritos (los antiguos municipios) más `00`.
  - El departamento de cada uno se deduce del bloque (el código se reinicia en cada departamento).
  - Valida 14 bloques, códigos consecutivos y las cantidades por departamento (Ahuachapán 12 … La Unión 18).
  - Nombres `CAT-008-<depto>-<código>`.
- `hacienda.json` solo añade 263 registros (2367 líneas, ninguna borrada).
- Sincronización sin código aparte.
- Campo `kf_distrito` en Company, Supplier y Customer, tras `kf_municipio`:
  - filtrado **por departamento** (decisión del 2026-12-08: el catálogo oficial no trae el municipio nuevo de cada distrito);
  - se vacía al cambiar el departamento (también en Supplier y Customer, con `doctype_js`);
  - validación en el servidor, incluido el caso extranjero `00`.
- El diálogo «Nueva empresa» lo recibe por `definicion_campos_fiscales()`. El orquestador añadió el distrito al resumen del paso 1 del alta (menor de Gemini low).

**Doble revisión.** Ambos **aprueban**. Menores:
- lógica de vaciado duplicada entre `company.js` y `campos_fiscales.js`;
- una comprobación de total inalcanzable en el generador;
- el vaciado también salta con `set_value` programático. A tener en cuenta en KF-09 si se rellena el departamento desde JS; en Python no afecta.

**Verificación del orquestador.**
- Unitarias OK. `migrate` OK; 263 registros CAT-008 en el sitio.
- Integración: sincronización 7, campos fiscales 9, alta 4 y página del alta 4, todo OK.
- Mutación: sin la validación distrito-departamento fallan 3 unitarias y 1 de integración.
- Suite completa: 152 (14 omitidas), 262 de integración y 281 unitarias, todo OK. Sin restos.
- Navegador:
  - el diálogo «Nueva empresa» muestra el distrito, filtrado por departamento (San Salvador: 19 distritos, todos del 06), y lo vacía al cambiarlo;
  - en el formulario de proveedor, la búsqueda se lanza con el departamento elegido: «AGUI» encuentra Aguilares y «AHUACH» nada en San Salvador;
  - el distrito se vacía al cambiar el departamento.

### KF-M2 · Entrega y revisión · 2026-12-08

**Ejecutor:** Gemini (`gemini-4-neon-medium`), una iteración. Encargo: [KF-M2](encargos/KF-M2.md).

**Entrega.**
- **La ingesta bloquea el período** (cierra la deuda de KF-25.1 y KF-27.1). `asignar_periodo_para_dte` resuelve el período, lo bloquea con `SELECT … FOR UPDATE` y vuelve a comprobar su estado con ese dato.
  - Si ya no admite DTE, resuelve el siguiente: hasta 12 intentos, con error en «usted» al agotarlos.
  - Se mantiene el orden períodos → DTE.
  - El error 1020 se convierte en «Otro usuario modificó el período o sus DTE… Intente de nuevo.», que la subida por lotes muestra como rechazado.
- Función compartida `kontaflow.mostrar_mensajes_servidor` (`public/js/mensajes_servidor.js`, cargada con `app_include_js`; es el único cambio en `hooks.py`). Decodifica `_server_messages` en «Descargar JSON» y en la exportación del libro.
- Subida web: si un archivo no se puede leer en el navegador, sale rechazado con «No se pudo leer el archivo desde su equipo.» y la tanda sigue.
- El mensaje de conflicto es traducible (`mensaje_conflicto_concurrente()`). Un fallo del `rollback` al savepoint se registra con `log_error`.
- `tipo_dte` pasa a `Select` (03, 05, 06, 14), sin cambiar la firma. Empresa, año y mes del período ya tenían `set_only_once` desde KF-27.2.
- Pruebas de `log_error` renombradas para decir lo que prueban.

**Doble revisión.** Ambos **aprueban** sin bloqueantes. Sonnet comprobó que el `rollback` de la rama OFF dentro del bucle de reintento no vuelve incoherente el resultado: el período devuelto siempre se bloquea y se recomprueba.

**Verificación del orquestador.**
- Unitarias OK. Gemini no había corrido `test_bandeja_reglas`, cuyas 3 pruebas puras de conflicto se rompían sin sitio: ahora el mensaje usa `_()` y se llama a `log_error`. El orquestador las corrigió simulándolos en `setUp`.
- El orquestador añadió una prueba de que la constante de clasificación coincide con el mensaje al usuario (menor de Sonnet).
- `migrate` OK. Integración: ingesta 51, período 16, subida 6 y bandeja 20, todo OK.
- Concurrencia (`test_bandeja_concurrente`, con el caso nuevo de ingesta contra cierre): 4/4 con aislamiento ON y OFF.
- Mutación: sin la recomprobación del estado del período bloqueado, falla en OFF. En ON el 1020 corta antes, que es un desenlace seguro.
- Suite completa: 152 (14 omitidas), 260 de integración y 269 unitarias, todo OK. Sin restos.
- Navegador:
  - el filtro «Tipo de DTE» es una lista con 03, 05, 06 y 14;
  - una descarga denegada muestra «No tiene acceso al DTE indicado.», sin JSON crudo;
  - una subida con un archivo ilegible lo rechaza con su motivo y crea el otro.

**Pendientes (menores).**
- `mostrar_mensajes_servidor` pinta el mensaje como HTML, igual que Frappe. Si se reutiliza con mensajes que incluyan datos del archivo (`DTEInvalido`), conviene escapar.
- Un 1020 en el `insert` del DTE (no en el período) sigue saliendo como «Error inesperado» en el lote. Ya era así.

### KF-27.2 · Entrega y revisión · 2026-12-08

**Ejecutor:** Gemini (`gemini-4-neon-medium`), una iteración. Encargo: sección KF-27.2 de [KF-27](encargos/KF-27.md).

**Entrega.**
- Lista «Bandeja de compras»:
  - indicadores por estado;
  - columnas de proveedor, estado, período (título), tipo, fecha y total;
  - marcas «Con advertencias» y «Fuera de período»;
  - filtros estándar por período, estado y tipo;
  - se conservan «Subir DTE» y el estado vacío de KF-11.
- Formulario con acciones según el rol y el estado:
  - revisión;
  - descartar y restaurar (Accounts Manager), con motivo obligatorio;
  - mover de período, con los destinos de `periodos_destino_dte` y motivo;
  - «Ver original» (JSON escapado en un `<pre>`) y «Descargar JSON».
- Aviso de solo lectura en un período Declarado o Cerrado. Bitácora visible.
- Importes de los ítems en `Currency`, con `precision: 8`: la columna sigue en `decimal(21,8)`.
- Traducciones «DTE de compra» y «Período contable», y `show_title_field_in_link` en el período, así que los enlaces muestran «Marzo 2025».

**Doble revisión.** Sonnet aprueba; Gemini low pide dos menores.
- Que la lista mostraba el nombre técnico del período: **no se reproduce**, el navegador muestra «Marzo 2025».
- Que el aviso de error de «Descargar JSON» pasa `_server_messages` sin decodificar: real. Solo aparece si se deniega la descarga, y el reporte del libro tiene el mismo patrón desde KF-04. Queda como menor.

**Verificación del orquestador.**
- `migrate` OK. Unitarias OK. Integración: interfaz 2/2 y bandeja 20/20.
- El orquestador corrigió la prueba nueva, que esperaba `decimal(21,9)` cuando la precisión 8 da `decimal(21,8)`.
- Suite completa: 152 (14 omitidas), 259 de integración y 257 unitarias, todo OK.
- Sin restos en el sitio.
- Navegador (`kf.localhost`). Empresa ficticia con febrero de 2025 cerrado; un usuario Accounts User y otro Accounts Manager; todo borrado al terminar.
  - Lista con título, estados, «Marzo 2025», «Con advertencias», y el nombre de proveedor con HTML mostrado como texto.
  - Accounts User ve «Pasar a revisión» y «Mover de período», pero no «Descartar».
  - «Ver original» no ejecuta el HTML del DTE.
  - Mover a abril aplica el período, la marca «fuera de período» y la bitácora.
  - Accounts Manager descarta y restaura con motivos. Tras descartar solo queda «Restaurar».
  - El DTE de febrero muestra «El período Febrero 2025 está cerrado: el DTE es de solo lectura.» y solo «Ver original» y «Descargar JSON».
  - La descarga se llama `<codigo>.json`.

**Pendientes (menores).**
- Decodificar `_server_messages` en «Descargar JSON» y en la exportación del libro.
- Los importes de ítems en `Currency` usan la moneda por defecto del sistema al mostrarse.
- El filtro «Tipo de DTE» es texto libre; un Select con 03, 05, 06 y 14 sería más cómodo.
- **Anterior a esta tarea:** Frappe sanea los campos de texto al guardar. Un nombre de proveedor con HTML (`<img … onerror=…>`) se guarda como `<img src="x">`, distinto del JSON original, que sí se conserva intacto. Revisar en KF-09 si el dato fiscal debe guardarse sin sanear (escapándolo siempre al mostrarlo).

### KF-27.1 · Entrega y revisión · 2026-12-08

**Ejecutor:** Gemini (`gemini-4-neon-medium`), tres iteraciones. La primera ejecución se cortó porque Gemini pidió un subagente que `agy -p` deniega; se relanzó prohibiéndolo. Encargo: sección KF-27.1 de [KF-27](encargos/KF-27.md).

**Entrega.**
- **Estados del DTE de compra:** Recibido · En revisión · Aprobado · Contabilizado · Descartado. Un parche pasa `Borrador` a `Recibido`. Aprobado y Contabilizado quedan sin transición, reservados para KF-10.2.
- **Transiciones solo por servicio**, con bitácora (tabla `KontaFlow DTE Compra Bitacora`):
  - Recibido ↔ En revisión: Accounts User y Accounts Manager;
  - descartar y restaurar: solo Accounts Manager, con motivo.
- **Traslado de período:** entre el mes de emisión y tres meses después (`PLAZO_MESES_TRASLADO`, pendiente del auditor), a un período Abierto o En revisión de la misma empresa, con motivo, recalculando «fuera de período».
- Un período Declarado o Cerrado no admite transiciones ni traslados.
- `_firma` deja fuera los campos de flujo; esos campos y la bitácora solo cambian con la marca del servicio.
- El libro y los totales congelados excluyen los descartados. El checklist añade «DTE por revisar» y «DTE descartados».
- API: `cambiar_estado_dte`, `mover_dte_de_periodo`, `periodos_destino_dte` y `descargar_dte_original` (bytes exactos, sin adjunto).
- **Concurrencia:**
  - orden de bloqueo único: períodos (por nombre) y después el DTE;
  - lectura bloqueante de los DTE al congelar los totales del cierre;
  - el error 1020/1213 se convierte en «Otro usuario modificó el período o sus DTE mientras se procesaba. Intente de nuevo.»

**Doble revisión.**
- Iteración 1: los dos piden cambios por la concurrencia con el cierre (Gemini low lo marca como bloqueante; el orquestador ya lo sospechaba). El cierre podía congelar totales sin un descarte o traslado simultáneo.
- Iteración 2: bloqueos y pruebas con procesos reales. Con `innodb_snapshot_isolation` ON, una prueba reveló que el error 1020 del cierre quedaba tapado por un `OperationalError 1305` (savepoint inexistente). Iteración 3: corregido.
- Duda del orquestador descartada: si la bitácora del DTE se leía de la instantánea antigua y se perdían filas al guardar. Frappe carga las filas hijas con `for_update` cuando `get_doc` lo usa.
- Ronda final: **ambos aprueban**.

**Verificación del orquestador.**
- `migrate` OK.
- Integración: bandeja 20/20 y período 16/16.
- Concurrencia: `test_bandeja_concurrente` 3/3 con aislamiento ON y OFF.
- Mutaciones:
  - sin la protección de los campos de flujo, falla la integración;
  - sin `FOR UPDATE` al bloquear los períodos, 2 fallos en ON y 2 en OFF.
- Suite completa: 152 (14 omitidas), 257 de integración y 251 unitarias, todo OK.
- Sin restos en `kf.localhost`.
- HTTP con `bench serve`: `descargar_dte_original` devuelve los bytes idénticos al original (BOM incluido), `application/json`, adjunto `<codigo>.json`.

**Pendientes (menores).**
- **Deuda:** la ingesta (`asignar_periodo_para_dte`) no bloquea el período; puede asignar un DTE a un período que se cierra a la vez. Existe desde KF-25.1.
- `periodo/servicio.py`: un fallo del `rollback` al savepoint se ignora sin registrarlo (se relanza la excepción original).
- `MENSAJE_CONFLICTO_CONCURRENTE` se traduce desde una variable y no se extrae para traducción.
- Sin prueba de dos traslados cruzados ni de restaurar contra cierre (el orden único los cubre en teoría).
- Con miles de DTE en un período, el cierre bloquea todas sus filas: contención aceptada.
- KF-27.2 (interfaz de la bandeja) pendiente.

### KF-11 · Entrega y revisión · 2026-12-08

**Ejecutor:** Gemini (`gemini-4-neon-medium`), dos iteraciones. Encargo: [KF-11](encargos/KF-11.md).

**Entrega.**
- Página «Subir DTE de compra» (`subir-dte-compra`):
  - selector de empresa y zona para arrastrar varios `.json` (hasta 500, de 2 MB cada uno);
  - envío en tandas de 10 archivos o 5 MB, leídas y codificadas en base64 tanda a tanda, con barra de progreso;
  - resumen con contadores y una tabla por archivo: resultado, DTE, período, fuera de período, y motivo o advertencias;
  - se cancela al salir de la página.
- API `ingestar_lote_dte_compra`: hasta 10 archivos por petición, una transacción por archivo, el registro de mensajes limpio, y los errores inesperados registrados sin cortar el lote.
- La ingesta rechaza los DTE emitidos por la propia empresa con «… es una venta. La carga de ventas aún no está disponible.», sin tocar el FSE.
- Enlace en Compras y botón primario «Subir DTE» en la lista de DTE, con su estado vacío actualizado.

**Doble revisión.**
- Iteración 1: Gemini low aprueba; Sonnet pide cambios.
  - La página leía y codificaba todos los archivos antes de la primera tanda, lo que con 500 archivos sería más de 1 GB en el navegador. Corregido.
  - El aviso de cancelación se arrastraba a resúmenes posteriores.
  - Faltaban una prueba del permiso de creación y la separación de otra prueba.
- Un hallazgo de Sonnet («el `Error Log` se pierde con el `rollback`») resultó **falso** en esta versión de Frappe. El `Error Log` es virtual y se guarda en SQLite, que confirma al momento. El orquestador lo había aceptado sin leer `log_error` entero. El `commit` añadido es inofensivo. La prueba nueva consultaba `tabError Log`, que no existe; el orquestador la corrigió para usar la API de documentos.
- Iteración 2: **ambos aprueban**.

**Verificación del orquestador.**
- Unitarias OK. `test_subida_dte_integracion`: 6/6 OK.
- Mutación: sin el `commit` por archivo, 2 pruebas fallan.
- Suite completa: 152 (14 omitidas), 234 de integración y 238 unitarias, todo OK.
- Sin restos en `kf.localhost`: empresas, usuarios, DTE, períodos ni `Error Log`.
- Una primera suite falló en `test_ingesta_concurrente` (error 1020 en `tabCompany`). La causa fue que el orquestador creó la empresa del recorrido mientras corría la suite; el módulo, repetido solo, pasa 5/5.
- Navegador (`kf.localhost`). Empresa ficticia con febrero de 2025 cerrado; se subieron 17 archivos: 12 CCF, una copia, un JSON roto, una venta propia, un CCF de febrero y un `.txt`.
  - Salieron 2 peticiones (10 + 6) y el `.txt` se rechazó en el navegador.
  - Resultado: 13 creados, 1 ya existía y 3 rechazados con su motivo.
  - El CCF de febrero entró en «Marzo 2025» marcado «fuera de período».
  - 14 enlaces a DTE; ninguna ventana emergente.
  - El doble clic no duplicó el envío.
  - El botón «Subir DTE» de la lista abre la página.
  - Datos borrados al terminar.

**Pendientes (menores).**
- Un fallo al leer un archivo local (por ejemplo, borrado tras elegirlo) se informa como «error del servidor».
- La prueba del `commit` tras `log_error` no detecta que se quite, porque el registro persiste igual.
- El selector de empresa de la página muestra el aviso de Frappe en «tú» («Empieza a escribir…»): pendiente de KF-21.3.
- Los motivos del parser son técnicos («JSON inválido: Expecting property name…»); traducirlos queda para después.

### KF-25.2 · Entrega y revisión · 2026-12-08

**Ejecutor:** Gemini (`gemini-4-neon-medium`), una iteración. Encargo: sección KF-25.2 de [KF-25](encargos/KF-25.md).

**Entrega.**
- `consultar_borradores`, `vista_previa`, el reporte y `generar_libro_compras` reciben el período (nombre de `KontaFlow Periodo`) y filtran por el campo `periodo` del DTE. `periodo_del_mes` se borró.
- Un período inexistente o de otra empresa da el mismo error. Se comprueba después del acceso a la empresa, así que no revela qué períodos existen.
- Columna «Fuera de período» y aviso «N DTE fuera de período» en el reporte.
- Filtro «Período» (Link) filtrado por empresa, que se vacía al cambiar de empresa.
- Excel con cabecera y nombre de archivo tomados del período, sin cambiar sus columnas.

**Doble revisión.** Sonnet y Gemini low **aprueban** sin bloqueantes.
- Sonnet temía que, al abrir el reporte con los filtros en la URL, el cambio de empresa vaciara el período. El navegador mostró que no pasa.
- Menores de pruebas aceptados: una prueba del reporte comprueba varias reglas y la del JS es estructural.

**Verificación del orquestador.**
- Integración del libro, todo OK:
  - consulta 15;
  - vista previa 17;
  - reporte 15;
  - exportación 10 + 12;
  - descuentos 9 + 2;
  - `test_libro_compras_periodo` 7.
- Mutación: sin el filtro por período fallan consulta (5), vista previa (3) y exportación (3).
- Suite completa: 152 (14 omitidas), 228 de integración y 222 unitarias, todo OK.
- Sin restos de prueba en `kf.localhost`.
- Navegador (`kf.localhost`, datos ficticios creados y borrados). Febrero de 2025 quedó cerrado y un DTE del 25-02 entró a marzo marcado.
  - El reporte abierto con empresa y período en la URL conserva ambos filtros.
  - Marzo muestra el DTE atrasado (fecha 25-02-2025, marcado) y el de marzo, con el aviso «1 DTE fuera de período».
  - El selector solo ofrece los períodos de la empresa.
  - El Excel descargado se llama `…_Libro de compras_2025-03_borradores.xlsx`, lleva «MARZO 2025» en la cabecera e incluye las dos filas.
  - Al cambiar de empresa se vacía el período.

**Pendientes (menores).**
- El filtro y el enlace muestran el nombre técnico del período (`ABBR-2025-03`) y no «Marzo 2025»: activar el título en los enlaces (`show_title_field_in_link`) junto con los menores de KF-25.1.
- Con un filtro obligatorio vacío, Frappe lanza «Filter missing» en la consola. Es su comportamiento normal y no afecta al usuario.

### KF-25.1 · Entrega y revisión · 2026-12-08

**Ejecutor:** Gemini (`gemini-4-neon-medium`), dos iteraciones. Encargo: [KF-25](encargos/KF-25.md).

**Entrega.**
- DocType `KontaFlow Periodo` («Período contable», nombre `<abreviatura>-AAAA-MM`) con su tabla de bitácora.
- Estados Abierto → En revisión → Declarado → Cerrado, y «Reabrir» con motivo. Las transiciones van solo por `cambiar_estado_periodo`, con bloqueo de fila.
- Regla de asignación en la ingesta: un DTE de un mes declarado o cerrado entra al primer período posterior abierto, marcado `fuera_de_periodo`. El período se crea solo.
- El cierre congela los totales (con los signos del libro) y crea o reactiva el `Accounting Period` de ERPNext en el mismo savepoint. Reabrir lo desactiva.
- Checklist calculado con registro extensible.
- API: `cambiar_estado_periodo`, `checklist_periodo` y `periodo_de`.
- Formulario con botones por rol, diálogo de reapertura e indicador de color (Declarado en `cyan`: Frappe no tiene «verde claro»), y lista con el mismo indicador.
- Enlace «Períodos contables» en Contabilidad.
- Parche que asigna período a los DTE existentes.
- Rodeo de un fallo de ERPNext: `bootstrap_doctypes_for_closing` trata como atributos los `dict` que devuelve `get_doctypes_for_closing`, así que los documentos cerrados se rellenan antes del `insert`.

**Doble revisión.**
- Ronda 1: los dos piden cambios.
  - Lo congelado (totales, `congelado_en` y bitácora) se podía editar a mano con System Manager. Gemini lo marca como bloqueante.
  - El `rollback` de la rama OFF podía tirar escrituras previas, el parche incluido.
  - Faltaba una prueba real de la atomicidad del cierre.
  - Faltaba el bloqueo de fila.
  - Una prueba mezclaba dos reglas.
- Descartados tras verificar:
  - el `Accounting Period` ajeno deshabilitado bloquea a propósito: ERPNext tampoco lo excluye al validar superposiciones;
  - `periodo_de` crea períodos para Accounts User, como dice la decisión 8.
- Ronda 2: **ambos aprueban**, sin bloqueantes.

**Verificación del orquestador.**
- `bench migrate` OK. Unitarias: 37 OK. `test_periodo_integracion`: 16/16 OK.
- Concurrencia: 5/5 OK con `innodb_snapshot_isolation` ON y OFF.
- Mutaciones detectadas:
  - quitar el manejo del choque al crear el período: falla en ON y en OFF;
  - quitar el `rollback` al savepoint;
  - quitar la protección de lo congelado.
- Suite completa: 152 (14 omitidas), 225 de integración y 215 unitarias, todo OK.
- **Fuga de datos de prueba hallada y corregida por el orquestador.** Dos pruebas confirmaban la transacción: un `commit` explícito y el del parche. Cada ejecución dejaba en `kf.localhost` dos empresas, cuatro usuarios, un DTE ficticio y un período. Se quitaron los `commit` de las pruebas (con el parche, `commit` simulado) y se borraron los restos de las tres ejecuciones. Al repetir: 16/16 y ningún resto.
- Navegador (`kf.localhost`, empresa ficticia creada y luego borrada):
  - recorrido completo Abierto → En revisión → Abierto → En revisión → Declarado → Cerrado con los botones de cada estado y la bitácora creciendo;
  - indicador verde «Cerrado»; checklist y totales congelados visibles;
  - «Reabrir» sin motivo no avanza («Motivo de la reapertura» obligatorio); con motivo pasa a En revisión y lo anota;
  - el `Accounting Period` «KontaFlow 2025-01» quedó desactivado tras reabrir.

**Pendientes (menores).**
- **Restricción para KF-11:** `obtener_o_crear_periodo` debe llamarse antes de cualquier escritura de la transacción. Con aislamiento ON, un choque revierte toda la transacción, incluidas escrituras previas, sin aviso. La subida por lotes debe confirmar después de cada DTE.
- La cabecera del formulario y de la lista dice «KontaFlow Periodo» (nombre técnico): traducir el nombre del DocType (KF-21.3 o KF-27).
- Empresa, Año y Mes parecen editables en un período existente para System Manager, aunque el servidor lo impide: marcarlos `set_only_once`. El botón «Guardar» sigue visible.
- KF-25.2 (libro por período) pendiente: mientras tanto, un DTE fuera de período aparece en el libro de su mes de emisión.

### KF-M1 · Entrega y revisión · 2026-12-08

**Ejecutor:** Gemini (`gemini-4-neon-medium`), dos iteraciones. Encargo: [KF-M1](encargos/KF-M1.md).

**Iteración 1 (2026-12-07).** Cierra los menores de KF-08 que no dependen del auditor:
- catálogos de Hacienda: pruebas de `departamento`, `seccion` y `notas`, de hooks registrados y de permisos de escritura y borrado por rol; docstring de la reactivación; fuera la aserción redundante;
- campos fiscales: la sección «Datos fiscales SV» contiene solo los `kf_` esperados;
- importador: mensaje en «usted» para archivos ilegibles con el detalle en `frappe.log_error`; pruebas de fallo a mitad de `create_charts` y de JSON inválido;
- IVA crédito: prueba del aviso de grupo existente;
- diálogo «Nueva empresa»: deja de repetir catálogos en el JS; los toma de `api.definicion_campos_fiscales()`.

Los dos revisores la aprobaron con menores. Una prueba de integración fallaba.

**Iteración 2 (2026-12-08).**
- La prueba de fallo a mitad de `create_charts` compara las banderas contra su valor previo. El `side_effect` las pone a un centinela antes de lanzar el error.
- «Nueva empresa»: guarda de reentrada, promesa compartida de la definición (sin cachear el fallo) y aviso «No se pudo cargar el formulario de la empresa. Intente de nuevo.».
- Permisos por rol: además, `has_permission(write/delete, doc=doc)` en falso.

**Doble revisión de la iteración 2.** Ambos aprueban sin bloqueantes.
- Sonnet, menores: la prueba no verifica `auto_commit_on_many_writes` (opcional); la guarda se libera al mostrar el diálogo y no al cerrarlo, que es aceptable.
- Gemini low, menor: «`.get()` frente a `getattr(..., False)`». **Descartado:** en `frappe._dict`, `getattr` devuelve `None` igual que `.get()`.

**Verificación del orquestador.**
- Unitarias de los cuatro módulos puros: 79 OK.
- Integración de `test_catalogos_sincronizacion` (6), `test_campos_fiscales_integracion` (8), `test_pagina_alta_empresa_integracion` (4) y `test_catalogo_cuentas_integracion` (9): 27/27 OK.
- Mutación: sin la restauración de `ignore_root_company_validation` en `servicio.py`, la prueba falla (`'activada-por-create_charts' != True`). El archivo se restauró.
- Suite completa en `kf.localhost`: 152 (14 omitidas), 208 de integración y 194 unitarias, todo OK.
- Navegador (`kf.localhost`, `bench serve`):
  - un doble clic sobre «Nueva empresa» hace una sola petición y abre un solo diálogo;
  - los campos y filtros son los de antes (CAT-022, CAT-019, CAT-012, y CAT-013 con departamento);
  - el fallo simulado de la carga muestra el aviso;
  - se creó una empresa ficticia desde el diálogo y luego se borró: 0 empresas y 0 cuentas restantes.

**Pendientes, fuera de KF-M1:**
- opciones de «Tipo de contribuyente» y glosario: con el auditor;
- concurrencia de KF-08.7;
- crear otras cuentas faltantes;
- herencia del marcador de KF-08.6.

### KF-23 y KF-21.2 · Entrega y revisión · 2026-12-07

**Ejecutor:** Gemini (`gemini-4-neon-medium`), dos iteraciones cada una, en paralelo y con archivos separados.

**KF-23 (navegación).**
- Workspace «KontaFlow SV» con el bloque «Inicio del despacho», barra lateral (Inicio, Compras, Ventas, Impuestos, Contabilidad, Configuración SV), riel de cuatro iconos y logo; un solo «Libro de compras», en Compras; fechas `modified` reales.
- `System Settings.default_app = kontaflow_sv` pasa a `configurar_sitio_sv`, con vista previa, idempotencia y restauración en la integración.
- `add_to_apps_screen` con `has_permission` → `kontaflow_sv.api.tiene_acceso_app()` (System Manager, Accounts Manager, Accounts User; Administrator siempre).
- Lista de DTE de compra sin «Agregar» ni `ctrl+b` (Frappe pinta el botón antes de `onload`: se limpia con `clear_primary_action`) y con un estado vacío en «usted» que lleva al alta en la misma pestaña.
- Pruebas: `test_navegacion.py` (JSON, «Mi mes», enlaces repetidos, fechas, hooks, iconos que existen en los SVG de Frappe y ERPNext) y `test_navegacion_integracion.py`.

**KF-21.2 (tono y microtexto).**
- Unos 20 mensajes en «usted» (alta, reporte del libro, importador del catálogo, Excel del libro: «revise los totales»).
- Mensajes sin nombres técnicos: etiqueta del papel en lugar de `clave (Company.campo)`; sin `mapa_clases`, `excluir_clases` ni `configurar_sitio_sv`. Las respuestas de la API conservan `papel` y `campo`.
- Tipos raíz en español en el alta (el valor enviado sigue en inglés). «Capital» pasa a «Patrimonio» en el mapa de clases.
- Sección «Microtexto de interfaz» del glosario: `Expense`, «A legal entity with its own books…», `No {0} created`, `No {0} found`, `List View`; el CSV es «Términos cubiertos» + «Microtexto de interfaz».
- Selector de empresa del alta de 440 px.
- `test_tono_y_mensajes.py`: formas en «tú» en los JS y en los mensajes visibles de Python (con `ast`: `throw`, `msgprint`, `errores.append`, `motivo`, `detalle`, `MENSAJE_*`), y nombres técnicos en los textos de `__()` y en esos mensajes. Sin excepciones.

**Doble revisión.** Iteración 1: Sonnet aprobó las dos con menores; Gemini low pidió cambios (bloqueante: «Agregar» seguía visible) y señaló los nombres técnicos que quedaban. Hallazgos verificados en el código de Frappe: también dos iconos inexistentes (`storefront`, `book-open-duotone`) y el enlace del estado vacío que abría otra pestaña. Iteración 2: **ambos aprueban**, sin bloqueantes. El orquestador corrigió a mano el último texto con `configurar_sitio_sv` (la iteración lo había dejado como excepción de la prueba) y añadió la prueba de nombres técnicos en los textos de `__()`.

**Verificación del orquestador.**
- Unitarias de las dos tareas: 136 OK. Suite completa en `kf.localhost`: 152 (14 omitidas), 201 de integración y 187 unitarias, todo OK.
- `kf.localhost`: `bench migrate` no reimportó la navegación porque la instalación de la auditoría tenía fechas adelantadas; se reimportó una vez con `import_file_by_path(..., force=True)`.
- Navegador (`kf.localhost`): el login devuelve `/desk/kontaflow-sv`; sin «Mi mes» ni iconos sin símbolo; la lista de DTE sin botón primario y `ctrl+b` sin efecto; «Vista de lista»; `get_apps` incluye KontaFlow para un usuario Accounts User y no para uno sin rol contable (usuarios temporales, borrados).
- `demo.localhost`: copia de seguridad (`20261207_173346`), `migrate` y `configurar_sitio_sv(confirmar=1)` (solo cambió `default_app`). Alta de «Distribuidora Ensayo, S.A. de C.V.» con el nombre completo, advertencias con etiquetas y tipos raíz en español.

**Pendientes (menores).**
- El rol no impide que `default_app` lleve a un usuario sin rol contable al inicio de KontaFlow (comportamiento de Frappe): va a **KF-29**.
- La traducción `es` de Frappe y ERPNext tutea («Empieza a escribir para ver resultados.» en los campos de enlace): **KF-21.3**.
- El título de la lista sigue siendo «KontaFlow DTE Compra»: lo resuelve la bandeja de **KF-27**.
- `test_tono_y_mensajes` usa una lista cerrada de formas en «tú» y no recorre otras claves de diccionario (`mensaje`, `titulo`).

### KF-08.5c · Entrega y revisión · 2026-12-07

**Entrega (Gemini, dos iteraciones).**
- Página de Desk `alta-empresa-sv` («Alta de empresa SV», roles `System Manager` y `Accounts Manager`): `.json`, `.js` y `.css` en `kontaflow_sv/kontaflow_sv/page/alta_empresa_sv/`.
- Aviso en el formulario de la empresa: `public/js/company.js`, registrado como `doctype_js` en `hooks.py`.
- Dos ayudas en Python para no duplicar datos en el JS, con sus pruebas:
  - `resumen.clases_encontradas` en el importador (`nucleo.py`);
  - `papeles_cuentas_enlace()` en `api.py`.
- Integración nueva: `test_pagina_alta_empresa_integracion.py` (3 pruebas).

**Doble revisión.** Sonnet low y Gemini low: **APROBADA**, sin bloqueantes. Contrato JS ↔ API comprobado campo por campo; todo HTML insertado va escapado. Menores corregidos en la iteración 2:
1. Los nombres de empresa y de cuenta llegaban sin escapar a `frappe.confirm`, `show_alert` y `msgprint`, que interpretan HTML (Gemini low).
2. «Sin elegir» en las clases 1 a 5 no tenía efecto, porque el servidor aplica el tipo por defecto. Ahora solo se ofrece en las clases sin mapa (Sonnet).
3. El aviso del formulario no se limpiaba al completar el alta (Sonnet).

**Deuda anotada (Sonnet, menor):** el diálogo «Nueva empresa» repite en el JS los catálogos de los campos fiscales (`CAT-022`, `CAT-019`, `CAT-012`, `CAT-013` y los tipos de contribuyente) de `campos_fiscales.py`. Si cambian en Python, hay que cambiarlos también ahí.

**Verificación del orquestador.**
- `bench migrate`: la página queda instalada. Integración nueva 3 de 3.
- Recorrido en Chromium con `playwright-core` sobre `kf.localhost`, con datos ficticios y repetido tras la iteración 2:
  - el `System Manager` crea la empresa desde el diálogo, con vista previa y confirmación;
  - sube un Excel ficticio con una clase 6 sin tipo, la asigna a Capital e importa;
  - aplica la propuesta de cuentas de enlace, crea la cuenta de IVA crédito como mayor 1106, aplica las cuentas operativas (redondeo en «Gastos por clasificar») e instala los impuestos, con 7 plantillas y 4 omitidas por papeles opcionales;
  - llega a **«Avance: 7 de 7 · Alta completa»**.
- Aviso del formulario:
  - en una empresa a medias muestra «Alta SV: 2 de 7 pasos · Continuar», y el enlace abre la página con la empresa elegida;
  - desaparece con el alta completa.
- Usuario solo `Accounts Manager`:
  - no ve «Nueva empresa» y sí ve el avance y el aviso;
  - `crear_empresa_sv` le responde 403.
- Sin errores de JS propios; solo los de `socket.io`, que `bench serve` no levanta.
- Al terminar se borraron las empresas, el archivo, las categorías y el usuario temporal. `ruff` y `node --check` limpios.

### KF-08.5b · Entrega y revisión · 2026-12-07

**Entrega (Gemini, una iteración).**
- Nuevos: `configuracion/alta_empresa.py`, `tests/test_alta_empresa.py` y `tests/test_alta_empresa_integracion.py` (4 pruebas).
- `api.py`: `crear_empresa_sv` (POST, `System Manager`), `estado_alta_empresa` (GET) y `aplicar_cuentas_operativas` (POST, `Accounts Manager`).
- `catalogo_cuentas/servicio.py`: el importador fija la marca `kf_catalogo_importado_en` dentro de su savepoint.
- Marca registrada en `registro_campos.py` e instalada en `hooks.py`.

**Desviación aceptada:** `cuentas_enlace.py` permite que los papeles «Redondeo» y «Gastos por clasificar» compartan cuenta, necesario para la decisión del redondeo. La comparación es por igualdad exacta de conjuntos: tres papeles en una cuenta, o «Redondeo» con otro papel, se siguen rechazando.

**Lo que deja ERPNext** (`unset_existing_data`): conserva `round_off_cost_center` («Main») y borra las filas de los modos de pago de la empresa.

**Doble revisión.** Sonnet low y Gemini low: **APROBADA**, sin bloqueantes. Menores y notas:
1. Faltaba una prueba negativa del cambio de `cuentas_enlace.py`. La añadió el orquestador: dos casos que una mutación («Redondeo» con cualquier papel) hace fallar; archivo restaurado con hash idéntico.
2. Las empresas importadas antes de KF-08.5b no tienen la marca, por ejemplo la de `demo.localhost`. Queda documentado en la guía.
3. La limpieza de filas colgantes abarca todos los modos de pago de la empresa. Queda documentado.
4. `test_catalogo_fallido_no_fija_marca` falla en la validación del Excel, no a mitad del reemplazo. La marca está dentro del savepoint, así que se deja como nota.

**Verificación del orquestador.**
- Correcciones antes de la integración:
  - una aserción esperaba `["POST"]` donde Frappe guarda `("POST",)`;
  - se restauró la línea final de `hooks.py`, que el ejecutor había borrado.
- `bench migrate` aplicado.
- Integración 4 de 4: recorrido completo empresa → catálogo → cuentas de enlace → cuentas operativas → impuestos → `completa = True`, y factura de compra de 100,00 guardada en borrador con total 113,00, sin el error de la cuenta de redondeo.
- Suite completa: **152 unitarias, 194 de integración y 164 sin categoría en verde**. Sin restos en el sitio. `ruff` limpio.

### KF-08.5a · Entrega y revisión · 2026-12-07

**Entrega (Gemini).** Archivos: `configuracion/sitio_sv.py` (tabla única de ajustes, plan puro, aplicación en savepoint), `api.py` (`configurar_sitio_sv`, POST, solo `System Manager`), `tests/test_sitio_sv.py` (21 unitarias) y `tests/test_sitio_sv_integracion.py` (5).

**Iteraciones.**
- **2:** la limpieza de las pruebas guardaba System Settings con `save()`, y un sitio sin asistente tiene `language` y `time_zone` vacíos (obligatorios). Ahora restaura campo a campo, junto con los defaults y `frappe.local.lang`. El código usa `es` si no existe `es-SV` y el idioma está vacío.
- **3:** el usuario Administrator conservaba `Asia/Kolkata` y en pantalla mandaba sobre la zona del sitio. Ahora los usuarios con zona vacía o de instalación pasan a `America/El_Salvador`.
- **4:** cambios pedidos por la revisión:
  - el rollback ahora limpia la caché y restaura el idioma;
  - tras `install_fixtures` se verifica que existan los datos base, porque `make_records` de Frappe se traga los errores; si faltan, se revierte todo y el asistente no se marca;
  - un idioma imposible de fijar bloquea antes de escribir;
  - las pruebas comparan el estado completo e incluyen un caso de fallo temprano.

**Doble revisión de la iteración 3.** Sonnet low y Gemini low: **APROBADA**, solo menores, atendidos en la iteración 4. Sin commits implícitos en el camino de escritura (comprobado en ERPNext y Frappe por ambos).

**Verificación del orquestador.**
- **Sitio nuevo desechable** (`kf-alta.localhost`, con `erpnext` y `kontaflow_sv`):
  - la vista previa lista los 10 ajustes, los datos base, las listas de precios, los modos de pago, los años 2025 y 2026, y el asistente;
  - la aplicación deja todo como se esperaba;
  - la segunda ejecución da «sin cambios»;
  - Desk responde 200 con `setup_complete: true`, `lang: es-SV` y la zona `America/El_Salvador` en el sistema y en el usuario;
  - el sitio se borró al terminar.
- **`kf.localhost`:** se respaldó, se aplicó la configuración y la suite completa quedó **en verde** con el sitio configurado (152 unitarias, 189 de integración y 142 sin categoría con la iteración 3). Suite final con la iteración 4: **152 unitarias, 190 de integración y 146 sin categoría en verde**; `ruff` limpio. La integración del módulo da 5 de 5 sin dejar restos.
- **Mutación propia:** quitar `clear_cache()` del rollback. La integración no la detecta, porque su snapshot lee la base de datos. La detectan 2 unitarias. Archivo restaurado con hash idéntico.
- **Mutaciones del ejecutor:** las tres pedidas (a, b, c), detectadas y con hashes idénticos.

**Notas.** Los datos base quedan con nombres en inglés (`N_` en `install_fixtures`). `kf.localhost` ya no redirige al asistente: los recorridos en Desk no necesitan cambiar `is_setup_complete`.

### KF-08.4 · Entrega y revisión · 2026-12-07

- **Iteración 2:** Gemini low APROBADA; Sonnet CAMBIOS REQUERIDOS por la idempotencia basada solo en el nombre (una plantilla ajena con el mismo nombre se habría sobrescrito).
- **Iteración 3 (Gemini, 2026-12-04):** marca oculta `kf_plantilla_kontaflow` (Custom Field en las tres plantillas, instalado en `after_install` y `after_migrate` y registrado en `registro_campos.py`); las plantillas sin marca o deshabilitadas se omiten con motivo; la vista previa (`confirmar=0`) lista crear, actualizar (con diferencias), sin cambios y omitidas; `confirmar=1` aplica dentro de un savepoint. Fila que resta en venta: `On Net Total` con `rate = -1` en la cuenta del papel `iva_retenido`.
- **Doble revisión (2026-12-07):** Sonnet low APROBADA; Gemini low APROBADA. Notas: (1) si el campo de la marca no estuviera instalado, la lectura daría un error SQL; descartado porque los hooks lo instalan siempre; (2) una plantilla propia deshabilitada nunca se reactiva (comportamiento buscado, documentarlo en KF-08.5); (3) docstring de `registro_campos.py` sin mencionar KF-08.4, corregido por el orquestador.
- **Verificación del orquestador:** suite completa en `kf.localhost` con `KF_ESQUEMA_CCF_V3` y `KF_ESQUEMAS_ZIP`: 152 unitarias, 185 de integración y 125 unitarias puras, todas OK (668 s). `ruff check` y `ruff format --check` limpios en los archivos tocados. Tras la suite no quedan empresas de prueba, plantillas marcadas ni `Tax Category`. Sin NIT ni códigos reales en el diff.

### KF-08.6 · Entrega y revisión · 2026-12-04

**Entrega (Gemini, dos iteraciones).** Archivos: `configuracion/cuentas_enlace.py` (tabla única de papeles, validación pura, propuesta, instalación de campos, API), `configuracion/registro_campos.py` (registro único de campos `kf_` vigentes; la limpieza de KF-08.2 lo usa, lo que cierra su menor 1), `campos_fiscales.py`, `api.py` (`proponer_cuentas_enlace`, `aplicar_cuentas_enlace`), `hooks.py` (solo las líneas necesarias: instalación en `after_install`/`after_migrate`, `validate` en lista y un `on_update` que asigna el `account_type` que falte) y dos archivos de pruebas.

**Desviación aceptada:** la sección «Cuentas SV (KontaFlow)» se inserta tras `default_finance_book`, no tras `default_discount_account`: en `company.json` la sección «Default Accounts» sigue con `payment_terms`, `cost_center` y `default_finance_book`, y el encargo los habría metido en la sección nueva. Comprobado por el orquestador.

**Doble revisión de la iteración 1.** Sonnet y Gemini low: **aprobada**, solo menores. Verificados y corregidos en la iteración 2:
1. La validación del `validate` revisaba todos los papeles en cada guardado; ahora solo los nuevos o cambiados (como `is_value_new_or_changed` de ERPNext), para no bloquear empresas con datos previos. La API sigue validando todo lo que recibe.
2. Se rechazan las cuentas deshabilitadas.
3. El `on_update` solo asigna `account_type` a cuentas de la misma empresa y de detalle, y ya no usa `ignore_permissions`.
4. La propuesta del IVA débito excluye cuentas de retención y percepción («RETENCIÓN DE IVA POR PAGAR» casaba con «IVA POR PAGAR»).
5. Pruebas nuevas: texto del error en los rechazos, conflicto de `account_type` sin cambios, `cuentas` como JSON en texto y guardado a mano de la empresa con un campo `kf_`.
Mutaciones (a) a (e) detectadas; hashes idénticos tras restaurar.

**Verificación del orquestador.** `bench migrate` aplicado en `kf.localhost`. 8 pruebas de integración del módulo y 20 unitarias en verde. Suite completa: **152 unitarias (14 omitidas), 158 de integración y 73 sin categoría en verde**. `ruff check` limpio.

**Propuesta con el catálogo real** (formato A, 213 cuentas, función pura sin base de datos): propone 8 papeles (Proveedores, Clientes, Caja chica, IVA débito compartido para contribuyentes y consumidor final, retención de renta y pago a cuenta). Sin elegir, por tener varios candidatos: **Banco** (2) y **Ventas** (6). **IVA crédito fiscal:** este catálogo no tiene `110600` ni una cuenta «IVA crédito fiscal»; el papel se llama así y no se confunde con otras cuentas de IVA (pendiente por aplicar, por pagar, remanente). Se asigna a mano. Costo de venta solo existe como grupo (`4101`).

**Pendientes (menores):** botón «Proponer cuentas SV» en el formulario (KF-08.6b; resuelto por la página de KF-08.5c, paso 3); crear cuentas que falten, p. ej. «Gastos por clasificar».

### KF-08.7 · Entrega y revisión · 2026-12-04

**Entrega (Gemini, dos iteraciones).** Módulo `configuracion/crear_cuenta_iva.py` (funciones puras de detección y opciones, y creación con base de datos), método `kontaflow_sv.api.crear_cuenta_iva_credito` (POST) y dos archivos de pruebas.

**Iteración 2 (pedida por Sonnet; reproducido por el orquestador):** la forma mayor ofrecía `1106` aunque existía `110600` (misma cuenta con ceros), y la subcuenta ofrecía `111000` bajo `1109` (fuera de su rango). Corregido: los códigos se comparan también sin ceros finales y la subcuenta busca un hueco dentro del rango de la madre o avisa si no hay. Además: desempate determinista con hijas de longitudes mixtas, la respuesta informa el `kf_cuenta_iva_credito` actual si la cuenta ya existe, aviso si «IVA crédito fiscal» existe como grupo, y pruebas de `asignar=0` y de un rechazo real de la validación de KF-08.6. Mutaciones (a) a (e) detectadas.

**Revisión.** Iteración 1: Gemini low aprueba; Sonnet pide cambios (dos mayores). Iteración 2: **los dos aprueban**.

**Verificación del orquestador.** 9 pruebas de integración del módulo en verde. Suite completa: **152 unitarias (14 omitidas), 167 de integración y 107 sin categoría en verde**. Catálogo real (función pura): ofrece mayor `1106` bajo `11 CORRIENTE`, subcuenta `110702` bajo `1107 IMPUESTOS POR RECUPERAR` y subcuenta `110910` bajo `1109 PAGOS ANTICIPADOS`; avisa que `110701` y `110908` son de detalle. No elige sola.

**Pendientes (menores):** concurrencia sin bloqueo (ERPNext rechaza el código duplicado, sin corrupción); sin prueba unitaria propia del aviso de grupo «IVA crédito fiscal»; la pantalla para usarlo va en KF-08.6b.

### KF-08.6 · Iteraciones 3 y 4: cuentas de IVA · 2026-12-04

**Motivo.** La propuesta asignaba «IVA POR PAGAR» a los dos papeles de IVA débito; en el catálogo real las cuentas correctas son las hijas «Por ventas a consumidor final» y «Por ventas a contribuyentes» del grupo «Débito fiscal IVA», cuyo nombre no dice IVA. La persona responsable aclaró las cinco cuentas de IVA (ver «Cuentas de IVA (no confundir)» en el [glosario](glosario-es-SV.md)).

**Cambios.**
- IVA débito por el nombre de los grupos ancestros; la herencia se corta en grupos intermedios con exclusión (por pagar, remanente, pendiente, retenciones, percepciones).
- IVA crédito solo por `110600` o por el nombre propio «IVA crédito fiscal», sea cuenta de mayor (`1106`/`1107`) o subcuenta de «Pagos anticipados» o «Impuestos por recuperar»; nunca remanente, pendiente, por pagar ni por recuperar.
- Tres papeles opcionales nuevos: **IVA por pagar**, **Remanente de IVA** e **IVA pendiente por aplicar** (`kf_cuenta_iva_por_pagar`, `kf_cuenta_remanente_iva`, `kf_cuenta_iva_pendiente_aplicar`).
- Madre por código solo si `parent_account` está vacío.

**Revisión.** Iteración 3: los dos revisores pidieron cambios; el principal (la mutación «IVA POR PAGAR» no fallaba ninguna prueba) lo comprobó el orquestador a mano. Iteración 4: **Sonnet y Gemini low aprueban**; la mutación repetida a mano da 2 fallos. Mutaciones (f), (g), (h) e (i) detectadas.

**Verificación.** `bench migrate` aplicado. Suite completa: **152 unitarias (14 omitidas), 158 de integración y 84 sin categoría en verde**. Catálogo real: débito a contribuyentes `21060102`, débito a consumidor final `21060101`, IVA por pagar `21060103`, IVA pendiente por aplicar `110905`; IVA crédito sin propuesta porque el catálogo no tiene la cuenta (la crea **KF-08.7**).

### KF-08.3 · Entrega y revisión · 2026-12-01

**Ejecutor:** Gemini (`gemini-4-neon-medium`), en paralelo con KF-21. Módulo `kontaflow_sv/catalogo_cuentas/`:
- `nucleo.py`: funciones puras. Lee `.xls`/`.xlsx`, normaliza `1101.0` → `1101`, busca la madre por el prefijo propio más largo, aplica el mapa de clases configurable (las clases sin mapa fallan y las excluidas se informan) y acumula los errores con su número de fila.
- `servicio.py`: reutiliza `validate_company`, `unset_existing_data` y `create_charts` de ERPNext.
- API `kontaflow_sv.api.importar_catalogo_cuentas` (POST) con vista previa (`confirmar=0`) que no escribe.

**Iteración 2:** un defecto encontrado por el orquestador en la integración. Al crear una empresa de El Salvador, ERPNext genera un `Item Tax Template` que enlaza la cuenta VAT, y `unset_existing_data` no lo borra. Por eso **todo reemplazo de una empresa SV nueva fallaba**. Correcciones:
- se borran antes esas plantillas;
- un savepoint deja intacto el catálogo anterior si algo falla;
- el mensaje en español nombra la plantilla en uso.

La iteración daba acceso a System Manager **suplantando temporalmente a Administrator**. El orquestador lo eliminó: ahora solo `Accounts Manager`, como el importador de ERPNext. El encargo está actualizado.

**Iteración 3 (orquestador, hallazgos de la revisión):**
- topes de 5 MB, 50 MB descomprimido (`.xlsx`) y 20 000 filas, para que un archivo enorme o una bomba zip no cuelguen el worker;
- se restauran `ignore_update_nsm` y `auto_commit_on_many_writes`, que `create_charts` y `rebuild_tree` dejan activos si fallan a mitad;
- prueba de punta a punta con un usuario Accounts Manager real;
- las pruebas crean su propio grupo de artículos y su propia UOM, porque el sitio de desarrollo no tiene.

**Verificación del orquestador:** 20 pruebas unitarias y 6 de integración del módulo en verde. Suite completa (antes de la iteración 3): **152 + 49 unitarias y 149 de integración en verde**. Con los **catálogos reales** (fuera del repositorio):
- **Formato A (213 cuentas):** la clase 6 sin mapa falla con un mensaje claro; con `6 → Equity` es válido (59 grupos y 154 de detalle). La importación real en una empresa temporal, deshecha con rollback, creó las 213 cuentas con su jerarquía.
- **Formato B (leído del PDF solo para la prueba):** 710 cuentas válidas excluyendo las clases 6 y 7 (cuentas de orden).

Mutaciones (a) madre por el prefijo más corto, (b) sin normalizar `1101.0` y (c) clase sin mapa: detectadas (informe del ejecutor; hashes idénticos tras restaurar).

**Doble revisión.**
- Sonnet: aprueba con reservas; dos importantes (sin límite de tamaño y el indicador `ignore_update_nsm` que queda activo), corregidos en la iteración 3.
- Gemini low: aprueba, sin importantes.

**Pendientes de KF-08.3 (menores):**
1. Tras importar, los campos de cuentas por defecto de la empresa quedan vacíos (`set_default_accounts` no se llama a propósito): los asigna **KF-08.6**.
2. La pantalla para subir el archivo (**KF-08.3b**) quedó resuelta en la página de KF-08.5c, paso 2.
3. Los mensajes de error de `xlrd`/`openpyxl` se muestran tal cual al usuario.
4. Faltan pruebas de un fallo a mitad de `create_charts` y de JSON inválido en `mapa_clases` y `excluir_clases` por la API.
5. El importador solo sirve para empresas **nuevas** (sin partidas ni configuraciones en uso). Agregar cuentas a un catálogo existente sería otra tarea.

### KF-21 · Entrega y revisión · 2026-12-01

**Ejecutor:** Gemini (`gemini-4-neon-medium`).
- Idioma `es-SV` («Español (El Salvador)», `based_on = es`), creado de forma idempotente en `after_install`/`after_migrate` (`kontaflow_sv/configuracion/idioma_es_sv.py`).
- `kontaflow_sv/translations/es-SV.csv` con los **43 términos** del [glosario](glosario-es-SV.md), y una prueba que exige que el glosario y el CSV coincidan fila por fila.
- No cambia el idioma del sistema ni el de ningún usuario.
- Mutación (quitar una fila del CSV): detectada.

**Iteración 2 (orquestador):**
- las utilidades que leen `docs/` pasaron a `kontaflow_sv/tests/glosario_es_sv.py`, porque en producción fallarían sin la carpeta `docs/`;
- prueba nueva de lo que recibe el navegador (`get_all_translations("es-SV")`);
- `tearDown` que siempre restaura el idioma.

**Verificación:** `migrate`, 5 unitarias y 4 de integración en verde. Con `es-SV`: «General Ledger» → «Libro mayor», «Balance Sheet» → «Balance general». Lo demás cae a `es`, y `es` no cambia.

**Doble revisión.**
- Sonnet: aprueba; señaló como importante las utilidades del glosario en producción (corregido) y comprobó que las traducciones tienen sentido en otros usos de ERPNext.
- Gemini low: pidió iterar solo porque la guía no estaba actualizada. Era intencionado por el trabajo en paralelo, y la integró el orquestador.

**Pendientes:** los términos «Pendientes» del glosario (Item, Stock, Submit, Tax Id…), para revisarlos con el auditor.

### KF-08.2 · Entrega y revisión · 2026-12-01

**Ejecutor:** Gemini (`gemini-4-neon-medium`). Módulo `kontaflow_sv/configuracion/` (`campos_fiscales.py` y `formatos_sv.py`): seis campos `kf_` (tipo de documento CAT-022, NRC, actividad CAT-019, tipo de contribuyente, departamento CAT-012 y municipio CAT-013 filtrado por departamento) en Company, Supplier y Customer, creados por código con `create_custom_fields(update=True)` en `after_install` y `after_migrate`; validación en el servidor (`doc_events` `validate`) con reglas puras; NRC normalizado a dígitos; formato de NIT/DUI en `tax_id` validado sin reescribirlo (solo si hay `kf_tipo_documento`); catálogo con título legible en los enlaces. Proveedores y clientes compartidos entre empresas.

**Iteración 2 (defecto encontrado por el orquestador en Desk):** en Supplier y Customer la sección caía dentro de la pestaña Productos, porque Frappe 17 (`frappe/model/meta.py:616-626`) coloca una Section Break con `insert_after` antes de la siguiente Section Break sin detenerse en un Tab Break. Corregido con una pestaña propia `kf_pestana_fiscal` «Datos fiscales SV» tras Impuesto (Company conserva la sección colapsable tras `reporting_currency`), borrado idempotente de los Custom Field `kf_` obsoletos y una prueba de ubicación sobre `frappe.get_meta`. Ni las pruebas ni los dos revisores lo detectaron en la iteración 1: comprobaban la existencia de los campos, no el orden real.

**Verificación del orquestador:** `bench migrate` en `kf.localhost` y `demo.localhost`; orden real comprobado con `get_meta`; suite completa **152 + 28 unitarias y 140 de integración en verde** (el orquestador corrigió `test_company_de_fixtures_sin_campos_kf_se_guarda_igual`, que llamaba a `save()` sobre el envoltorio `Empresa` de las fixtures; módulo 7/7 tras el arreglo); `ruff` limpio. Mutaciones (a) municipio sin comprobar departamento, (b) NRC sin normalizar y (c) sin filtrar por `activo`: detectadas (informe del ejecutor, hashes idénticos tras restaurar). Recorrido en Desk en `demo.localhost`: pestaña «Datos fiscales SV» del proveedor con NIT, NRC, actividad, departamento y municipio mostrados por nombre.

**Doble revisión.** Iteración 1: Sonnet y Gemini low aprueban sin bloqueantes ni importantes. Iteración 2: ambos aprueban.

**Pendientes de KF-08.2 (menores):**
1. **Cualquier campo `kf_` nuevo en Company, Supplier o Customer (KF-08.5, KF-09) debe registrarse en `CAMPOS_FISCALES`**: `instalar_campos_fiscales` borra en cada `migrate` los Custom Field `kf_` de esos DocTypes que no estén ahí.
2. Las opciones de `kf_tipo_contribuyente` (Gran, Mediano, Otro contribuyente) esperan la confirmación del auditor (pregunta A1 del cuestionario).
3. La prueba de ubicación no comprueba que la pestaña o la sección contengan solo los seis campos `kf_` (sin campos estándar absorbidos).
4. Un `tax_id` sin `kf_tipo_documento` no se valida (documentado).

### KF-08.1 · Entrega y revisión · 2026-11-30

**Ejecutor:** Gemini (`gemini-4-neon-medium`). DocType `KontaFlow Catalogo Hacienda` (nombres `CAT-013-05-26` y `CAT-0xx-<código>`, `catalogo` indexado, `descripcion` y `seccion` con longitud 250 por textos de CAT-019 de hasta 144 caracteres; lectura para System Manager, Accounts Manager, Accounts User y Purchase User, escritura solo System Manager). Generador puro `kontaflow_sv/catalogos/generar.py` (`generar_desde_filas` y `generar_desde_xlsx`) con todas las trampas del libro validadas; datos versionados en `kontaflow_sv/catalogos/hacienda.json`; `sincronizar_catalogos()` idempotente (inserta, actualiza, desactiva sin borrar) en `after_install` y `after_migrate`. Recuentos: CAT-002 13, CAT-012 15, CAT-013 45 (`00` y 44 municipios), CAT-014 40, CAT-015 47 (D4 y D5 con secciones `1,2`), CAT-019 774, CAT-022 5. Mutaciones (a) departamento sin verificar y (b) notas al pie sin quitar: detectadas (informe del ejecutor).

**Verificación del orquestador:** `bench migrate` creó el DocType y sincronizó los **939 registros**; un segundo `migrate` no cambió el recuento. Suite completa: **163 unitarias (11 nuevas) y 133 de integración (4 nuevas) en verde**; tras la suite el catálogo seguía con 939 registros activos. `ruff check` limpio; `ruff format --check` solo marca `hooks.py`, preexistente (el diff toca dos líneas).

**Doble revisión.** `sonnet-reviewer`: aprobar, sin bloqueantes ni importantes; **regeneró los registros desde el xlsx real y coinciden exactamente con `hacienda.json`**. Gemini low: aprobar, sin bloqueantes ni importantes.

**Pendientes de KF-08.1 (menores, sin aplicar):**
1. La sincronización **reactiva** (`activo = 1`) un registro del JSON que alguien haya desactivado a mano: el JSON es la fuente de verdad (documentado en la guía). Confirmar como intención o cambiarlo si se quiere permitir desactivar códigos localmente.
2. En un sitio nuevo las 939 altas se hacen con un `insert` por registro (correcto, no masivo). Medir el tiempo en la primera instalación del VPS (KF-15).
3. Faltan pruebas de actualización de `departamento`, `seccion` y `notas` (solo se prueba `descripcion` y `activo`), de que los hooks estén registrados, y de permisos de escritura y borrado más allá de `has_permission`.
4. `test_recuentos_esperados` fija los recuentos exactos: hay que actualizarlo cuando Hacienda publique un libro nuevo; tiene una aserción redundante (`assertGreaterEqual(…, 5)`).
5. Los encabezados de catálogo se reconocen por texto (`Código | Valores`, `ACTIVIDADES ECONÓMICAS`); un encabezado distinto en un libro futuro haría fallar el generador (falla ruidosa, no silenciosa).
6. CAT-008 (Distrito) no se cargó porque el libro no indica a qué municipio pertenece cada distrito.

## KF-04 · Vista previa del Libro de Compras

### KF-04.1 · Consulta y permisos

- [x] Consultar `KontaFlow DTE Compra` en estado **Borrador**, con una empresa y un mes obligatorios. Usar `fecha_emision` desde el primer día del mes hasta el primer día del mes siguiente, excluido. Incluir CCF v3 y v4.
- [x] Aplicar los permisos del usuario sobre la empresa y los DTE. Ordenar por fecha de emisión y usar el nombre del documento para desempatar.
- [x] Probar con datos ficticios los límites del mes, un período vacío, un mes inválido y el aislamiento entre dos empresas. Verificar que un usuario autorizado vea su empresa y que una empresa ajena produzca un error de permiso.

### KF-04.2 · Filas y totales

- [x] Proyectar una fila por DTE con fecha de emisión, proveedor, NIT del emisor, número de control, montos gravados, exentos y no sujetos, IVA, advertencias e identificador del borrador.
- [x] Sumar las cuatro columnas monetarias con aritmética decimal sobre todos los borradores autorizados del período. Usar los importes ya guardados en el DTE. Conservar las advertencias de cada fila.
- [x] Probar importes fraccionarios, una fila con advertencia y un período vacío. Comparar las sumas con el detalle para detectar duplicados y errores de precisión.

### KF-04.3 · Reporte en Frappe Desk

- [x] Exponer la consulta como reporte de lectura con filtros obligatorios de empresa y mes. Mostrar el título **Vista previa del Libro de Compras**, las filas y los totales.
- [x] Enlazar cada fila al borrador correspondiente mediante un enlace de Frappe. Mantener los controles de permisos también al ejecutar el reporte directamente.
- [~] Verificar desde Desk los filtros, las advertencias, el caso sin resultados y el enlace. Dejar instrucciones para repetir el flujo con datos ficticios.

### KF-04-R · Revisión independiente

Leyenda: `[x]` hecho, `[~]` hecho con una condición abierta, `[ ]` pendiente.

- [ ] Comparar los totales con los borradores de prueba y repetir los casos de fechas, permisos y aislamiento. Verificar que el enlace abra el registro correcto y que el reporte solo lea datos.
- [ ] Ejecutar las pruebas de KF-04 y la regresión de ingesta v3/v4 en el sitio de desarrollo. Registrar comandos, resultados y limitaciones en este tablero.

## Revisión

### KF-04-R · Entrega KF-04.3 · agente-revisor-1 · 2026-11-19

Revisé los seis archivos nuevos y el cambio de guía en `vivid-delphinium`, sobre la base `cee9276`. El reporte estándar delega en `vista_previa` y conserva la consulta autorizada, los límites del mes y la suma con `Decimal`. Los cambios se limitan a las rutas del encargo.

**Verificación independiente en `kf.localhost`.** Con los esquemas v3 y v4 configurados, ejecuté `bench --site kf.localhost run-tests --app kontaflow_sv`. Pasaron las 82 unitarias. La corrida de integración se interrumpió tras 26 pruebas y cuatro errores. El primer interbloqueo de MariaDB (1213) ocurrió en `TestIngestaConcurrente.tearDownClass` al eliminar las cuentas de una empresa ficticia. El log del ejecutor registra 104 integraciones aprobadas en su corrida completa.

- Repetí la suite completa con Desk detenido. Pasaron las 82 unitarias. La integración ejecutó 104 pruebas con 12 errores. En las clases de consulta y reporte, los primeros errores ocurrieron en `borrar_dte` durante `setUp` (MariaDB 1020 sobre `KontaFlow DTE Compra Item`). Los siguientes casos de esas clases fallaron porque su empresa ficticia dejó de estar disponible tras la reversión de la transacción. Retiré las dos empresas ficticias que dejó la primera corrida y comprobé que las empresas afectadas del reintento ya no existían.
- Repetí el comando con `--module kontaflow_sv.tests.<módulo>` por separado. Pasaron 15 pruebas de `test_libro_compras_consulta`, 15 de `test_libro_compras_vista_previa`, 11 de `test_libro_compras_reporte` y 50 de `test_ingesta_dte_compra`.
- Por la vía de `frappe.desk.query_report.run` comprobé los filtros requeridos, mes inválido, aislamiento por empresa, rechazo por rol, período vacío y ausencia de cambios en los borradores. La suite comprobó los límites de fecha, el IVA guardado, una sola fila de totales y la conservación de centavos al serializar a JSON, incluidos `1,00` y `15 308 642 197,53`.
- Pasaron `ruff check --no-cache`, `ruff format --check --no-cache`, `node --check` y `git diff --check`. Los logs del ejecutor muestran fallos para las siete mutaciones pedidas: total automático, suma con `float`, enlace eliminado, filtro opcional, sustitución de la consulta autorizada, advertencias descartadas y total duplicado. Revisé esos logs sin mutar el código entregado.

**Desk y decisión pendiente.** Con `bench start`, la navegación normal en `kf.localhost` redirigió a `/desk/setup-wizard/0`. Repetí la prueba en Chromium simulando la configuración completada solo en el navegador. Con Administrator confirmé el título, los filtros, las dos filas, la advertencia, el período vacío y los totales de 110,00 gravadas y 13,30 de IVA. Con ambos usuarios abrí el borrador correcto y confirmé que el total carece de enlace. Con Accounts User confirmé que la empresa ajena quedó fuera del selector y que la ejecución directa devolvió un 403. Retiré los datos ficticios al terminar.

**Dictamen para Claude.** Sin defectos funcionales reproducidos en el reporte. Mantener KF-04.3 en revisión hasta obtener una corrida completa repetible y verificar el recorrido documentado en un sitio con el asistente inicial completado.

#### Informe de revisión · KF-04.3 · agente-revisor-2 (2026-11-19)

Base `cee9276`, worktree `vivid-delphinium`, cambios sin commit. Revisión de solo lectura: restauré tras cada mutación los archivos que alteré temporalmente y verifiqué que el árbol quedó idéntico.

| # | Área | Resultado | Evidencia | Severidad |
| --- | --- | --- | --- | --- |
| 1 | Alcance | Cumple | Solo rutas previstas: `report/…` (4 archivos), `test_libro_compras_reporte.py` y `docs/DESARROLLO_LOCAL.md`. `vista_previa.py`, `consulta.py`, `hooks.py` y el tablero intactos. | — |
| 2 | Instalación | Cumple | `bench --site kf.localhost migrate` sin errores. Reporte estándar, Script Report, roles Accounts User, Accounts Manager y System Manager, `add_total_row` 0, `prepared_report` 0. | — |
| 3 | Filtros obligatorios | Cumple | `reqd` en `company` y `mes` en el JS (sin valor por defecto en `mes`). Ejecución directa sin filtros, con mes inválido (`2026-13`) o sin mes lanza `ValidationError` desde `vista_previa`. | — |
| 4 | Columnas y filas | Cumple | 13 columnas en el orden de `COLUMNAS` y con las etiquetas literales; «IVA del DTE» muestra el IVA guardado (12,00 sobre 100,00). Filas idénticas a `vista_previa`; advertencias unidas con `"; "`. | — |
| 5 | Enlace y fila Total | Cumple | Borrador es `Link` a `KontaFlow DTE Compra`; la fila Total lleva «Total» en Proveedor y no tiene `name`. | — |
| 6 | Totales y precisión | Cumple | Totales de `vista_previa` (`Decimal`) con `quantize(0,01)`, sin `add_total_row` ni `float`. Camino completo `run` → `as_json`: diez filas de 0,10 suman 1,00 y 15 308 642 197,53 conserva los centavos. | — |
| 7 | Permisos y aislamiento | Cumple | Contador de A ve solo sus DTE; empresa B y empresa inexistente dan `PermissionError` con el mismo mensaje; usuario sin rol de contabilidad es rechazado. Todo por `frappe.desk.query_report.run`. | — |
| 8 | Período vacío y aviso | Cumple | Sin filas devuelve `[]` y «No hay borradores de CCF para la empresa y el mes indicados», sin error. Aviso «1 borrador tiene advertencias» / «N borradores tienen advertencias». | — |
| 9 | Solo lectura | Cumple | Prueba compara nombres y `modified` antes y después. El código solo llama a `vista_previa` y `get_cached_value`. | — |
| 10 | Pruebas | Cumple | `bench --site kf.localhost run-tests --app kontaflow_sv`: **104 pruebas de integración, OK** (93 previas + 11 nuevas), 89 s. No volví a ejecutar las 82 unitarias, que esta tarea no toca. | — |
| 11 | Mutaciones | Cumple | Probé 5 y la suite detectó las 5: `mes` sin `reqd`, Borrador como `Data`, advertencias descartadas, fila Total duplicada y importes en `float`. No probé «`get_all` en lugar de la consulta autorizada». | — |
| 12 | Calidad | Cumple | `ruff check` y `ruff format --check` limpios sobre los archivos nuevos. | — |
| 13 | Flujo manual en Desk | **No verificado por mí** | No abrí Desk ni un navegador. La guía de `DESARROLLO_LOCAL.md` es coherente con los helpers y los importes (110,00 gravadas y 13,30 de IVA con los dos DTE del ejemplo), pero el enlace y los filtros en pantalla quedan sin ver. | Media |
| 14 | `formatter` del JS | Observación | Escapa el valor de las columnas `Data` y el formateador por defecto de Frappe lo desescapa y lo vuelve a escapar. Es inocuo, aunque redundante. | Baja |
| 15 | Prueba de filtros en Desk | Observación | `test_filtros_obligatorios_en_desk` verifica `reqd` con expresiones regulares sobre el texto del script; detecta el cambio, pero es frágil ante reformateos. | Baja |

**Veredicto: aprobada con una condición.** No hay hallazgos que bloqueen. Antes de cerrar KF-04-R conviene que alguien repita en Desk los pasos 1 a 5 de la guía (filtros, filas, enlace, caso vacío y usuario limitado), porque ninguna prueba automática cubre la interfaz. Los puntos 14 y 15 son opcionales.

### Decisión de Claude (orquestador) · 2026-11-19

Con la persona responsable: se commitea KF-04.3 (`7f165d2`) y se integra en `main`. Evalúo así los dictámenes:
- **Corrida completa repetible:** la condición del revisor 1 queda cubierta. Repetí en `kf.localhost`, con servicios arriba y sin otras corridas en paralelo, `bench --site kf.localhost run-tests --app kontaflow_sv`: **82 unitarias y 104 de integración, OK** (68 s), igual que el revisor 2 y el ejecutor. Los 12 errores del revisor 1 (MariaDB 1020 y 1213 en `setUp` y `tearDownClass`) no se reprodujeron; encajan con corridas simultáneas sobre el mismo sitio. Queda como riesgo conocido: **no ejecutar dos suites a la vez sobre `kf.localhost`**.
- **Mutaciones:** cubiertas entre ambos revisores las siete pedidas (el revisor 2 no probó la sustitución por `get_all`; el revisor 1 la revisó en los logs del ejecutor).
- **Pendiente (condición abierta de KF-04-R):** el recorrido en Desk de los pasos 1 a 5 de `docs/DESARROLLO_LOCAL.md` en un sitio con el asistente inicial completado. El revisor 1 lo hizo en Chromium simulando esa configuración solo en el navegador, y el revisor 2 no abrió Desk.
- **Observaciones opcionales (baja):** el `formatter` del JS escapa de más (inocuo) y `test_filtros_obligatorios_en_desk` lee el texto del script con expresiones regulares (frágil ante reformateos).

### KF-05-R · Entrega KF-05 · agente-revisor-1 · 2026-11-19

**Dictamen para Claude. Solicitar cambios.** Revisé la entrega sin commit en `vivid-delphinium`, sobre `6d16d03`, contra el encargo vigente de KF-05 (hoy en `docs/encargos/KF-05.md`).

1. **[P1] El archivo conserva la distribución sustituida de Oculus.** `exportacion.py:15–40,126–148` crea una hoja `Libro de compras` de 24 columnas desde un `Workbook()` vacío. La referencia `LibroCompras` tiene 20 columnas y 15 rangos combinados. El archivo generado tiene cero combinaciones y comienza con encabezados en la fila 1. Faltan la cabecera de empresa, mes, año, NIT y NRC, el detalle desde la fila 8, el TOTAL en E y las líneas de firma. La copia de la plantilla prevista tampoco aparece en el árbol. La guía de Desk y `test_libro_compras_exportacion.py:159` fijan el formato anterior.
2. **[P1] El total por documento y por período excluye las compras exentas.** `exportacion.py:78–86` suma gravadas e IVA guardado. Reabrí con openpyxl un archivo que generé en memoria con 100,00 gravadas, 12,00 de IVA y 5,05 exentas. El detalle exportado mostró 112,00 en O2 y el total exigido en R8 es 117,05. Los acumulados se alimentan del mismo importe incompleto.
3. **[P2] Faltan FOVIAL, COTRANS y la nota de compras no sujetas.** `exportacion.py:42,104–112` solo lee importes del documento padre y deja sin origen la columna agrupada de contribuciones. El encargo exige leer los tributos autorizados `D1` y `C8` y escribirlos en N y O. El archivo pone las compras no sujetas en una columna propia y omite la nota con cantidad de documentos e importe.

**Comprobaciones.** `git diff --check`, `node --check`, `ruff check` y `ruff format --check` pasaron. Por inspección, el endpoint reutiliza `consultar_borradores`, exige permiso de exportación y limita la lectura de importes a los nombres consultados. La lógica usa `Decimal` y rechaza tipos sin regla. Quedan sin verificación independiente la suite completa, las mutaciones y la descarga desde Desk. La siguiente entrega debe validar el XLSX resultante contra la plantilla vigente, incluidos permisos por API, más de 35 borradores, el mapeo A–T y los centavos en el XML.

### KF-05-R · Ronda 2 · sonnet-reviewer · 2026-11-19

Revisión de solo lectura de la entrega sin commit en `vivid-delphinium` (base `6d16d03`): `exportacion.py`, `plantilla_libro_compras.xlsx`, `test_libro_compras_exportacion.py`, `api.py`, el `.js` del reporte y `DESARROLLO_LOCAL.md`. Es la primera de las dos revisiones de la ronda 2; falta la de Codex Sol. Los tres hallazgos de la ronda 1 están corregidos en el árbol actual, aunque el tablero seguía marcando la iteración 2 como pausada.

| # | Área | Resultado | Evidencia |
| --- | --- | --- | --- |
| 1 | P1 ronda 1 · distribución | Corregido | El libro parte de la copia de la plantilla, con una sola hoja `LibroCompras`. Conserva las 15 combinaciones, la cabecera (A1, B3, Q3, B4, Q4), el detalle desde la fila 8, TOTAL en E y las dos líneas de firma. Lo comprobé generando libros de 3, 35 y 40 filas con `_crear_xlsx`: el pie se desplaza bien (TOTAL en E12 con 3 filas y en E49 con 40), con las alturas de fila y sin filas de ejemplo residuales. |
| 2 | P1 ronda 1 · total sin exentas | Corregido | `TOTAL COMPRAS = SUM(G:M)` (`COLUMNAS[6:13]`). Con 5,05 exentas, 100,10 gravadas y 13,01 de IVA, R da 118,16. Percibido (Q), retenido (S) y contribución especial quedan fuera. |
| 3 | P2 ronda 1 · tributos y no sujetas | Corregido | N y O suman los tributos `D1` y `C8` leídos con `CAST … AS CHAR` sobre los nombres autorizados. La nota «Compras no sujetas no incluidas: N documentos por $X» aparece bajo la firma y solo si hay no sujetas. |
| 4 | Importes exactos | Cumple | Las celdas se escriben desde `Decimal` con `data_type="n"`; en el XML quedan `118.16` y `2.00`, sin `float`. |
| 5 | Permisos | Cumple | `consultar_borradores` primero y después `has_permission(..., "export", throw=True)`. La API usa `methods=["POST"]` y el botón envía `open_url_post`. |
| 6 | Pruebas | Cumple | Suite completa en `kf.localhost`: **86 unitarias y 114 de integración, OK** (93 s). Son 4 y 10 más que la base de 82 y 104; las 10 integraciones son las del módulo nuevo. |
| 7 | Mutaciones | Cumple | Probé 5 sobre `exportacion.py` con el módulo nuevo; la suite detectó las 5: sin permiso de exportación, total que suma percibido y retenido, filas de ejemplo sin borrar, importes por `float` y tipo desconocido tolerado. Restauré el archivo (mismo hash). No probé las demás mutaciones del encargo. |
| 8 | Calidad | Cumple | `ruff check` y `ruff format --check` limpios en los tres archivos Python, y `git diff --check` sin avisos. |
| 9 | Descarga y flujo en Desk | **No verificado por mí** | No abrí Desk ni un navegador ni una hoja de cálculo: solo inspeccioné el XLSX con openpyxl. La guía de `DESARROLLO_LOCAL.md` es coherente con los importes (128,35 en R). |
| 10 | Formato condicional | Observación (baja) | La plantilla trae 13 reglas `duplicateValues` en la columna C, con rangos fijos (`C8`, `C9:C10`… `C43:C1048576`). `insert_rows` no los desplaza, de modo que con más de 35 documentos el resaltado de duplicados no cubre bien las filas añadidas. Es solo visual. |
| 11 | Fila de TOTAL | Observación (baja) | Las columnas sin dato (H, I, K, L, P y T) salen con `0.00` en la fila TOTAL. El encargo pide vacías en las filas de datos, que sí lo están; en el total es una decisión de presentación. |
| 12 | Nota de no sujetas | Observación (baja) | Con un solo documento dice «1 documentos». |

**Veredicto: aprobada con observaciones menores.** No encontré defectos que bloqueen. Antes de cerrar KF-05-R faltan la segunda revisión (Codex Sol) y el recorrido manual en Desk: descarga con el botón, apertura en una hoja de cálculo y repetición con el usuario limitado. Los puntos 10 a 12 son opcionales.

**Entorno.** `~/frappe-kf/tools/arrancar-servicios.sh` no regresa al terminal: ejecutado dentro de una tarea que luego se detiene, arrastra a MariaDB. Se lanza con `setsid nohup … &`. Dejé los servicios arriba y sin suites en marcha.

### KF-05-R · Ronda 2 · Codex Sol (revisor 2) · 2026-11-19

**Dictamen para Claude. Aprobada en revisión técnica, con el recorrido en Desk pendiente para el cierre.** Revisé los seis archivos de la entrega sin commit en `vivid-delphinium`, base `6d16d03`. Confirmé que se corrigieron los tres hallazgos de la ronda 1.

- **Plantilla.** Generé y reabrí libros con 1, 35 y 40 borradores ficticios. La salida contiene solo `LibroCompras`, conserva las 15 combinaciones y desplaza el TOTAL y la nota con el detalle. La prueba de integración también comprueba encabezados, anchos, estilos y firma.
- **Importes.** Con 5,05 exentas, 100,00 gravadas y 12,00 de IVA guardado, R8 contiene 117,05. Con 40 filas, R49 contiene 4 682,00. FOVIAL, COTRANS, percibido y retenido salen en N, O, Q y S, respectivamente, fuera de ese total. La nota cuenta los documentos con compras no sujetas y suma esos importes. El módulo verifica los centavos en el XML y el rechazo de tipos sin regla de signo.
- **Permisos y filtros.** El módulo verificó exportación limitada a registros visibles, denegación por empresa ajena e inexistente, usuario sin rol y usuario con lectura pero sin exportación. También pasó la cobertura de filtros inválidos, período vacío y conservación de los borradores.
- **Comprobaciones propias.** En `kf.localhost`, `bench --site kf.localhost run-tests --app kontaflow_sv --module kontaflow_sv.tests.test_libro_compras_exportacion` pasó **4 unitarias y 10 de integración**. Pasaron Ruff (lint y formato), `node --check` y `git diff --check`. La suite completa y las mutaciones constan en el informe de Sonnet; esta revisión ejecutó el módulo de exportación y comprobó los XLSX en memoria.

El cierre queda a cargo del orquestador tras verificar la descarga desde el botón de Desk, abrir el archivo en una hoja de cálculo y repetir con un usuario limitado a su empresa.

### KF-05-R · Recorrido en Desk · Claude (orquestador) · 2026-11-19

Recorrí `docs/DESARROLLO_LOCAL.md` (sección KF-05) en `kf.localhost` con Chromium automatizado (Playwright), sobre el árbol sin commit de `vivid-delphinium`. El sitio sigue sin el asistente inicial de Frappe, así que simulé la configuración completa solo en el navegador (sin tocar el sitio). Datos ficticios con `FixturesDePrueba`; los retiré al terminar (0 empresas «KF Prueba», 0 borradores y el usuario temporal eliminado).

| Paso | Resultado |
| --- | --- |
| 1. Botón con Administrator, empresa A, `2026-09` | Descarga `<empresa>_Libro de compras_2026-09_borradores.xlsx`. El reporte exige Empresa y Mes. |
| 2. Contenido del archivo | Una sola hoja `LibroCompras`, 15 combinaciones, A1 con la empresa, B3 SEPTIEMBRE, Q3 2026, NIT en B4 y NRC en Q4. Los dos borradores ocupan las filas 8 y 9 en orden de emisión. |
| 3. Totales | TOTAL en E11: exentas 5,05 (G), gravadas 110,00 (J), crédito fiscal 13,30 (M) y TOTAL COMPRAS 128,35 (R). La fila 8 da 117,05. Firma en E14 y E15 y nota en A16: «Compras no sujetas no incluidas: 1 documentos por $2,10». |
| 4. Usuario limitado a la empresa A | Solo ve su empresa en el selector. La descarga de la empresa A da el mismo contenido que con Administrator. Por la API, la empresa B devuelve 403 («No tiene acceso a la empresa indicada»). |
| 4b. Período vacío `2026-10` | El reporte muestra «No hay borradores de CCF para la empresa y el mes indicados». **Defecto de UX:** al pulsar el botón con ese período, `open_url_post` saca al usuario de Desk y muestra una página «Server Error 417 · Uncaught Exception» sin el mensaje. La respuesta del servidor es correcta (`ValidationError` con el mensaje). |
| 5. Limpieza | Hecha. |

**Pendiente:** abrir el XLSX en una hoja de cálculo real (solo lo inspeccioné con openpyxl); solución para 4b (por ejemplo deshabilitar el botón o avisar en el cliente cuando el reporte está vacío, o exportar con `frappe.call`/descarga por fetch para mostrar el mensaje); las tres observaciones menores de Sonnet siguen sin atender.

### KF-05-3 · Entrega y revisión · 2026-11-19

**Entrega de Codex (Sol 6.2, medium).** Sin commit sobre `6d16d03`; modificó `docs/DESARROLLO_LOCAL.md`, el `.js` del reporte, `exportacion.py` y `test_libro_compras_exportacion.py`. El botón usa `fetch` POST con CSRF y muestra los errores con `frappe.msgprint` sin salir del reporte. Una sola regla `duplicateValues` cubre el detalle (`C8`, `C8:C42`, `C8:C47` con 1, 35 y 40 filas). La nota dice «1 documento» o «N documentos». La fila TOTAL no cambió. Detectó las 3 mutaciones pedidas. Su sandbox impidió la suite de integración (socket de MariaDB).

**Verificación del orquestador.** Suite completa en `kf.localhost`: **114 integraciones OK** (88 unitarias, según Codex). Recorrido en Desk con Playwright: período vacío `2026-10` conserva la página y muestra «No hay borradores de CCF para la empresa y el mes indicados»; la descarga con Administrator y con el usuario limitado a la empresa A da el mismo contenido (nota «1 documento por $2,10», regla `C8:C9`, TOTAL 128,35); empresa ajena por la API devuelve 403. Datos ficticios retirados.

**Doble revisión.** `sonnet-reviewer`: aprobada, sin hallazgos bloqueantes. Codex Sol: aprobada con una observación menor. Observaciones menores no bloqueantes: sin indicador rojo en los avisos y sin guarda contra doble clic (Sonnet); la prueba del formato condicional no comprueba `dxfId` (Sonnet); el JS no tiene prueba automatizada; la expresión regular del `filename` acepta `filename=""` (Sol), pero Frappe genera siempre un encabezado válido, por lo que no hay efecto real.

**Decisión de Claude.** KF-05 y KF-05-R quedan aprobadas técnicamente. Cierre (2026-11-20): la persona responsable abrió el XLSX en una hoja de cálculo y lo dio por bueno; se commitea (`5a674bf`).

### KF-06.1-R · Codex Sol (revisor 2) · 2026-11-20

**Dictamen para Claude. Solicitar cambios.** Revisé la entrega de ingesta 05/06 v4 sin commit en `vivid-delphinium`, base `5a674bf`.

1. **[P1] El cuadre de las notas confía en un subtotal sin verificar.** En `kontaflow_sv/ingesta/dte_compra.py:450,463–464,492–519`, el parser valida cada total de ventas contra los ítems, pero calcula el subtotal neto a partir de `subTotalVentas` sin comprobar que coincida con no sujetas + exentas + gravadas. Reproduje para 05 y 06 que un detalle con 100,00 gravadas y 12,00 de IVA acepta `subTotalVentas=1000`, `montoTotalOperacion=1012` y `totalPagar=1012`, sin una advertencia por esa diferencia. La API pasa ese resumen al borrador. Validar el cuadre de `subTotalVentas` antes de usarlo y cubrirlo en ambos tipos con una prueba.
2. **[P2] Un ítem puede apuntar a un documento ausente de las referencias de la nota.** En `kontaflow_sv/ingesta/dte_compra.py:309–327,370,389–391`, ambas referencias se validan por separado. En los dos fixtures cambié el número del primer ítem a `REFERENCIA-AJENA` y el parser lo aceptó junto con la referencia original de cabecera. Comprobar que cada ítem referencia un número declarado en la propia nota. Esta comprobación es interna al JSON y no requiere buscar un CCF ingerido.

**Verificación independiente.** Pasaron 10 casos del parser de notas, incluida la validación de ambos fixtures contra los esquemas del ZIP local, y 69 casos del parser y selector CCF v3/v4. Ejecuté los casos puros con `unittest` sin inicializar el sitio Frappe. Pasaron Ruff (lint y formato en siete archivos Python) y `git diff --check`. Por inspección, la entrega añade una tabla hija para las referencias, conserva la API y la lógica de identidad, y documenta `bench migrate`. No ejecuté la migración, las pruebas de integración, la suite completa ni las mutaciones en esta revisión.

### KF-06.1-2 · Entrega y verificación · 2026-11-20

**Entrega de Codex (Sol 6.2, low).** Sin commit sobre `5a674bf`; modificó `kontaflow_sv/ingesta/dte_compra.py` y `kontaflow_sv/tests/test_notas_v4.py`. Las notas 05 y 06 rechazan un `subTotalVentas` que difiere en más de 0,01 de no sujetas + exentas + gravadas (decisión de la persona responsable: rechazo, como el CCF), y cada ítem debe apuntar a un `numeroDocumento` declarado en el `documentoRelacionado` de su nota (los esquemas excluyen `null`, así que no se tolera la omisión). Detectó las 3 mutaciones pedidas. Su sandbox impidió la suite con Frappe (`logs/bench.log` de solo lectura).

**Verificación del orquestador.** Suite completa en `kf.localhost`: **102 unitarias y 117 de integración, OK**. Pendiente: doble revisión (sonnet-reviewer y Codex Sol en low) y autorización para commitear.

### KF-06.1-2-R · Doble revisión · 2026-11-20

Ambas de solo lectura sobre el árbol sin commit (base `5a674bf`); ninguna ejecutó la suite de Frappe ni la migración.

- **sonnet-reviewer: aprobar, sin hallazgos bloqueantes ni importantes.** Cinco observaciones bajas: falta test de `numeroDocumento` de ítem `None` o vacío; sin test de borde de la tolerancia de `subTotalVentas` (0,01 aceptada, 0,02 rechazada, ausente); `totalDescu` no se coteja con `montoDescu` de los ítems (laguna heredada, `dte_compra.py:518`); cobertura faltante (ND sin `numPagoElectronico`, CCF 03 con `documentoRelacionado`); el test de `totalGravada` (`test_notas_v4.py:88`) depende del orden de los cuadres.
- **Codex Sol: iteración 3.** Importante: `_texto` aplica `strip()` (`dte_compra.py:197`) y la referencia de ítem `"00017 "` se acepta contra la declarada `"00017"` (JSON válido por esquema en 05 y 06; reproducido por Sol y confirmado en el código por el orquestador). Menores: el caso de versión incorrecta de 06 parte de una NC con número de control `DTE-05` (`test_notas_v4.py:60`); la docstring de `api.py:11` dice que el tipo sale de `identificacion.version` (sale de `tipoDte`). Confirmó cuadre 0,01/0,02 en 05 y 06, CCF intacto y las 3 mutaciones detectadas.

**Decisión pendiente de la persona responsable:** la discrepancia es solo el recorte de espacios. Recomendación del orquestador: aprobar sin iteración 3 (los dos lados pasan por la misma normalización y se guarda el valor recortado) y absorber los menores y los tests de borde en una tarea posterior; la alternativa es una iteración 3 corta para comparar los valores originales.

### KF-06.2 · Entrega y revisión · 2026-11-20

**Entrega de Codex (Sol 6.2, medium).** Sin commit sobre `60bc1d3` en `vivid-delphinium`. Nuevos: `kontaflow_sv/libro_compras/signos.py` y `kontaflow_sv/tests/test_libro_compras_signos.py`. Modificados: `consulta.py` (`TIPOS_DTE = ("03","05","06")`), `vista_previa.py`, `exportacion.py`, el `.py` del reporte, `fixtures.py`, cuatro pruebas de `libro_compras` y `docs/DESARROLLO_LOCAL.md`. `signo` y `aplicar_signo` son la única regla; la vista previa muestra importes con signo, `tipo_dte` y `documento_relacionado`; el XLSX conserva A a T y calcula `R = SUM(G:M)` con signo; mensaje de período vacío «No hay borradores del Libro de Compras…». El `.js` no cambió. Cuadre de la prueba central: gravadas −14,78, exentas −2,91, no sujetas −1,00, IVA −2,03 (guía coherente). Mutaciones reportadas por Codex: 7 de 7 detectadas (4 puras, 3 con adaptador SQLite). Su sandbox impidió la suite de Frappe.

**Verificación del orquestador.** Servicios levantados con `arrancar-servicios.sh` (estaban caídos). Suite completa en `kf.localhost`: **103 unitarias y 120 de integración, OK**.

**Doble revisión.** `sonnet-reviewer`: aprobar; menor: la docstring de `api.py:18` sigue diciendo «borradores de CCF». Codex Sol: sin defectos funcionales bloqueantes; importante de proceso: falta evidencia de ejecución de las siete mutaciones (`KF-06.2.md:57`); `ruff`, `node --check` y `git diff --check` limpios. Ninguno recorrió Desk. **Decisión del orquestador (pendiente de ejecutar):** corregir la docstring, correr las tres mutaciones que requieren Frappe sobre el sitio real y registrarlas, y hacer el recorrido en Desk antes de pedir autorización de commit.

### Menores de KF-06.1 · Entrega y revisión · 2026-11-20

Cinco agentes `sonnet-implementer` (low) en la rama `kf-06-1-menores`, worktree `~/.claudette/workspaces/KontaFlow-SV/menores-kf06-1`, sobre `d82a119`; sin commit. Tocan `kontaflow_sv/api.py` (docstring: el tipo sale de `tipoDte`), `kontaflow_sv/ingesta/dte_compra.py` (la comparación ítem↔`documentoRelacionado` usa el valor original sin recortar; se guarda el valor recortado; el CCF 03 queda igual) y `kontaflow_sv/tests/test_notas_v4.py` (borde de la tolerancia ±0,01/+0,02/ausente; `numeroDocumento` `None`, `""` y `"  "`; ND de versión incorrecta parte de `nd_con_importes`; prueba de comparación sin recortar). El orquestador verificó: 18 unitarias OK con el python del bench, mutación (volver a comparar recortado) detectada por la prueba nueva, y `ruff` limpio tras reformatear una línea de `dte_compra.py`. Los agentes no pudieron correr Frappe.

**Doble revisión.** `sonnet-reviewer`: aprobar; menor: el mensaje de rechazo muestra el valor recortado (`dte_compra.py:~398`). Codex Sol: sin importantes; dos bajas: ese mismo mensaje y la prueba de comparación exacta, que solo cubre el espacio del lado del ítem. Sol confirmó que la prueba falla contra el parser de `d82a119` y que el CCF 03 v3 y v4 da resultados idénticos. Pendiente: aplicar los dos menores y correr la suite completa (ver «Pendiente para la próxima sesión»).

## KF-05 · Exportación a Excel del Libro de Compras

**Plantilla vigente (2026-11-19):** la aportada por la persona responsable, [`formato-libros-contables.xlsx`](formato-libros-contables.xlsx), hoja `LibroCompras` (20 columnas, A a T, con título, MES, AÑO, NIT, NRC, fila de TOTAL y línea de firma del contador). **Sustituye a la distribución de 24 columnas de Oculus**, que solo se conserva como referencia de lógica de signos. El libro también trae las hojas `LibroVentasConstribuyente`, `LibroVentasConsumidor` y `LibroDiarioMayor`, que quedan como referencia para tareas futuras.

**Fórmula confirmada por la persona responsable:** `TOTAL COMPRAS = SUM(G:M)`, es decir, exentas (internas + internaciones + importaciones) + gravadas (internas + internaciones + importaciones) + crédito fiscal. El **anticipo a cuenta IVA percibido** (Q), la **retención a terceros** (S), la contribución especial (N a P) y las compras a sujetos excluidos (T) **no entran en el total**: son columnas aparte. Esto difiere de la fórmula de Oculus (gravadas + IVA + percibido − retenido + otros), que no se usa.

### Mapeo de columnas (tipo 03)

| Col. | Título de la plantilla | Origen en `KontaFlow DTE Compra` |
| --- | --- | --- |
| A | No. | Correlativo 1, 2, 3… según el orden de `consultar_borradores` |
| B | FECHA DE EMISION | `fecha_emision` (como fecha, con el formato de la plantilla) |
| C | N° DE DOCUMENTO | `codigo_generacion` (por defecto; ver decisiones) |
| D | NRC | `emisor_nrc` |
| E | NIT O DUI DE SUJETO EXCLUIDO | `emisor_nit` |
| F | NOMBRE DE PROVEEDOR | `emisor_nombre` |
| G / H / I | COMPRAS EXENTAS: Internas / Internaciones / Importaciones | `total_exenta` en G; H e I vacías |
| J / K / L | COMPRAS GRAVADAS: Internas / Internaciones / Importaciones | `total_gravada` en J; K y L vacías |
| M | CREDITO FISCAL | `iva` guardado en el DTE (la plantilla lo calcula como 13 %; KontaFlow no lo recalcula) |
| N / O / P | CONTRIBUCION ESPECIAL: FOVIAL / COTRANS / CESC | Tributos del DTE con código `D1` (FOVIAL) y `C8` (COTRANS), CAT-015; CESC vacío (no tiene código en el catálogo) |
| Q | ANTICIPO A CUENTA IVA PERCIBIDO | `iva_percibido` |
| R | TOTAL COMPRAS | `SUM(G:M)`, calculado con `Decimal` |
| S | RETENCION A TERCEROS | `iva_retenido` |
| T | COMPRAS A SUJETOS EXCLUIDOS | vacío (tipo 14, KF-07) |

La plantilla **no tiene columna de compras no sujetas**. Si algún borrador del período tiene `total_no_suj` mayor que cero, la exportación no lo pierde en silencio: añade bajo los totales una nota con la cantidad de documentos y el importe (decisión abierta).

### Matriz de signos (lógica de Oculus, verificada con CAT-002 de Hacienda)

| Tipo | Documento | Signo |
| --- | --- | --- |
| 03 | Comprobante de crédito fiscal | positivo |
| 05 | Nota de crédito | **negativo**: se invierten todos los importes del documento (Oculus invierte gravadas, crédito fiscal, percibido, retenido, FOVIAL/COTRANS/CESC y total; aquí se incluyen también exentas, por coherencia). Las fórmulas de la plantilla toleran negativos |
| 06 | Nota de débito | positivo |
| 14 | Factura de sujeto excluido | positivo, en la columna T. La plantilla no la incluye en `TOTAL COMPRAS` (Oculus sí resta la retención); se decide en KF-07 |

KF-05 solo exporta el tipo **03**. Una función pura aplica el signo por `tipo_dte` y falla de forma explícita ante cualquier tipo sin regla. 05, 06 y 14 se implementan en KF-06 y KF-07. `Project_Context.md` tiene 05 y 06 invertidos: 05 es nota de crédito y 06 nota de débito.

### Diferencias con Oculus que no se copian

`Decimal` en lugar de `float`; IVA guardado en lugar de recalculado; exentas llenas; fallo explícito ante tipos desconocidos en lugar de descartarlos.

### Material de apoyo añadido el 2026-11-19

- `docs/03_ccf_ejemplo.json`, `05_nota_credito.json`, `14_sujeto_excluido.json`, `04_nota_remision.json`, `evento_contingencia.json`, `evento_invalidacion.json`: ejemplos **ficticios y simplificados**. Validados contra los esquemas oficiales de `esquemas/` **no los cumplen** (entre 22 y 46 errores cada uno: faltan campos obligatorios; el de sujeto excluido usa `sujetoExcluido` donde el esquema v2 pide `receptor`). Sirven para entender la forma de cada documento, no como fixtures de parser ni como referencia de campos: manda el esquema oficial.
- `docs/FESVDGIIMH_GuiaIntegracionFacturaElectronicasSV.pdf`: lineamientos de integración de la DGII, v8.0 (2021-09). Trata la firma, los servicios de recepción y consulta y los procesos de contingencia y anulación. No cubre libros de compras. Es útil para una tarea futura: un DTE recibido puede **anularse después de su ingesta** (evento de invalidación); hay que decidir cómo se refleja en los borradores.

### Tareas

- [ ] Generar un `.xlsx` desde una copia de la plantilla (hoja `LibroCompras` únicamente), con los datos de cabecera, una fila por borrador de CCF, la fila de TOTAL y la línea de firma, conservando formato, combinaciones y anchos.
- [ ] Importes exactos (`Decimal`), mapeo y fórmula de TOTAL COMPRAS según las tablas anteriores, y signo por tipo mediante función pura.
- [ ] Mismos permisos que la vista previa más el permiso de exportación; botón de descarga en el reporte de Desk; pruebas y verificación del archivo generado.

### Fuera de alcance

Notas de crédito y débito (KF-06), sujeto excluido (KF-07), importaciones e internaciones, clasificación contable, libros de ventas y diario mayor, y la anulación de DTE ya ingestados.

## Después de la vista previa

La exportación a Excel es KF-05 (arriba) y distingue el **subtotal de CCF** (`TOTAL COMPRAS = SUM(G:M)`: exentas + gravadas + crédito fiscal, la columna R de la plantilla; distinto de `monto_total_operacion` y de `total_pagar`, y sin percibido, retenido ni contribución especial) del **total general del período**. Las notas de crédito y débito (KF-06) y el sujeto excluido (KF-07) se incorporan por tipo, con su esquema y pruebas, usando la matriz de signos de KF-05 y las demás hojas de la plantilla como referencia. La salida de KF-04 y KF-05 es una herramienta de revisión de borradores.

## Mensaje para el nuevo chat de Claude

> Lee AGENTS.md (incluida «Equipo y modelos»), CLAUDE.md, docs/CONTEXTO_ACTUAL.md y docs/ARRANQUE.md (sección «Pendiente para la próxima sesión» y las entregas «KF-06.2» y «Menores de KF-06.1»). Verifica la rama y el árbol de trabajo en `main`, en `~/.claudette/workspaces/KontaFlow-SV/vivid-delphinium` (KF-06.2 sin commit) y en `menores-kf06-1` (rama `kf-06-1-menores`, sin commit). KF-06.1 está commiteada (`60bc1d3` y `f9ec664`). Siguiente paso: aplicar los menores de la revisión, correr las mutaciones de KF-06.2 sobre `kf.localhost`, el recorrido en Desk con Playwright y pedir autorización de la persona responsable para commitear. Sin push.

### KF-05-4 · Entrega y revisión · 2026-11-30

**Entrega de Codex (Sol 6.2, medium).** Primera pasada detenida antes de editar: su sandbox monta `.git` en solo lectura y el encargo pedía `git mv`; el orquestador promovió la plantilla (`docs/formato-libros-contables.xlsx` es ahora la A:AE, en el índice) y relanzó. Archivos: `libro_compras/exportacion.py`, `plantilla_libro_compras.xlsx` (solo `LibroCompras`), `tests/test_libro_compras_exportacion.py`, `_reporte.py`, `_signos.py`, `tests/formulas_libro_compras.py` (nuevo; evaluador mínimo de las fórmulas de la plantilla) y `docs/DESARROLLO_LOCAL.md`. Reportó 112 unitarias y 20 de 20 mutaciones detectadas; su sandbox no pudo correr la suite de Frappe.

**Defecto del orquestador al verificar.** Una prueba pura nueva usaba `patch.object(frappe.local, "db", db, create=True)`: al salir borraba la conexión real y la fase de integración arrancaba sin base de datos (10 errores, 0 pruebas). Se cambió a `patch.object(frappe, "db", db)`.

**Doble revisión.** `sonnet-reviewer`: aprobar; importante: el relleno del resaltado rojo de los totales usaba solo `fgColor` (Excel lee `bgColor` en formato condicional); menores: las fórmulas no llevan valor en caché, la prueba de paridad no compara las filas 1 a 5 y el pie, y `test_total_grande_en_el_xml` mira la fila de control. Codex Sol: iteración necesaria; importante: la prueba del estado de control solo alteraba J, así que una mutación que quitara AB de la comparación sobrevivía (reproducida por Sol); menor: el borde 0,105 se comprueba con `Decimal` y no con el motor de la hoja.

**Aplicado por el orquestador:** `PatternFill` con `fgColor` y `bgColor` y su aserción; prueba `test_el_estado_compara_cada_columna_de_control` (verificada: con AB fuera de la comparación falla); nota en la guía sobre las fórmulas sin valor en caché. Suite final en verde. **Pendiente:** abrir `libro_compras_KF-05-4_prueba.xlsx` en una hoja de cálculo (estado «Cuadra», edición a mano, rojo en totales, borde de tolerancia), recorrido en Desk con Playwright y autorización de commit. Sin aplicar por no pedirlo el encargo: comparar AB y AC con la vista previa, y la prueba de paridad de las filas 1 a 5.

### KF-07 · Entrega y revisión · 2026-11-30

**Entrega de Codex (Sol 6.2, medium).** Primera pasada detenida antes de editar por una errata del encargo («total de T» en lugar de Q); corregida y relanzada. Archivos: `ingesta/dte_compra.py` (perfil del 14 v2, `_proveedor_fse`, `_resumen_fse`, `_solo_campos`), `ingesta/servicio.py`, `api.py`, `libro_compras/{consulta,signos,vista_previa,exportacion}.py`, el reporte (`.py`), los DocTypes (campos opcionales nuevos `emisor_tipo_documento`, `total_compra` y, en el ítem, `compra`), la guía y las pruebas (`tests/test_fse_v2.py` nuevo, fixture `fse_con_importes`). Reportó 12 de 12 mutaciones detectadas. El orquestador ejecutó `bench --site kf.localhost migrate` (aditivo) y la suite.

**Error del orquestador durante la verificación.** Se lanzó una segunda suite mientras la primera seguía en marcha (el vigilante buscaba el proceso con un patrón que no coincidía con `bench_helper`): 17 errores de interbloqueo y empresas desaparecidas, ajenos al código. La suite repetida sola dio el resultado limpio. Regla: **un solo proceso de suite; comprobar con `ps -eo pid,args | grep bench_helper`**.

**Doble revisión.** `sonnet-reviewer`: aprobar, solo menores. Codex Sol: iteración necesaria. Contraste del orquestador: (a) «bloqueante» de Sol, el parser acepta documentos que el esquema rechaza (`emisor.direccion={}`, `tipoModelo=null`, `pagos` inválido): **preexistente**, el parser de 03 acepta lo mismo; pasa a deuda de diseño, no a bloqueante; (b) el nuevo tope de `MAX_BYTES` para `str` en `leer_json` está fuera del encargo y cambia el contrato de 03/05/06 (ambos revisores): **revertido**; (c) un 14 con el mismo NIT como emisor y proveedor (tipo 36) pasaba la identidad (Sol): **ahora se rechaza** comparando por dígitos; (d) `totalDescu = descu + Σ montoDescu` es una inferencia (el esquema solo dice «Total de Descuentos»; Sonnet): **ahora advierte, no rechaza**; `totalCompra`, `subTotal` y `totalPagar` siguen rechazando. Un comentario suelto en el `.js` también se revirtió.

**Deudas abiertas surgidas de KF-07 (sin tarea):**
1. Validación completa contra el esquema oficial al ingerir, para todos los tipos (hoy el parser valida lo que consume; los fixtures se validan contra el esquema solo en las pruebas).
2. `compra` de cada ítem del 14 no se contrasta con cantidad × precio − descuento (el resumen sí cuadra con la suma de `compra`).
3. `numDocumento` del proveedor solo valida longitud (no DUI de 9 dígitos ni NIT de 14) y se guarda sin normalizar.
4. La vista previa y el reporte ahora muestran «Retención de renta» también para 03/05/06 (coincide con AB; no estaba en el encargo).
5. `LIMITE_FSE = 1e11` coincide con el `exclusiveMaximum` oficial del esquema (confirmado por Sol).

**Estado (2026-11-30):** commit `2c43d75`; recorrido en Desk hecho (ver «KF-07 · Recorrido en Desk»). Pendiente: abrir el XLSX en una hoja de cálculo (no hay LibreOffice en el equipo).

### KF-05-5 · Entrega y revisión · 2026-11-30

**Ejecutor:** Gemini (`gemini-4-neon-medium`, `agy -p --mode accept-edits`), tercer intento: los dos primeros se cortaron porque `agy` sin interfaz deniega los comandos que no están en la lista de permitidos y cualquier comando compuesto (`&&`, `|`, redirecciones). Campos `descu_gravada`, `descu_exenta` y `descu_no_suj`; ingesta del 03 (v3 y v4) con advertencia si un descuento supera su total; ceros en 05, 06 y 14; función pura `importes_netos` en `signos.py`, aplicada antes de `aplicar_signo` en la vista previa y la exportación; etiquetas «(netas)» en el reporte; parche `v0_kf05_5_descuentos_globales` (post_model_sync, idempotente, solo escribe los tres campos y registra los JSON que no se pueden parsear); guía actualizada. Mutaciones (a), (b) y (c) detectadas, con restauración por hash idéntico (informe del ejecutor).

**Verificación del orquestador en `kf.localhost`:** el sandbox de `agy` no alcanza MariaDB, así que el orquestador corrió `bench migrate` (los tres campos `decimal(21,2)` creados; el sitio tenía 0 DTE, el parche no tuvo nada que rellenar) y la suite completa con los esquemas: **135 unitarias y 128 de integración en verde**. `ruff check` limpio; `ruff format --check` solo marca `hooks.py`, que es preexistente y no se tocó. Se comprobó que el cambio de 100,00 a 90,00 en `test_libro_compras_vista_previa.py` corresponde a una fixture con `descuGravada` de 10,00.

**Doble revisión.** `sonnet-reviewer`: aprobar, sin bloqueantes ni importantes. Gemini low (`--mode plan`): aprobar, sin bloqueantes ni importantes. Menores (sin aplicar): (1) sin prueba de v3 con `descuExenta` o `descuNoSuj` ausentes; (2) la integración con base de datos solo usa v4; (3) el parche no regenera advertencias en borradores antiguos (así lo pide la decisión 7); (4) `importes_netos` toma como cero una clave ausente; (5) sin prueba que combine `montoDescu` por ítem con descuento global (Gemini).

**Dato de la muestra:** ninguno de los 69 CCF reales trae descuentos globales mayores que cero; los 15 con `totalDescu` son descuentos por ítem, ya incluidos en las bases. Hoy el cambio no altera ningún libro real.

**Cerrada:** commit `41a35f1` autorizado por la persona responsable el 2026-11-30 y publicado en `origin/main`.

### KF-07 · Recorrido en Desk · 2026-11-30

Orquestador, con `playwright-core` 1.65 y el Chromium en caché, `bench serve` y datos ficticios: empresas `KF Prueba A DESK` y `KF Prueba B DESK`, un usuario Accounts User limitado a A, un 14 con DUI (tipo 13, con sello), un CCF 03 con `descuGravada` de 20,00 sobre 200,00 y un 14 de la empresa B. Además, el usuario limitado ingirió desde el navegador, por `/api/method/kontaflow_sv.api.ingestar_dte_compra`, un 14 con NIT (tipo 36). Truco habitual: `is_setup_complete=1` en `frappe` y `kontaflow_sv` solo durante la prueba, devuelto a 0.

- **Ingesta por API como usuario limitado:** A → `creado`; reintento idéntico → `existente` con el mismo nombre; B → HTTP 403 `PermissionError`.
- **Vista previa (A, 2026-09):** columnas «Gravadas (netas)», «Exentas (netas)», «No sujetas (netas)» y «Compras a sujetos excluidos». CCF: gravadas 180,00 (neto de KF-05-5), IVA 23,40. 14 con DUI: sujetos excluidos 99,11 (`subTotal`), renta 9,91, gravadas, exentas e IVA en 0, NRC vacío. 14 con NIT: 50,00 y 5,00. Totales: gravadas 180,00, IVA 23,40, sujetos excluidos 149,11, renta 14,91. Sin errores de JavaScript.
- **XLSX descargado con el botón:** hoja `LibroCompras`, cabecera con empresa, SEPTIEMBRE, 2026, NIT y NRC. Filas del 14: C código, D y R vacías, E = documento del proveedor, F = nombre, G a N vacías, O = fórmula `SUM(G:N)` que queda en blanco (no incluye Q), Q = `subTotal`, S `14`, T `2`, U número de control, V sello (vacío en el que no lo trae), AB = renta, AC = `subTotal`, AE = `13` o `36`. Fila del CCF: J 180,00, N 23,40. La fila de control (Q 149,11, AB 14,91, O 203,40) coincide con lo esperado. No se pudo recalcular la fórmula de estado («Cuadra…») porque no hay LibreOffice instalado.
- **Formulario del 14:** estado Borrador, `docstatus` 0, solo lectura; proveedor en `emisor_*` (NIT 00000000000009, tipo 36), empresa en `receptor_*`; `total_compra` 50, `sub_total` 50, `retencion_renta` 5, `total_pagar` 45; gravadas, exentas, IVA y `descu_*` en 0.
- **Aislamiento:** el selector de empresas solo ofrece A; exportar B → HTTP 403; la vista previa de B → error.
- **Limpieza:** 0 empresas `KF Prueba`, 0 DTE, `is_setup_complete` en 0 para ambas apps.

**Observaciones de presentación (sin tarea):** (1) en el formulario de un 14 las etiquetas «NIT del emisor» y «NIT del receptor» muestran al proveedor y a la empresa por la normalización de KF-07; la sección se llama «Emisor (proveedor)», pero puede confundir porque en el DTE 14 el emisor es la empresa. (2) La tabla de ítems del 14 muestra «Venta gravada 0» y no la columna `compra` del ítem.

### KF-07-1 · Entrega y revisión · 2026-11-30

**Ejecutor:** Gemini (`gemini-4-neon-medium`), segundo intento: el primero se cortó al leer `grid.js` de Frappe, fuera del repo; se añadió la regla `read_file(/home/miranda/frappe-kf)`. Siete etiquetas nuevas y descripción de la sección «Proveedor y empresa»; `kontaflow_dte_compra.js` alterna `in_list_view` de `compra` y `venta_gravada` con `update_docfield_property` y `reset_grid`; `depends_on` con `parent.tipo_dte` en nueve campos del ítem; dos pruebas unitarias que leen los JSON. Frappe sin tocar (`git status` limpio en `apps/frappe`).

**Verificación del orquestador:** `bench migrate`; recorrido con Playwright y datos ficticios (usuario Accounts User): un 14 abierto por URL muestra N.º, Descripción, Cantidad, Precio unitario y «Compra a sujeto excluido» (100,24); al navegar a un 03 sin recargar, «Venta gravada» (200); al volver al 14, otra vez «Compra a sujeto excluido». El detalle de la fila del 14 solo muestra `compra` entre los importes, y el del 03 muestra ventas, IVA y tributos sin `compra`. Etiquetas nuevas en ambos tipos. Sin errores de JavaScript. Datos ficticios eliminados. Suite completa: **137 unitarias y 128 de integración en verde**; `ruff check` limpio.

**Doble revisión.** `sonnet-reviewer` y Gemini low: aprobar, con los mismos dos puntos. (1) Si el usuario personalizó las columnas de la cuadrícula (`GridView`), Frappe usa su selección y el script no la cambia; el `depends_on` sigue ocultando el valor que no aplica. **Documentado en la guía, sin cambio de código.** (2) Doble redibujado por `update_docfield_property` y `reset_grid` en cada `refresh`. **No se aplica** la optimización de redibujar solo si cambia el tipo: Frappe crea copias de los campos por documento (`get_docfields(doctype, docname)`), así que pasar de un 14 a otro 14 sin redibujar podría volver a mostrar «Venta gravada»; el costo es bajo en un formulario de solo lectura. Gemini (3), cuadrícula sin `grid_rows` al abrir por URL: descartado por el recorrido.

**Observación (sin tarea):** los campos `Currency` no indican moneda y el sitio de desarrollo tiene INR por defecto (no pasó por el asistente), por eso los importes de los ítems se ven con `₹`. Anotado en la guía.

**Cerrada:** commit `5cfe791` autorizado por la persona responsable el 2026-11-30.

### KF-07-2 · Entrega y revisión · 2026-11-30

**Ejecutor:** Gemini (`gemini-4-neon-medium`). `_advertencias_fse` en `dte_compra.py`, llamada solo en la rama del 14 después de `_resumen_fse`: (1) por cada ítem, advertencia si `abs(compra − (cantidad × precioUni − montoDescu)) > 0,01` con `Decimal` exacto; (2) advertencia si `receptor.numDocumento` no tiene formato de DUI (`#########` o `########-#`) o de NIT (`##############` o `####-######-###-#`), solo dígitos ASCII; el valor se guarda tal como viene. Orden: `totalDescu`, ítems, documento. 03, 05 y 06 sin cambios. Mutaciones detectadas: tolerancia invertida, DUI de 8 dígitos y `\d` en lugar de `[0-9]` (informe del ejecutor, con restauración por hash).

**Doble revisión.** `sonnet-reviewer` y Gemini low: aprobar. Hallazgo común (menor): `replace("-", …)` aceptaba guiones en cualquier posición (`-012345678`, `01234-5678`, `--06141234567890-`). **Iteración 2:** patrones anclados con `re.fullmatch` y `[0-9]`, comentario de por qué no se usa `digitos()` y pruebas de guiones mal colocados, 10 y 15 dígitos y dígitos de ancho completo. La iteración la verificó el orquestador contra el diff, sin repetir la doble revisión. Suite completa: **142 unitarias y 128 de integración en verde**; `ruff check` limpio.

**Nota de entorno:** Gemini lanzó `bench` mediante `python3 -c` con `subprocess` y así alcanzó MariaDB, que su sandbox no alcanza directamente: con `command(python3)` permitido tiene acceso completo y puede correr suites. Se le exige comprobar antes que no haya otra en marcha (`bench_helper`).

**Cerrada:** commit `24ad35c` autorizado por la persona responsable el 2026-11-30 y publicado en `origin/main`.

### KF-03-1 · Entrega y revisión · 2026-11-30

**Ejecutor:** Gemini (`gemini-4-neon-medium`). Función pura `_desenvolver` en `parsear_dte_compra`, tras `leer_json`: si la raíz no trae `identificacion` y sí `dteJson` objeto, se procesa el DTE interior con las reglas de siempre (03, 05, 06 y 14); `dteJson` no objeto y raíz con `identificacion` y `dteJson` se rechazan; un solo nivel de sobre. Sello: primero el del interior (`_leer_sello`), con respaldo en la raíz del sobre (sin mirar subobjetos). Advertencia «El DTE venía dentro de un sobre dteJson; se procesó el documento interior.» al final. `servicio.py` sin cambios: `dte_original` es el texto recibido con el sobre y `dte_sha256` su hash; el mismo DTE con y sin sobre es conflicto (documentado). Parche KF-05-5 cubierto con un 03 con sobre. La prueba de `test_dte_compra_parser_v4.py` que esperaba el rechazo del sobre se sustituyó por un sobre desconocido y un doble sobre. Mutaciones (a) sello del sobre antes que el interior y (b) raíz ambigua aceptada: detectadas (informe del ejecutor).

**Verificación del orquestador:** suite completa **150 unitarias y 129 de integración en verde**; `ruff check` limpio. **Muestra real: el parser acepta los 69 CCF v3** (antes 68); el del sobre sale como 03 v3 con sello, un ítem y la advertencia de trazabilidad.

**Doble revisión.** `sonnet-reviewer` y Gemini low: aprobar, sin bloqueantes ni importantes. Hallazgo común (menor): faltaban pruebas de `{"dteJson": {}}` y de sello no textual o vacío en la raíz del sobre. **Añadidas por el orquestador** (2 pruebas; módulo 9 de 9 en verde; la de sello se comprobó con una mutación de `_leer_sello` que la hace fallar, restaurada con hash idéntico).

**Cerrada:** commit `4c74361` autorizado por la persona responsable el 2026-11-30 y publicado en `origin/main`.

### KF-07 · Deuda 1: validación contra el esquema oficial · 2026-11-30

Análisis del orquestador con los 69 CCF reales de la muestra (todos v3):

- **El parser actual acepta 68 de 69.** El rechazado es el único que viene envuelto en `dteJson` (ver KF-03-1). KontaFlow no valida contra el esquema completo al ingerir; valida y cuadra lo que consume el libro.
- **Contra la copia pública de `fe-ccf-v3`, los 68 fallan.** Con decimales exactos (`parse_float=Decimal`) los fallos de `multipleOf` desaparecen (eran artefacto de `float`). Quedan: (1) **municipio** (64 receptores, 63 emisores): el esquema v3 ata cada departamento (`allOf/then`) a los códigos anteriores a la reforma territorial de 2024, y los documentos usan los 44 municipios nuevos del CAT-013 vigente (por ejemplo 05/26 «LA LIBERTAD ESTE», 04/36 «CHALATENANGO SUR»); el esquema v4 ya no impone ese patrón; (2) **propiedades extra en la raíz** (68): `selloRecibido`, `firmaElectronica`, `responseMH`… del sobre de transmisión; (3) sueltos: `tipoContingencia` = 0 en transmisión normal (2) y `receptor.correo` nulo (1). Ninguno afecta al Libro de Compras.
- Informe con dos CCF resaltados entregado a la persona responsable en `~/Descargas/KF-07-deuda1/` (datos reales; no versionado).
- **Cerrada el 2026-11-30 por decisión de la persona responsable:** no se valida contra el esquema completo al ingerir; validarlo rechazaría o llenaría de advertencias los documentos de emisores con sistemas antiguos, que hay que seguir aceptando. El parser sigue validando y cuadrando lo que consume el libro, y los fixtures se validan contra el esquema en las pruebas.

