# Consulta al auditor · Meses atrasados, cierre contable y cierre del IVA

> **Estado: respondida en lo necesario el 2026-12-28.** Ya no bloquea la sala de impuestos: las respuestas pasaron a los encargos [KF-14.3](encargos/KF-14.3.md), [KF-31](encargos/KF-31.md) y [KF-32](encargos/KF-32.md). Las secciones 1 a 3 describen la situación del 2026-12-18.

## 1. El flujo real del despacho (según la persona responsable)

- Los contadores no logran llevar la contabilidad al día. Trabajan varios meses en paralelo, uno encima de otro.
- Esos meses no cuadran entre sí por la **partida de cierre**.
- Hay una fecha límite para presentar la **declaración de renta**. Según cómo salga, su saldo va a la partida de cierre.
- Eso desencadena un **efecto dominó**:
  - las partidas de cierre liquidan cuentas y dejan sus saldos en cero;
  - los saldos del balance final de un mes pasan a ser los iniciales del siguiente.
- **Ejemplo:**
  - el contador tiene enero atrasado, pero sigue trabajando febrero, marzo, abril y mayo;
  - llega junio, que es el cierre: presenta la declaración de renta;
  - recién entonces cierra enero.
- **Idea anterior, solo mencionada:** incluir IA en el programa para que la contabilidad vaya casi al día y esto deje de ser un problema. No entra en el plan por ahora. Cómo entra la IA lo define la persona responsable (ver `docs/VISION_SISTEMA_E_IA.md`).

## 2. Cómo está hecho hoy KontaFlow (2026-12-18)

**Lo que ya encaja con ese flujo:**
- **No obliga a cerrar los meses en orden.** Se puede declarar y cerrar febrero con enero abierto.
- **Separa dos estados:**
  - «Declarado»: el F-07 del mes se presentó.
  - «Cerrado»: se congelan los libros y se bloquea la contabilidad del mes en ERPNext (Accounting Period).
  - Un mes puede quedarse meses en «Declarado» con la contabilidad abierta.
- **ERPNext calcula el saldo inicial de cada mes a partir de todo lo anterior.** Si se corrige enero, febrero y los siguientes cambian solos. El efecto dominó solo es un problema si un mes ya está «Cerrado» (bloqueado) y hay que registrar algo en él.

**Lo que no encaja (parte 2a de KF-14.1, publicada):**
- **El remanente de crédito fiscal** de un mes se toma del mes anterior solo si ese mes está **«Cerrado»**. Si no, el contador lo indica a mano.
  - Con meses atrasados, enero puede tardar meses en cerrarse. Mientras tanto febrero depende del remanente indicado a mano, aunque el F-07 de enero se presentó a tiempo.
- **Los anexos del F-07 y el resumen** se congelan al **cerrar** (cierre contable), no al presentar el F-07.
- **Al reabrir un mes cerrado** se vacían los anexos, el resumen y el acuse del F-07, aunque ese F-07 ya se presentó en Hacienda.
- **Si se reabre un mes cuyo mes siguiente ya está cerrado** y cambia su remanente, el siguiente conserva el valor viejo sin aviso (hallazgo de la revisión de la parte 2a).
- **No existe todavía el cierre del ejercicio:** partida de cierre o liquidación de resultados, provisión de renta y traslado de saldos.

## 3. Propuesta de Claude (para discutir, no decidida)

Separar los dos cierres:

1. **Cierre del IVA del mes.** Al registrar el acuse del F-07:
   - se congelan los anexos y el resumen tal como se presentaron;
   - el remanente del mes siguiente se toma de ahí, sin esperar el cierre contable.
2. **Cierre contable («Cerrado»).**
   - Congela los libros y bloquea ERPNext.
   - Puede hacerse meses después y fuera de orden, por ejemplo después de la renta.
   - Exige que el F-07 del mes esté presentado (con acuse).
3. **Reabrir la contabilidad** no toca el F-07 presentado. Corregir un F-07 presentado sería una **declaración modificatoria**, un paso aparte con su propio acuse y su propia bitácora.
4. **Cierre del ejercicio** (partida de cierre, renta y traslado de saldos): un encargo nuevo, más adelante y con el auditor.
   - ERPNext trae el «Period Closing Voucher» para el cierre anual.
   - Habría que ver cómo encaja con los meses atrasados: si la partida de cierre va en diciembre, o en el mes en que se presenta la renta.

Si se acepta, el cambio sobre la parte 2a es acotado:
- mover el congelado del F-07 y la cadena del remanente al momento del acuse;
- dejar de vaciar el F-07 al reabrir la contabilidad.

Se haría **antes** de la interfaz (2b), para no construir pantallas sobre la regla vieja.

## 4. Preguntas para el auditor

