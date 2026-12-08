function limpiar_dependientes_departamento(frm) {
	if (frm.doc.kf_municipio) {
		frm.set_value("kf_municipio", "");
	}
	if (frm.doc.kf_distrito) {
		frm.set_value("kf_distrito", "");
	}
}

for (const doctype of ["Supplier", "Customer"]) {
	frappe.ui.form.on(doctype, {
		kf_departamento(frm) {
			limpiar_dependientes_departamento(frm);
		},
	});
}
