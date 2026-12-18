// Formulario de Supplier: filtra las cuentas de gasto por la empresa de cada fila
// en la tabla «Cuentas por empresa (KontaFlow)» y ofrece un diálogo al Contador
// cuando no tiene permiso de escritura sobre el proveedor.

function usuario_puede_asignar_cuenta_gasto() {
	return (
		frappe.session.user === "Administrator" ||
		frappe.user.has_role("Accounts Manager") ||
		frappe.user.has_role("System Manager")
	);
}

function cuenta_gasto_actual_en_doc(frm, company) {
	if (!company) {
		return "";
	}
	const fila = (frm.doc.kf_cuentas_gasto || []).find((f) => f.company === company);
	return (fila && fila.cuenta_gasto) || "";
}

function abrir_dialogo_cuenta_gasto_proveedor(frm) {
	const empresa_inicial = frappe.defaults.get_user_default("Company") || "";
	const cuenta_inicial = cuenta_gasto_actual_en_doc(frm, empresa_inicial);

	const dialogo = new frappe.ui.Dialog({
		title: __("Asignar cuenta de gasto"),
		fields: [
			{
				fieldname: "company",
				fieldtype: "Link",
				label: __("Empresa"),
				options: "Company",
				reqd: 1,
				default: empresa_inicial,
				onchange() {
					const emp = dialogo.get_value("company") || "";
					dialogo.set_value("cuenta_gasto", cuenta_gasto_actual_en_doc(frm, emp));
				},
			},
			{
				fieldname: "cuenta_gasto",
				fieldtype: "Link",
				label: __("Cuenta de gasto"),
				options: "Account",
				reqd: 1,
				default: cuenta_inicial,
				get_query() {
					const emp = dialogo.get_value("company");
					const filtros = {
						is_group: 0,
						disabled: 0,
						root_type: "Expense",
					};
					if (emp) {
						filtros.company = emp;
					}
					return { filters: filtros };
				},
			},
		],
		primary_action_label: __("Guardar"),
		primary_action(valores) {
			frappe.call({
				method: "kontaflow_sv.api.asignar_cuenta_gasto_proveedor",
				type: "POST",
				args: {
					supplier: frm.doc.name,
					company: valores.company,
					cuenta_gasto: valores.cuenta_gasto,
				},
				freeze: true,
				freeze_message: __("Guardando la cuenta de gasto..."),
				callback() {
					dialogo.hide();
					frappe.show_alert({
						message: __("Se guardó la cuenta de gasto para la empresa seleccionada."),
						indicator: "green",
					});
					frm.reload_doc();
				},
			});
		},
		secondary_action_label: __("Quitar cuenta"),
		secondary_action() {
			const emp = (dialogo.get_value("company") || "").trim();
			if (!emp) {
				frappe.msgprint(__("Indique la empresa para quitar la cuenta de gasto."));
				return;
			}
			frappe.call({
				method: "kontaflow_sv.api.quitar_cuenta_gasto_proveedor",
				type: "POST",
				args: {
					supplier: frm.doc.name,
					company: emp,
				},
				freeze: true,
				freeze_message: __("Quitando la cuenta de gasto..."),
				callback() {
					dialogo.hide();
					frappe.show_alert({
						message: __("Se quitó la cuenta de gasto para la empresa seleccionada."),
						indicator: "green",
					});
					frm.reload_doc();
				},
			});
		},
	});
	dialogo.show();
}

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
	refresh(frm) {
		const puede_escribir = Boolean(frm.perm && frm.perm[0] && frm.perm[0].write);
		if (!frm.is_new() && !puede_escribir && usuario_puede_asignar_cuenta_gasto()) {
			frm.add_custom_button(__("Asignar cuenta de gasto"), () => {
				abrir_dialogo_cuenta_gasto_proveedor(frm);
			});
		}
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
