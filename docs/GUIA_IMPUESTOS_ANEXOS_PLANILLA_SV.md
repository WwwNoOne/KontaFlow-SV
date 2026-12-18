# Guía Integral de Declaraciones Tributarias, Anexos CSV, Planilla Única y Proceso Contable en El Salvador

> **Alcance:** Esta guía reúne la teoría legal, la configuración técnica de archivos `.CSV` (celda por celda, formatos y validaciones), el paso a paso en los portales oficiales y el registro contable (partidas de diario) para el cumplimiento mensual y anual en El Salvador, actualizada con los lineamientos de la Dirección General de Impuestos Internos (DGII) y la Superintendencia del Sistema Financiero (SSF) vigentes al ejercicio 2026.

---

## Tabla de Contenidos

1. [Calendario y Marco General de Obligaciones](#1-calendario-y-marco-general-de-obligaciones)
2. [Configuración Previa del Equipo y Reglas de Oro para Archivos CSV](#2-configuración-previa-del-equipo-y-reglas-de-oro-para-archivos-csv)
3. [Declaración de IVA (Formulario F-07 v14) y sus Anexos CSV](#3-declaración-de-iva-formulario-f-07-v14-y-sus-anexos-csv)
4. [Pago a Cuenta, Retenciones de Renta (F-14 v15/v17) y Renta Anual (F-11 v19/v20)](#4-pago-a-cuenta-retenciones-de-renta-f-14-v15v17-y-renta-anual-f-11-v19v20)
5. [Planilla Única de Seguridad Social y Previsional (ISSS, AFP e INCAF - SPU)](#5-planilla-única-de-seguridad-social-y-previsional-isss-afp-e-incaf---spu)
6. [Proceso Contable Paso a Paso (Partidas de Diario)](#6-proceso-contable-paso-a-paso-partidas-de-diario)
7. [Solución de Errores Comunes en la Carga de Archivos](#7-solución-de-errores-comunes-en-la-carga-de-archivos)

---

## 1. Calendario y Marco General de Obligaciones

En El Salvador, las empresas y contribuyentes inscritos deben cumplir mensualmente con tres grandes bloques de obligaciones:

| Obligación | Formulario / Plataforma | Plazo Legal de Presentación y Pago |
| :--- | :--- | :--- |
| **IVA (Impuesto a la Transferencia de Bienes Muebles y a la Prestación de Servicios)** | **F-07 v14** (Portal DGII en Línea) | Primeros **10 días hábiles** del mes siguiente al período declarado. |
| **Pago a Cuenta y Retenciones de ISR** | **F-14 v17** (Portal DGII en Línea) | Primeros **10 días hábiles** del mes siguiente al período declarado. |
| **Planilla Única (ISSS, AFP, INCAF)** | **SPU** (Sistema de Planilla Única - SSF/ISSS/AFP) | Último día hábil del mes siguiente (ISSS/AFP: generalmente hasta el último día hábil del mes posterior; se recomienda presentar en los primeros 10 días). |
| **Informe Anual de Retenciones** | **F-910** (Portal DGII en Línea) | A más tardar el **31 de enero** de cada año. |
| **Declaración Anual de Renta (ISR)** | **F-11 v19 / v20** (Portal DGII en Línea) | A más tardar el **30 de abril** de cada año. |

---

## 2. Configuración Previa del Equipo y Reglas de Oro para Archivos CSV

Antes de armar cualquier anexo en Excel, es obligatorio configurar Windows y respetar las reglas de formato exigidas por el Ministerio de Hacienda (DGII) y la SSF.

### 2.1. Configuración del Separador de Listas en Windows (DGII: Punto y Coma `;`)
Los anexos de la DGII (F-07 y F-14) requieren que el archivo `.CSV` utilice **punto y coma (`;`)** como separador de columnas.
1. Abrir el **Panel de Control** $\rightarrow$ **Reloj y región** $\rightarrow$ **Cambiar formatos de fecha, hora o número**.
2. En la pestaña *Formatos*, verificar que el formato sea **Español (El Salvador)** y hacer clic en **Configuración adicional...**
3. En la pestaña **Números**:
   - **Símbolo decimal:** `.` (punto)
   - **Símbolo de separación de miles:** `,` (coma)
   - **Separador de listas:** `;` (punto y coma)
4. Hacer clic en **Aceptar** en ambas ventanas.

*(Nota: Para el Sistema de Planilla Única SPU de ISSS/AFP, el portal acepta archivos CSV UTF-8 separados por coma `,` o punto y coma `;` según la configuración del equipo).*

### 2.2. Reglas de Oro para Celdas, Fuente y Guardado
- **Tipo de letra (Fuente):** Al exportar a `.CSV` (archivo de texto plano), el tipo de letra (Calibri, Arial, etc.), colores, bordes y negritas **se eliminan automáticamente**. Lo que sí es estrictamente obligatorio es el **Formato de Celda** y el uso de **MAYÚSCULAS** en nombres, razones sociales, series y códigos alfanuméricos.
- **Formato de Celda:** Antes de digitar o pegar datos en Excel, seleccionar toda la hoja, clic derecho $\rightarrow$ **Formato de celdas...** $\rightarrow$ Categoría **Texto**. Esto evita que Excel elimine ceros a la izquierda (en NIT, DUI o códigos `01`, `03`) o convierta números largos a notación científica (`1.23E+13`).
- **Sin encabezados ni celdas combinadas:** El archivo `.CSV` final **NO debe llevar fila de títulos/encabezados** (empieza directamente en la fila 1 con el primer registro) ni celdas combinadas.
- **Sin guiones ni plecas:** NIT (14 dígitos), DUI (9 dígitos), Códigos de Generación y Números de Control DTE deben ir **sin guiones**.
- **Montos numéricos:** Usar punto decimal con máximo 2 decimales (ejemplo: `1500.00`), sin signo de dólar (`$`) y sin comas de miles. Si no hay valor, colocar `0.00` (nunca dejar celdas de montos vacías).
- **Nombre del archivo:** Máximo **25 caracteres**, sin tildes ni caracteres especiales. Guardar como **CSV (delimitado por comas) (*.csv)**.
- **Advertencia crítica:** Una vez guardado el `.CSV`, **no volver a abrirlo directamente en Excel** para editarlo (Excel reinterpretará fechas y ceros). Si necesita revisar o corregir, ábralo con el **Bloc de notas** o **Notepad++**.

---

## 3. Declaración de IVA (Formulario F-07 v14) y sus Anexos CSV

### 3.1. Teoría Básica del IVA
- **Tasa general:** $13\%$ sobre la transferencia de bienes muebles y prestación de servicios.
- **Tasa cero ($0\%$):** Exportaciones de bienes y servicios, y ventas a Zonas Francas o DPA.
- **Mecánica de liquidación:**
  $$\text{IVA a Pagar (o Remanente)} = \text{Débito Fiscal (Ventas)} - \text{Crédito Fiscal (Compras)} - \text{Remanente Anterior} - \text{Retenciones/Percepciones a Favor}$$
- **Facturación Electrónica (DTE):** En los anexos, los documentos electrónicos se identifican con **Clase de Documento = `4`**. Para DTE emitidos a partir de noviembre 2022:
  - Donde pida **Número de Resolución**: colocar el **Número de Control del DTE** sin guiones.
  - Donde pida **Serie de Documento**: colocar el **Sello de Recepción** del DTE (40 caracteres).
  - Donde pida **Número de Documento**: colocar el **Código de Generación** del DTE sin guiones (32 caracteres).

---

### 3.2. Anexo 1: Detalle de Ventas a Contribuyentes (CCF, NC, ND)
*Registra documentos emitidos a otros contribuyentes inscritos en IVA (no incluir anulados ni extraviados).*

| Columna | Dato a Ingresar | Longitud Máx. | Reglas y Códigos Permitidos |
| :---: | :--- | :---: | :--- |
| **A** | Fecha de Emisión | 10 | Formato `DD/MM/AAAA`. Debe coincidir con el mes/año declarado. |
| **B** | Clase de Documento | 1 | `1`: Impreso/Tiquete, `2`: Formulario Único, `4`: DTE. |
| **C** | Tipo de Documento | 2 | `03`: CCF, `05`: Nota de Crédito, `06`: Nota de Débito. |
| **D** | Número de Resolución | 100 | Resolución autorizada (sin guiones). Si es DTE: **Número de Control** sin guiones. |
| **E** | Número de Serie | 100 | Serie autorizada (MAYÚSCULAS). Si es DTE: **Sello de Recepción**. |
| **F** | Número de Documento | 100 | Correlativo. Si es DTE: **Código de Generación** sin guiones. |
| **G** | Número de Control Interno | 100 | Control interno (en Clase `2` igual a Col. F). **Si es DTE: dejar en blanco**. |
| **H** | NIT o NRC del Cliente | 14 | Sin guiones/pleca. Si es Persona Natural y llena Col. Q (DUI), dejar **vacío**. |
| **I** | Nombre o Razón Social | Sin límite | Nombre completo o Razón Social del cliente (MAYÚSCULAS). |
| **J** | Ventas Exentas | 10 | Decimal (`0.00` si no aplica). Sin negativos. |
| **K** | Ventas No Sujetas | 10 | Decimal (`0.00` si no aplica). Sin negativos. |
| **L** | Ventas Gravadas Locales | 10 | Valor neto (sin IVA). Decimal (`0.00` si no aplica). |
| **M** | Débito Fiscal | 10 | $13\%$ de la Columna L. Decimal. |
| **N** | Ventas a Cta. Terceros No Dom. | 10 | Decimal (`0.00` si no aplica). |
| **O** | Débito Fiscal Terceros | 10 | $13\%$ de la Columna N (`0.00` si no aplica). |
| **P** | Total Ventas | 10 | Suma de J + K + L + N. Decimal. |
| **Q** | DUI del Cliente | 9 | Sin guiones. Solo Personas Naturales. Si se llena, Col. H debe quedar **vacía**. |
| **R** | Tipo de Operación (Renta) | 2 | *(Desde Ene 2025)* `1`: Gravada, `2`: No Gravada/Exenta, `3`: Excluido, `4`: Mixta, `12`: Sujetos a retención F14/F910, `13`: Art. 6 LISR. |
| **S** | Tipo de Ingreso (Renta) | 2 | *(Desde Ene 2025)* `1`: Profesiones, `2`: Servicios, `3`: Comercio, `4`: Industria, `5`: Agropecuaria, `6`: Dividendos, `7`: Exp. Bienes, `8`: Serv. Ext., `9`: Exp. Serv., `10`: Otras, `12`/`13`. |
| **T** | Número de Anexo | 1 | Colocar siempre **`1`**. |

---

### 3.3. Anexo 2: Detalle de Ventas a Consumidor Final (Facturas, Tiquetes, Exportaciones)
*Para DTE, los documentos se agrupan por día colocando `N/A` en D, E, F, G y el primer/último Código de Generación del día en H e I.*

| Columna | Dato a Ingresar | Longitud Máx. | Reglas y Códigos Permitidos |
| :---: | :--- | :---: | :--- |
| **A** | Fecha de Emisión | 10 | `DD/MM/AAAA`. |
| **B** | Clase de Documento | 1 | `1`: Impreso/Tiquete, `2`: Formulario Único, `4`: DTE. |
| **C** | Tipo de Documento | 2 | `01`: Factura, `02`: Factura Simplificada, `10`: Tiquete, `11`: Factura Exportación. |
| **D** | Número de Resolución | 100 | Resolución (MAYÚSCULAS). **Si es DTE: colocar `N/A`**. |
| **E** | Serie de Documento | 100 | Serie (MAYÚSCULAS). **Si es DTE: colocar `N/A`**. |
| **F** | Control Interno (Del) | 100 | Inicio de rango. En Clase `1` igual a H. **Si es DTE: colocar `N/A`**. |
| **G** | Control Interno (Al) | 100 | Fin de rango. En Clase `1` igual a I. **Si es DTE: colocar `N/A`**. |
| **H** | Número de Documento (Del) | 100 | Primer correlativo del día. Si es DTE: **Código de Generación del primer DTE del día**. |
| **I** | Número de Documento (Al) | 100 | Último correlativo del día. Si es DTE: **Código de Generación del último DTE del día**. |
| **J** | N° Máquina Registradora | 14 | Solo si usa tiquetes. **Si no aplica o es DTE: dejar en blanco**. |
| **K** | Ventas Exentas | 10 | Decimal (`0.00`). |
| **L** | Ventas Exentas No Sujetas a Prop. | 10 | Decimal (`0.00`). |
| **M** | Ventas No Sujetas | 10 | Decimal (`0.00`). |
| **N** | Ventas Gravadas Locales | 10 | **CON IVA INCLUIDO**. Decimal (`0.00`). |
| **O** | Exportaciones Área C.A. | 10 | Guatemala, Honduras, Nicaragua, Costa Rica. Decimal (`0.00`). |
| **P** | Exportaciones Fuera de C.A. | 10 | Resto del mundo. Decimal (`0.00`). |
| **Q** | Exportaciones de Servicios | 10 | Decimal (`0.00`). |
| **R** | Ventas a Zonas Francas / DPA | 10 | Tasa cero. Decimal (`0.00`). |
| **S** | Ventas a Cta. Terceros No Dom. | 10 | Decimal (`0.00`). |
| **T** | Total Ventas | 10 | Suma de K a S. |
| **U** | Tipo de Operación (Renta) | 2 | *(Desde Ene 2025)* Mismos códigos que Anexo 1 (Col. R). |
| **V** | Tipo de Ingreso (Renta) | 2 | *(Desde Ene 2025)* Mismos códigos que Anexo 1 (Col. S). |
| **W** | Número de Anexo | 1 | Colocar siempre **`2`**. |

---

### 3.4. Anexo 3: Detalle de Compras a Contribuyentes (y Clasificación de Costos/Gastos)
*Permite ingresar documentos hasta de 3 períodos anteriores (Art. 63 Ley de IVA). Desde febrero 2024 incluye las columnas Q, R, S y T para vincularse con la Renta Anual.*

| Columna | Dato a Ingresar | Longitud Máx. | Reglas y Códigos Permitidos |
| :---: | :--- | :---: | :--- |
| **A** | Fecha de Emisión | 10 | `DD/MM/AAAA` (mes actual o hasta 3 meses atrás). |
| **B** | Clase de Documento | 1 | `1`: Impreso, `2`: Form. Único, `3`: Otros (para tipos 12 y 13), `4`: DTE. |
| **C** | Tipo de Documento | 2 | `03`: CCF, `05`: NC, `06`: ND, `11`: Fact. Exp. (Zonas Francas), `12`: Declaración Mercancías, `13`: Mandamiento Ingreso. |
| **D** | Número de Documento | 100 | Correlativo del proveedor. Si es DTE: **Código de Generación** sin guiones. |
| **E** | NIT o NRC del Proveedor | 14 | Sin guiones. Para tipos `12` y `13` (DGT): `06140108140066`. Vacío si usa Col. P (DUI). |
| **F** | Nombre del Proveedor | Sin límite | Razón Social o Nombre (MAYÚSCULAS). |
| **G** | Compras Internas Exentas/No Suj. | 10 | Decimal (`0.00`). |
| **H** | Internaciones Exentas/No Suj. | 10 | Decimal (`0.00`). |
| **I** | Importaciones Exentas/No Suj. | 10 | Decimal (`0.00`). |
| **J** | Compras Internas Gravadas | 10 | Valor neto sin IVA. Decimal (`0.00`). |
| **K** | Internaciones Gravadas Bienes | 10 | Decimal (`0.00`). |
| **L** | Importaciones Gravadas Bienes | 10 | Decimal (`0.00`). |
| **M** | Importaciones Gravadas Servicios | 10 | Decimal (`0.00`). |
| **N** | Crédito Fiscal | 10 | $13\%$ de la suma de J + K + L + M. Decimal. |
| **O** | Total de Compras | 10 | Suma de G a M (sumando ND y restando NC). |
| **P** | DUI del Proveedor | 9 | Sin guiones (solo Personas Naturales). Si se llena, Col. E queda **vacía**. |
| **Q** | Tipo de Operación (Renta) | 1 | `1`: Gravada, `2`: No Gravada, `3`: Excluido, `4`: Mixta, `8`: En más de 1 anexo, `9`: No deducible/Inst. Públicas. |
| **R** | Clasificación (Renta) | 1 | `1`: Costo, `2`: Gasto, `8`: En más de 1 anexo, `9`: No deducible. |
| **S** | Sector (Renta) | 1 | `1`: Industria, `2`: Comercio, `3`: Agropecuaria, `4`: Servicios/Profesiones, `8`/`9`. |
| **T** | Tipo de Costo / Gasto | 1 | `1`: Gastos Venta, `2`: Gastos Admón., `3`: Gastos Financieros, `4`: Costo Importaciones, `5`: Costo Interno, `6`: CIF (solo Industria), `7`: Mano de Obra (solo Industria), `8`/`9`. |
| **U** | Número de Anexo | 1 | Colocar siempre **`3`**. |

---

### 3.5. Anexo 5: Compras a Sujetos Excluidos (Casilla 66)
*Para compras respaldadas con Factura de Sujeto Excluido (FSE - Art. 119 Código Tributario).*

| Columna | Dato a Ingresar | Longitud | Reglas y Códigos |
| :---: | :--- | :---: | :--- |
| **A** | Tipo de Documento ID | 1 | `1`: NIT, `2`: DUI, `3`: Otro documento. |
| **B** | Número de NIT/DUI/Otro | 14 | Sin guiones (14 NIT, 9 DUI). |
| **C** | Nombre del Sujeto Excluido | Sin límite | MAYÚSCULAS. |
| **D** | Fecha de Emisión | 10 | `DD/MM/AAAA`. |
| **E** | Serie del Documento | 100 | Serie autorizada o **Sello de Recepción** si es DTE. |
| **F** | Número de Documento | 100 | Correlativo o **Código de Generación** sin guiones si es DTE. |
| **G** | Monto de la Operación | 10 | Decimal (`1500.00`). |
| **H** | Monto Retención IVA 13% | 10 | $13\%$ si aplica, si no `0.00`. |
| **I, J, K, L** | Clasificación Renta | 1 c/u | Mismos códigos que Anexo 3 (I: Tipo Op., J: Clasificación, K: Sector, L: Tipo Costo/Gasto). |
| **M** | Número de Anexo | 1 | Colocar siempre **`5`**. |

### 3.6. Otros Anexos Frecuentes del F-07 v14
- **Anexo 6 (Casilla 161):** Anticipo a Cuenta IVA 2% efectuada al declarante (tarjetas de crédito/débito).
- **Anexo 7 (Casilla 162):** Retención IVA 1% efectuada al declarante (por Grandes Contribuyentes).
- **Anexo 8 (Casilla 163):** Percepción IVA 1% efectuada al declarante.
- **Anexo 9 (Casilla 169) / Anexo 10 (Casilla 170) / Anexo 12 (Casilla 172):** Percepciones y Retenciones efectuadas **por** el declarante (si es Gran Contribuyente o retiene a no domiciliados).
- **Anexo de Documentos Anulados y Extraviados:** Los documentos emitidos se generan en la pestaña *Automáticos*; solo se sube CSV para **Anulados (`A`)**, **Extraviados (`X`)** o **DTE Invalidados (`D`)** (Columnas A a J).

---

## 4. Pago a Cuenta, Retenciones de Renta (F-14 v15/v17) y Renta Anual (F-11 v19/v20)

### 4.1. Teoría del Pago a Cuenta y Retenciones de ISR
1. **Anticipo a Cuenta (Pago a Cuenta):** Porcentaje mensual sobre los ingresos brutos del período (generalmente **$1.75\%$** para personas jurídicas y naturales con actividad empresarial; $0.3\%$ para gasolineras, etc.). Es un abono anticipado al Impuesto sobre la Renta anual.
2. **Retenciones de ISR:**
   - **Servicios Profesionales / Sin dependencia laboral (Código `11`):** **$10\%$** sobre el monto devengado.
   - **Asalariados permanentes (Código `01` con retención / Código `60` sin retención):** Según tabla mensual vigente del Ministerio de Hacienda (Decreto Ejecutivo N.º 10 de 2025).

#### Tabla Mensual de Retención de ISR para Asalariados (Vigente 2025-2026)
La base imponible es: $\text{Salario Gravado} = \text{Salario Bruto} - \text{ISSS Laboral} - \text{AFP Laboral}$.

| Tramo | Desde | Hasta | % a Aplicar | Sobre el Exceso de | Cuota Fija |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **I** | $\$0.01$ | $\$550.00$ | **Exento** | — | — |
| **II** | $\$550.01$ | $\$895.24$ | $10\%$ | $\$550.00$ | $\$17.67$ |
| **III** | $\$895.25$ | $\$2,038.10$ | $20\%$ | $\$895.24$ | $\$60.00$ |
| **IV** | $\$2,038.11$ | En adelante | $30\%$ | $\$2,038.10$ | $\$288.57$ |

---

### 4.2. Estructura del Archivo CSV del Anexo F-14 (Retenciones de Renta)
*Formato de celdas: Texto. Separador: Punto y coma (`;`). Sin encabezados.*

| Columna | Dato a Ingresar | Longitud Máx. | Reglas y Validaciones |
| :---: | :--- | :---: | :--- |
| **A** | Domiciliado | 1 | `1`: Domiciliado, `2`: No Domiciliado. |
| **B** | Código de País | 4 | `9300` para El Salvador. (Paraísos fiscales: retención obligatoria $25\%$). |
| **C** | Apellidos, Nombres o Razón Social | 100 | **MAYÚSCULAS**, sin comillas. Orden: Apellidos, Nombres. |
| **D** | NIT / NIF | 14 | Sin guiones. Si es Persona Natural domiciliada y llena Col. E (DUI), dejar **vacío**. |
| **E** | DUI | 9 | Sin guiones. Opcional para Personas Naturales (si se llena, Col. D queda **vacía**). |
| **F** | Código de Ingreso | 2 | Ej.: `01` (Salarios con retención), `11` (Servicios sin dependencia), `60` (Salarios sin retención), `73` (Quincena 25). |
| **G** | Monto Devengado | 12 | Salario/honorario bruto (sin aguinaldos ni bonos). Decimal (`1500.00`). |
| **H** | Bonificaciones y Gratificaciones | 12 | Decimal (`0.00` si no aplica). |
| **I** | Impuesto Retenido | 12 | Monto de ISR retenido según ley/tabla. Decimal (`0.00` si no aplica). |
| **J** | Aguinaldo Exento | 6 | Decimal (`0.00`). |
| **K** | Aguinaldo Gravado | 12 | Decimal (`0.00`). |
| **L** | AFP | 6 | Cuota laboral ($7.25\%$). Respetar tope legal mensual. |
| **M** | ISSS | 5 | Cuota laboral ($3\%$). **Tope máximo: `30.00`**. |
| **N** | INPEP | 5 | Máximo $7.5\%$ (`0.00` si no aplica). |
| **O** | IPSFA | 5 | Máximo $9.5\%$ (`0.00` si no aplica). |
| **P** | CEFAFA | 5 | Máximo $5\%$ (`0.00` si no aplica). |
| **Q** | Bienestar Magisterial | 5 | Máximo $3.58\%$ (`0.00` si no aplica). |
| **R** | ISSS IVM | 5 | Máximo $7.5\%$ (`0.00` si no aplica). |
| **S** | Tipo de Operación (Renta) | 1 | *(Desde Feb 2024)* `1`: Gravada, `2`: No Gravada, `3`: Excluido. |
| **T** | Clasificación (Renta) | 1 | *(Desde Feb 2024)* `1`: Costo, `2`: Gasto. |
| **U** | Sector (Renta) | 1 | *(Desde Feb 2024)* `1`: Industria, `2`: Comercio, `3`: Agropecuaria, `4`: Servicios. |
| **V** | Tipo de Costo / Gasto | 1 | *(Desde Feb 2024)* `1` a `7` (igual que Anexo 3 de IVA). |
| **W** | Período | 6 | Estructura **`MMYYYY`** sin plecas (Ejemplo: `022026` para febrero 2026). |

---

### 4.3. Actualización 2026: Ley Especial Quincena Veinticinco (D.L. No. 499)
Según la **Guía de Orientación MH.UVI.DGII/006.001/2026**:
- **Definición:** Beneficio económico anual pagadero entre el **15 y el 25 de enero**, equivalente al **$50\%$ del salario básico mensual** para trabajadores con salario $\le \$1,500.00$.
- **Tratamiento Fiscal:** Es **renta no gravable**, no está sujeta a retención de ISR y es inembargable.
- **Declaración en F-14 v17 (Enero):** Se carga el archivo de planilla Quincena 25 en el anexo del F-14 de enero (se refleja en **Casilla 417/418**). Automáticamente pasa al **F-910** bajo el **Código 73** (*Ingresos No Gravados Pagados Quincena Veinticinco*) y a la **Casilla 734** de la Renta del empleado.
- **Crédito Tributario 2026 (Declaración F-11 v19 / v20 en 2027):** Los patronos privados que pagaron voluntariamente en enero 2026 acreditan el $100\%$ de lo pagado contra el ISR en la **Casilla 319** del **F-11 v19**. Si hay remanente, se puede usar para Pago a Cuenta o Retenciones de ISR. Los usuarios de Zonas Francas/DPA/LSI presentan el **F-11 v20** y obtienen un **Certificado de Crédito Tributario** negociable.

---

## 5. Planilla Única de Seguridad Social y Previsional (ISSS, AFP e INCAF - SPU)

Desde la unificación del sistema, el pago de ISSS y AFP se gestiona mediante el **Sistema de Planilla Única (SPU)** administrado por la SSF, ISSS y las AFP (Confía y Crecer).

### 5.1. Tasas y Topes Salariales Vigentes (2026)

| Institución / Concepto | Aporte Trabajador | Aporte Patrono | Base y Tope Mensual |
| :--- | :---: | :---: | :--- |
| **ISSS (Salud)** | **$3.00\%$** | **$7.50\%$** | Salario máximo cotizable: **$\$1,000.00$** (Tope trabajador: $\$30.00$ / Tope patrono: $\$75.00$). |
| **AFP (Pensiones)** | **$7.25\%$** | **$8.75\%$** | Total $16\%$. Tope salarial actualizado por SSF ($\approx \$7,045.06$). |
| **INCAF (ex INSAFORP)** | $0\%$ | **$1.00\%$** | Solo empresas con **10 o más empleados**. Recaudado junto con el ISSS. |

### 5.2. Estructura del Archivo CSV para Planilla Única (SPU - 21 Columnas)
*Formato: CSV UTF-8, sin encabezados, nombre máximo 25 caracteres. Los nombres deben coincidir exactamente con la base de afiliación de la SSF.*

| Col. | Nombre del Campo | Long. | Tipo / Formato | Descripción y Validación |
| :---: | :--- | :---: | :--- | :--- |
| **1 (A)** | Núm. Documento Empleador | 14 | Texto | NIT o DUI del patrono (sin guiones). |
| **2 (B)** | Número Patronal ISSS | 9 | Texto | Número patronal asignado por el ISSS. |
| **3 (C)** | Período | 6 | Texto | Formato `MMYYYY` (Ej.: `032026`). |
| **4 (D)** | Correlativo Centro Trabajo | 3 | Texto | Ej.: `001`. |
| **5 (E)** | Núm. Documento Afiliado | 14 | Texto | DUI (9 dígitos sin guiones) o Pasaporte/Carné. |
| **6 (F)** | Tipo Documento Afiliado | 2 | Texto | `01`: DUI, `02`: Pasaporte, `03`: Carné Residente. |
| **7 (G)** | Núm. Afiliación ISSS | 9 | Texto | Número de afiliado ISSS del trabajador. |
| **8 (H)** | Institución Previsional | 3 | Texto | Código de AFP (Confía, Crecer, IPSFA, etc.). |
| **9 (I)** | Primer Nombre | 30 | Texto | MAYÚSCULAS, según base SSF. |
| **10 (J)** | Segundo Nombre | 30 | Texto | MAYÚSCULAS (vacío si no tiene). |
| **11 (K)** | Primer Apellido | 30 | Texto | MAYÚSCULAS. |
| **12 (L)** | Segundo Apellido | 30 | Texto | MAYÚSCULAS (vacío si no tiene). |
| **13 (M)** | Apellido de Casada | 30 | Texto | Vacío si no aplica. |
| **14 (N)** | Salario Devengado | 9 | Numérico | 2 decimales (`800.00`). |
| **15 (O)** | Pago Adicional | 9 | Numérico | Comisiones/horas extra (`0.00` si no aplica). |
| **16 (P)** | Monto de Vacación | 9 | Numérico | Obligatorio para códigos `09, 10, 20, 21`; resto `0.00`. |
| **17 (Q)** | Días Reportados | 2 | Entero | Días calendario laborados (Ej.: `30`). |
| **18 (R)** | Horas Reportadas | 3 | Entero | Horas laboradas en el mes (Ej.: `240` o `176`). |
| **19 (S)** | Días de Vacación | 2 | Entero | `15` si aplica código de vacación; resto `0`. |
| **20 (T)** | Código Observación 1 | 2 | Texto | `00`: Sin novedad, `01`: Nuevo ingreso, `02`: Pago adicional, `05`: Retiro, `07`: Incapacidad, `09`: Vacación, etc. |
| **21 (U)** | Código Observación 2 | 2 | Texto | Segundo código si aplica; si no, colocar **`00`**. |

### 5.3. Paso a Paso en el Portal SPU
1. Ingresar al portal del **Sistema de Planilla Única (SPU)** con credenciales del patrono.
2. Ir a **Planillas** $\rightarrow$ **Crear Planilla por Archivo**.
3. Seleccionar el período y cargar el archivo `.CSV`.
4. Revisar el **Resumen Planilla Única** y corregir observaciones críticas si existen.
5. Clic en **Presentar Planilla**.
6. Ir a **Consultas** $\rightarrow$ **Impresión de Mandamiento de Pago SPU** y descargar los NPE (Número de Pago Electrónico) para cancelar en banca en línea o ventanilla bancaria.

---

## 6. Proceso Contable Paso a Paso (Partidas de Diario)

A continuación se detalla el flujo contable estándar bajo NIIF para PYMES en El Salvador.

### 6.1. Proceso Contable del IVA

#### A. Registro de Ventas Gravadas (Ejemplo: Venta con CCF por $\$1,000.00 + 13\%$ IVA)
| Cuenta Contable | Parcial | Debe | Haber |
| :--- | :---: | :---: | :---: |
| Efectivo y Equivalentes / Cuentas por Cobrar | | $\$1,130.00$ | |
| &nbsp;&nbsp;&nbsp;&nbsp;Ingresos por Ventas Gravadas | | | $\$1,000.00$ |
| &nbsp;&nbsp;&nbsp;&nbsp;IVA Débito Fiscal (Pasivo) | | | $\$130.00$ |
| *Concepto: Registro de venta con CCF No. XXX.* | | **$\$1,130.00$** | **$\$1,130.00$** |

#### B. Registro de Compras Gravadas (Ejemplo: Compra de mercadería por $\$600.00 + 13\%$ IVA)
| Cuenta Contable | Parcial | Debe | Haber |
| :--- | :---: | :---: | :---: |
| Inventarios / Compras (o Gasto) | | $\$600.00$ | |
| IVA Crédito Fiscal (Activo) | | $\$78.00$ | |
| &nbsp;&nbsp;&nbsp;&nbsp;Efectivo y Equivalentes / Proveedores | | | $\$678.00$ |
| *Concepto: Registro de compra con CCF No. YYY.* | | **$\$678.00$** | **$\$678.00$** |

#### C. Liquidación Mensual de IVA (Al cierre de mes)
*Se liquidan el Débito Fiscal ($\$130.00$) contra el Crédito Fiscal ($\$78.00$). Diferencia a pagar: $\$52.00$.*
| Cuenta Contable | Parcial | Debe | Haber |
| :--- | :---: | :---: | :---: |
| IVA Débito Fiscal | | $\$130.00$ | |
| &nbsp;&nbsp;&nbsp;&nbsp;IVA Crédito Fiscal | | | $\$78.00$ |
| &nbsp;&nbsp;&nbsp;&nbsp;Impuestos por Pagar - IVA (Pasivo) | | | $\$52.00$ |
| *Concepto: Liquidación de IVA del período.* | | **$\$130.00$** | **$\$130.00$** |

*(Al pagar el mandamiento F-07 en el banco: se carga **Impuestos por Pagar - IVA** $\$52.00$ y se abona **Bancos** $\$52.00$).*

---

### 6.2. Proceso Contable de Pago a Cuenta (F-14)
*Ejemplo: Ingresos brutos del mes = $\$10,000.00$. Pago a Cuenta ($1.75\%$) = $\$175.00$.*

#### A. Provisión al cierre del mes
| Cuenta Contable | Parcial | Debe | Haber |
| :--- | :---: | :---: | :---: |
| Anticipo a Cuenta ISR (Activo Corriente) | | $\$175.00$ | |
| &nbsp;&nbsp;&nbsp;&nbsp;Impuestos por Pagar - Pago a Cuenta (Pasivo) | | | $\$175.00$ |
| *Concepto: Provisión Pago a Cuenta $1.75\%$ del período.* | | **$\$175.00$** | **$\$175.00$** |

*(Al pagar el F-14: se carga **Impuestos por Pagar - Pago a Cuenta** y **Retenciones de ISR por Pagar**, y se abona **Bancos**).*

---

### 6.3. Proceso Contable de Planilla (Salarios, ISSS, AFP, Renta e INCAF)
*Ejemplo práctico: 1 empleado con salario bruto mensual de **$\$800.00$** (empresa con 10+ empleados).*
- **Descuentos al trabajador:** ISSS ($3\%$) = $\$24.00$; AFP ($7.25\%$) = $\$58.00$; Base ISR = $\$800.00 - \$24.00 - \$58.00 = \$718.00$; ISR (Tramo II: $(\$718 - \$550) \times 10\% + \$17.67$) = $\$34.47$. **Salario Neto:** $\$683.53$.
- **Aportes patronales:** ISSS ($7.5\%$) = $\$60.00$; AFP ($8.75\%$) = $\$70.00$; INCAF ($1\%$) = $\$8.00$.

#### A. Provisión de Planilla y Cuotas Patronales
| Cuenta Contable | Parcial | Debe | Haber |
| :--- | :---: | :---: | :---: |
| **Gastos de Administración / Venta** | | **$\$938.00$** | |
| &nbsp;&nbsp;&nbsp;&nbsp;Sueldos y Salarios | $\$800.00$ | | |
| &nbsp;&nbsp;&nbsp;&nbsp;Cuota Patronal ISSS ($7.5\%$) | $\$60.00$ | | |
| &nbsp;&nbsp;&nbsp;&nbsp;Cuota Patronal AFP ($8.75\%$) | $\$70.00$ | | |
| &nbsp;&nbsp;&nbsp;&nbsp;Cuota Patronal INCAF ($1\%$) | $\$8.00$ | | |
| **Retenciones y Descuentos por Pagar (Pasivo)** | | | **$\$116.47$** |
| &nbsp;&nbsp;&nbsp;&nbsp;ISSS Laboral por Pagar ($3\%$) | $\$24.00$ | | |
| &nbsp;&nbsp;&nbsp;&nbsp;AFP Laboral por Pagar ($7.25\%$) | $\$58.00$ | | |
| &nbsp;&nbsp;&nbsp;&nbsp;Retención ISR Salarios por Pagar | $\$34.47$ | | |
| **Cuotas Patronales por Pagar (Pasivo)** | | | **$\$138.00$** |
| &nbsp;&nbsp;&nbsp;&nbsp;ISSS Patronal por Pagar | $\$60.00$ | | |
| &nbsp;&nbsp;&nbsp;&nbsp;AFP Patronal por Pagar | $\$70.00$ | | |
| &nbsp;&nbsp;&nbsp;&nbsp;INCAF por Pagar | $\$8.00$ | | |
| **Sueldos y Salarios por Pagar (Pasivo)** | | | **$\$683.53$** |
| *Concepto: Provisión de planilla mensual y aportes patronales.* | | **$\$938.00$** | **$\$938.00$** |

#### B. Pago de Planilla a Empleados y Entero de Mandamientos (ISSS/AFP/Hacienda)
1. **Pago a empleados:** Cargar *Sueldos y Salarios por Pagar* ($\$683.53$) / Abonar *Bancos* ($\$683.53$).
2. **Pago Planilla Única SPU (ISSS + INCAF + AFP):** Cargar *ISSS Laboral* ($\$24.00$), *ISSS Patronal* ($\$60.00$), *INCAF* ($\$8.00$), *AFP Laboral* ($\$58.00$), *AFP Patronal* ($\$70.00$) / Abonar *Bancos* ($\$220.00$).
3. **Entero de Renta en F-14:** Cargar *Retención ISR Salarios por Pagar* ($\$34.47$) / Abonar *Bancos* ($\$34.47$).

---

## 7. Solución de Errores Comunes en la Carga de Archivos

| Mensaje de Error en Portal DGII / SPU | Causa Principal | Solución Inmediata |
| :--- | :--- | :--- |
| **`Solo se permiten archivos .CSV`** | Se intentó subir un `.xlsx` o `.xls`. | Guardar en Excel como *CSV (delimitado por comas)*. |
| **`Registro no coincide con el de la estructura`** | Separador de listas incorrecto (`,` en vez de `;`), columnas de más/menos o fila de encabezados incluida. | Revisar Panel de Control (`;`), eliminar encabezados y verificar cantidad exacta de columnas. |
| **`Información no corresponde a este detalle`** | El número de anexo en la última columna no coincide con la pestaña elegida. | Verificar que la última columna tenga el número exacto (`1`, `2`, `3`, `5`, etc.). |
| **`Por favor, verificar que no contenga casillas en blanco`** | Celdas de montos dejadas vacías en lugar de `0.00`, o filas vacías al final del archivo. | Llenar montos sin valor con `0.00` y borrar filas vacías en el Bloc de notas. |
| **`Longitud de NIT/DUI no es correcta`** | Excel borró el cero inicial del NIT/DUI o se incluyeron guiones. | Formatear columnas como **Texto** antes de pegar los datos y quitar guiones. |
| **`Monto de cotización supera límite legal` (F-14)** | ISSS mayor a `$30.00` o AFP mayor al tope legal vigente. | Aplicar el tope de `$30.00` para ISSS en la columna M del F-14. |