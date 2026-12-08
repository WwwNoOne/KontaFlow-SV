# KF-M1 · Menores pendientes de KF-08

Encargo para el ejecutor (Gemini, `gemini-4-neon-medium`, vía `agy`). Lo invoca el orquestador. Entrega el informe en tu respuesta final, sin editar el tablero.

**Rol:** ejecutor. No decides arquitectura: si algo no encaja, detente y consulta.

> **Estado: iteraciones 1 y 2 entregadas, con doble revisión aprobada y verificadas (2026-12-08); pendiente de commit.** Dictamen en «KF-M1 · Entrega y revisión» del tablero. Fase 0 del «Plan hacia la próxima demo» del [tablero](../ARRANQUE.md). Toca archivos de KF-21.2, así que empieza cuando esa tarea esté integrada.

## Contexto

Las entregas de KF-08.1 a KF-08.7 se aprobaron con menores pendientes. Están anotados en la sección «Pendientes» de cada entrega del tablero y en la lista KF-M1 del «Plan de entregas al auditor».

Este encargo cierra los que no dependen del auditor. Los que sí dependen de él quedan fuera:
- las opciones de «Tipo de contribuyente»;
- los términos pendientes del glosario.

Lee primero [AGENTS.md](../../AGENTS.md) y las secciones «KF-08.1 · Entrega y revisión», «KF-08.2 …», «KF-08.3 …», «KF-08.5b …», «KF-08.5c …» y «KF-08.7 …» del tablero.

## Dónde trabajar

En la carpeta de `main`. Anota `git status --short` antes de editar. **No hagas `git merge`, `checkout`, `stash`, commit ni push.**

## Decisiones ya tomadas (no las reabras)

1. **Catálogos de Hacienda (KF-08.1):**
   - **Pruebas que faltan:** actualización de `departamento`, `seccion` y `notas` (hoy solo se prueban `descripcion` y `activo`); que los hooks de sincronización estén registrados en `hooks.py`; y permisos de escritura y borrado del DocType por rol, no solo con `has_permission`.
   - **Limpieza:** quitar la aserción redundante `assertGreaterEqual(…, 5)` de `test_recuentos_esperados`.
   - **Sin cambio de comportamiento:** la sincronización sigue reactivando los códigos que estén en el JSON, porque el JSON es la fuente de verdad. Basta con una línea en el docstring que lo diga.
2. **Campos fiscales (KF-08.2):** una prueba de que la sección «Datos fiscales SV» de Company, Supplier y Customer contiene **solo** los campos `kf_` esperados, sin campos estándar absorbidos.
3. **Importador de catálogo (KF-08.3 y la nota de KF-08.5b):**
   - **Mensajes de archivo ilegible:** los errores de `xlrd` y `openpyxl` dejan de mostrarse tal cual. El usuario ve un mensaje en «usted», por ejemplo «No se pudo leer el archivo: verifique que sea un Excel (.xls o .xlsx) válido y que no esté protegido», y el detalle técnico va al registro con `frappe.log_error`.
   - **Pruebas que faltan:**
     - un fallo a mitad de `create_charts` (simulado con `patch`): el catálogo anterior queda intacto **y la marca `kf_catalogo_importado_en` no se fija**;
     - JSON inválido en `mapa_clases` y en `excluir_clases` por la API, con su mensaje.
4. **Cuenta de IVA crédito (KF-08.7):** una prueba unitaria propia del aviso de grupo «IVA crédito fiscal», para el caso en que ya existe un grupo con ese nombre.
5. **Diálogo «Nueva empresa» (deuda de KF-08.5c):**
   - El JS deja de repetir los catálogos de los campos fiscales (`CAT-022`, `CAT-019`, `CAT-012` y `CAT-013`, la derivación del departamento y las opciones de «Tipo de contribuyente»).
   - Añade en `api.py` un método de solo lectura `definicion_campos_fiscales()` que los devuelva desde `campos_fiscales.py` (tipo, opciones, catálogo y filtro de cada campo). El diálogo se arma con esa respuesta.
   - Pruebas unitarias del método. El diálogo debe seguir creando la empresa igual que antes.
6. **Fuera de este encargo:**
   - concurrencia de KF-08.7 (ERPNext ya rechaza el código duplicado sin corromper datos);
   - crear cuentas que falten además del IVA crédito;
   - la herencia del marcador bajo grupos deshabilitados de KF-08.6;
   - todo lo que espera al auditor.

## Pruebas

- Las nuevas de cada decisión, que **fallen si se rompe la regla**. En el informe, indica qué mutación las haría fallar.
- `ruff check` y `ruff format --check` solo sobre los `.py` que toques; `node --check` al JS. No formatees `hooks.py`.
- Tu sandbox no alcanza MariaDB: corre las unitarias con `/home/miranda/frappe-kf/kf-bench/env/bin/python -m unittest`. Las de integración las escribes y las corre el orquestador.

## Verificación del orquestador

Integración, suite completa y el diálogo «Nueva empresa» en el navegador, que debe crear una empresa ficticia con los mismos campos y filtros que antes.

## Informe de entrega

- Archivos tocados.
- Resumen por decisión (1 a 5) con la mutación que detecta cada prueba nueva.
- Salida de pruebas, `ruff` y `node --check`.
- `git status --short` final.
- Dudas.

## Iteración 2 (hecha el 2026-12-08)

La iteración 1 está en el árbol de trabajo, sin commitear (14 archivos). Sonnet y Gemini low la **aprueban** con menores. Unitarias: 87 OK. Integración en `kf.localhost`: `test_catalogos_sincronizacion` (6), `test_campos_fiscales_integracion` (8) y `test_pagina_alta_empresa_integracion` (4) OK; **`test_catalogo_cuentas_integracion` falla 1 de 9**.

Corregir:
1. **Prueba que falla:** `test_fallo_a_mitad_de_create_charts_mantiene_catalogo_y_no_fija_marca` hace `assertFalse(frappe.local.flags.get("ignore_root_company_validation"))`, pero la bandera ya valía `True` antes de la llamada: `servicio.py` la restaura bien a su valor previo. La prueba debe guardar el valor de las banderas antes de llamar y comparar contra él. El `patch` de `create_charts` debe usar un `side_effect` que **active** `ignore_update_nsm` e `ignore_root_company_validation` y luego lance el error, para que la prueba falle de verdad si se quita la restauración (Sonnet, menor 4).
2. **Doble clic en «Nueva empresa»** (los dos revisores): `abrir_dialogo_nueva_empresa` ahora es asíncrona. Guardar la promesa en curso de `obtener_campos_fiscales` o usar una guarda de reentrada, para que no se abran dos diálogos.
3. **Si falla la carga de la definición:** el `catch` aborta en silencio. Mostrar «No se pudo cargar el formulario de la empresa. Intente de nuevo.»
4. Opcional: en la prueba de permisos por rol de `test_catalogos_sincronizacion`, comprobar además `frappe.has_permission(..., "write")`, para que un `PermissionError` por otra causa no la haga pasar.

Después: unitarias, integración de los cuatro módulos, suite completa, el diálogo «Nueva empresa» en el navegador (crear y borrar una empresa ficticia) y pedir autorización de commit.
