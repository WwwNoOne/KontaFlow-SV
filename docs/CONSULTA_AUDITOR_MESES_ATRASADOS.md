# Consulta al auditor · Meses atrasados, cierre contable y cierre del IVA

> **Estado: en espera del auditor** (registrado el 2026-12-18). Bloquea la parte 2b de KF-14.1 (interfaz de la sala de impuestos) y puede cambiar parte de la 2a, ya publicada (`9f345b2`). No se avanza en esto hasta hablarlo con él.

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

## 5. Qué queda bloqueado y qué no

- **Bloqueado hasta la respuesta:**
  - la parte 2b de KF-14.1 (interfaz de la sala de impuestos);
  - el posible ajuste de la parte 2a (momento del congelado y cadena del remanente);
  - el futuro encargo de cierre del ejercicio.
- **No bloqueado:** se puede seguir con otras tareas del tablero (fase 4: KF-26, KF-29, KF-30; menores pendientes).