1. ¿El **F-07 de cada mes sí se presenta a tiempo** (antes del décimo día hábil del mes siguiente), aunque la contabilidad de ese mes vaya atrasada? ¿O también se presenta tarde?
2. **Calendario de la renta:** en el ejemplo, enero se cierra en junio, después de la renta. La renta anual vence, en principio, el 30 de abril. ¿En qué mes se presenta en la práctica? ¿El despacho trabaja con otro calendario?
3. **Partida de cierre:** ¿en qué fecha y en qué mes se registra (31 de diciembre del ejercicio, o el mes en que se presenta la renta)? ¿Qué cuentas liquida? ¿Cómo se registra el impuesto de renta resultante (provisión, cuenta por pagar, reserva legal)?
4. **Efecto dominó:** cuando se cierra tarde un mes ya pasado, ¿qué meses siguientes hay que rehacer o ajustar en la práctica? ¿Basta con que los saldos iniciales se recalculen solos (como hace ERPNext), o hay partidas que se rehacen a mano?
5. **Remanente de crédito fiscal:** ¿el remanente que pasa al mes siguiente es siempre el del **F-07 presentado** del mes anterior, aunque la contabilidad de ese mes no esté cerrada?
6. **Declaraciones modificatorias del F-07:** ¿cada cuánto ocurren? ¿Cómo las maneja hoy el despacho (nuevo acuse, nuevos anexos completos)?
7. ¿Le parece bien la **separación de los dos cierres** de la sección 3?

### Respuestas recibidas (2026-12-28, por medio de la persona responsable)

- **Pregunta 1, respondida:** la contabilidad puede ir atrasada, pero la declaración de IVA (F-07) va siempre al día.
- **Pregunta 2, respondida:** se usa el calendario del Ministerio de Hacienda. El cierre en junio del ejemplo de la sección 1 fue un error de la persona responsable.
- **Pregunta 3, respondida en lo principal con el diario de un ejercicio cerrado** (exportado del programa contable del despacho; datos reales y análisis fuera del repositorio, en `KF_Workspace/auditor/material-2026-12-28/`). Todo lleva fecha 31 de diciembre:
  - el pago a cuenta se aplica contra el ISR por pagar;
  - ingresos, costos y gastos se liquidan contra «Pérdidas y ganancias»;
  - de ahí salen la reserva legal (7 %), el ISR (30 % de la utilidad menos la reserva, en ese caso) y la utilidad del ejercicio.
- **Pregunta 4, con indicios:** partidas de meses viejos parecen digitadas al final con la fecha de su mes, y hay ajustes de meses pasados con fecha de diciembre. Falta confirmarlo.
- **Pregunta 5, confirmada con un F-07 presentado:** su remanente (casilla 155) y su excedente (casilla 167) son exactamente los que arrastra la partida del mes siguiente, aunque el mes declarado no tiene liquidación en los libros. El dato que pasa al mes siguiente es el del F-07 presentado.
- **Pregunta 6, respondida en parte** (criterio del auditor):
  - **compras:** se declaran dentro del plazo de 3 meses;
  - **ventas:** es obligatorio declararlas en el mes de emisión; si hay un error, se compensa en la declaración siguiente.
  - **venta omitida** en un mes cuyo F-07 ya se presentó: se presenta una declaración modificatoria de ese mes; no se compensa en la siguiente.
- **Pregunta 7, respondida: el sistema «debería ser flexible».** Interpretación del orquestador, llevada a KF-14.3: presentar guarda una versión y de ella sale el arrastre, pero no es un candado; se puede reabrir, corregir y presentar otra versión, y se avisa con motivo en lugar de bloquear.

**Hallazgos para KontaFlow** (recogidos en KF-14.3, KF-31 y KF-32):
- el despacho lleva **dos arrastres separados**, regla verificada en 20 liquidaciones mensuales:
  1. impuesto = débito − crédito − remanente de crédito fiscal anterior; si es negativo, es el remanente siguiente;
  2. al impuesto se le restan percepción, retención y el excedente anterior de ambas; lo que sobra es el excedente siguiente y lo que falta, el IVA por pagar;
- el resumen actual (`anexos_f07/resumen.py`) calcula el paso 1, pero no el 2: muestra retención y percepción solo como información y no arrastra su excedente;
- casillas del F-07 v14 que corresponden: 110 remanente anterior, 145 créditos, 150 débitos, 155 remanente siguiente, 160 impuesto determinado, 161 anticipo 2 %, 162 retención 1 %, 163 percepción 1 %, 164 excedente anterior, 166 total a favor, 167 excedente siguiente, 168 impuesto del período;
- lo que el declarante retiene o percibe a otros (casillas 169 a 172 y 187) se suma aparte al total a pagar (198), sin mezclarse con el impuesto propio;
- las ventas usan hoy la misma regla de traslado de hasta 3 meses que las compras (`bandeja/reglas.py`); no debería poder trasladarse una venta por elección;
- KontaFlow no genera la partida mensual de liquidación de IVA.

## 5. Qué queda abierto

- **Ya no hay nada bloqueado para la demo.**
- **Pregunta 4:** falta confirmar si hay partidas que se rehacen a mano al cerrar tarde un mes. No frena ningún encargo previo a la demo.
- **Modificatorias:** falta saber si también se modifican los meses siguientes cuando cambia el remanente (KF-14.3 solo avisa) y cómo se llena la casilla 165.
- **Cierre del ejercicio (KF-33):** reserva legal cuando ya se alcanzó su límite, y tasa de ISR. Ver las [fichas](encargos/DESPUES-DE-LA-DEMO.md).
