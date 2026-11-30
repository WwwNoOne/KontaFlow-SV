frappe.ui.form.on("KontaFlow DTE Compra", {
	refresh(frm) {
		const grid = frm.fields_dict.items?.grid;
		if (!grid) {
			return;
		}
		const esFse = frm.doc.tipo_dte === "14";
		grid.update_docfield_property("compra", "in_list_view", esFse ? 1 : 0);
		grid.update_docfield_property("venta_gravada", "in_list_view", esFse ? 0 : 1);
		grid.reset_grid();
	},
});
