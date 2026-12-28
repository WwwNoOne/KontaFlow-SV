# Fichas de lo que va después de la demo

> Escritas el 2026-12-28. **No son encargos listos para delegar:** fijan alcance, dependencias y lo que falta decidir. Cada una se convierte en encargo cuando le llegue el turno, con el código de ese momento. El orden es una propuesta; el reparto en dos equipos se decide al terminar la demo.

## 1. KF-33 · Cierre del ejercicio

- **Qué:** partidas del 31 de diciembre y paso de saldos al año siguiente.
- **Confirmado con un ejercicio cerrado del despacho:**
  1. el pago a cuenta se aplica contra el ISR por pagar;
  2. ingresos, costos y gastos se liquidan contra «Pérdidas y ganancias»;
  3. de ahí salen la reserva legal (7 %), el ISR y la utilidad del ejercicio.
- **Por investigar:** si el `Period Closing Voucher` de ERPNext 17 sirve para el paso 2 y cómo convive con meses abiertos o corregidos después.
- **Falta decidir (auditor):** si se sigue apartando reserva cuando ya se alcanzó su límite; tasa de ISR según la empresa; ajustes entre utilidad contable y renta.
- **Depende de:** KF-32 y KF-18.1.

## 2. KF-12 · DTE 01 y 07 recibidos

- **01, factura:** compra sin crédito fiscal; el IVA va al gasto.
- **07, comprobante de retención:** IVA retenido a favor contra Clientes; alimenta la casilla 162 y el anexo 7.
- **Suma de KF-31:** registrar sin crédito fiscal una compra fuera de plazo.
- **Falta decidir:** cómo enlazar el 07 con sus ventas para no contar dos veces la retención que ya trae el CCF.
- **Depende de:** KF-14.3.

## 3. KF-14.2 · Anexo 7 y siguientes, F-930 y F-14

- **Suma:** pago a cuenta del 1.75 % y su partida, anticipo del 2 % (casilla 161) y casilla 165 de la modificatoria.
- **Falta (auditor):** qué va en el anexo 7 y qué en el F-14; cuándo se usa el código 8 del anexo 3; codificación del CSV.
- **Depende de:** KF-12 para el anexo 7.

## 4. KF-18 · Reportes con el formato del despacho

- **Partes:** 18.1 balanza de comprobación; 18.2 balance general y estado de resultados comparativos; 18.3 libro diario por módulo y libro mayor; 18.4 resumen de impuestos del mes, que sale de KF-14.3.
- **Material:** modelos de 2025 y exportaciones del programa del despacho, fuera del repositorio. Solo se usa la forma, nunca los datos.

## 5. KF-22 · Partidas sugeridas y comodidad

- **Qué:** cuenta sugerida por proveedor y por la última partida aprobada, sin IA; atajos de teclado; partidas recurrentes con plantilla.
- **Falta decidir (persona responsable):** qué atajos y qué partidas recurrentes entran primero.
- **Ya existe:** cuenta de gasto por proveedor y empresa (KF-09) y aprobación en lote (KF-27).

## 6. KF-20 · Cobros, pagos y caja chica

- **Qué:** liquidar proveedores y clientes contra Banco, gastos menores contra Caja chica, y el **pago del IVA** contra «IVA por pagar» al mes siguiente.
- **Cómo:** configurar y simplificar las entradas de pago de ERPNext, no reescribirlas.
- **Depende de:** KF-32 para el pago del IVA.

## 7. KF-19 · Inventario

- **Ya existe** la salida por ventas con su costo (KF-13.1c). Falta la entrada por compras: emparejar los productos del DTE con los artículos.
- **Falta (auditor):** métodos de valuación que admite la ley.
- Solo para empresas grandes; prioridad baja.

## 8. KF-15 · Despliegue en el VPS

- **Decidido:** Contabo, `frappe_docker`, MariaDB 11.8, HTTPS y copias fuera del proveedor. No se contrata hasta que el auditor vea la versión funcional.
- **Comprobar:** versión fijada de ERPNext, tiempo de la primera instalación y restauración real de una copia.

## 9. KF-16 y KF-17 · Oculus v2 e ingesta de correos

- **KF-16:** contrato para recibir el JSON que Oculus v2 saca de papel o PDF, con marca de procedencia y revisión obligatoria.
- **KF-17:** descarga de correos, sin diseño. Riesgos por resolver: adjuntos maliciosos y correos ya leídos.
- **Falta decidir (persona responsable):** el alcance de los dos.

## Sin ficha

- **IA:** la define la persona responsable ([visión](../VISION_SISTEMA_E_IA.md)).
- **Pasar partidas de KontaFlow al programa del despacho:** idea sin decidir.
- **Emisión propia de DTE** por pasarela y **perfil de solo lectura** para clientes.
