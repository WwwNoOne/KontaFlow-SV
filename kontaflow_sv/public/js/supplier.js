// Formulario de Supplier: filtra las cuentas de gasto por la empresa de cada fila
// en la tabla «Cuentas por empresa (KontaFlow)».

frappe.ui.form.on("Supplier", {
	setup(frm) {
		frm.set_query("cuenta_gasto", "kf_cuentas_gasto", (_doc, cdt, cdn) => {
			const fila = locals[cdt][cdn];
			const filtros = {
				is_group: 0,
				disabled: 0,
				root_type: "Expense",
			};
			if (fila && fila.company) {
				filtros.company = fila.company;
			}
			return { filters: filtros };
		});
	},
});

frappe.ui.form.on("KontaFlow Proveedor Cuenta", {
	company(frm, cdt, cdn) {
		const fila = locals[cdt][cdn];
		if (fila && fila.cuenta_gasto) {
			frappe.model.set_value(cdt, cdn, "cuenta_gasto", "");
		}
	},
});
