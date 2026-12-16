// Formulario de solo consulta para KontaFlow DTE Venta (sin acciones de bandeja; llegan en 13.1b).

const COLORES_ESTADO_DTE_VENTA = {
	Recibido: "gray",
	"En revisión": "blue",
	Aprobado: "cyan",
	Contabilizado: "green",
	Descartado: "darkgrey",
};

frappe.ui.form.on("KontaFlow DTE Venta", {
	refresh(frm) {
		frm.disable_save();

		if (frm.is_new()) {
			frm.dashboard.set_headline_alert(
				__(
					"Los DTE de venta se registran subiendo sus archivos JSON desde «Subir DTE de venta»."
				),
				"orange"
			);
			return;
		}

		const estado = frm.doc.estado || "Recibido";
		const color = COLORES_ESTADO_DTE_VENTA[estado] || "gray";
		frm.page.set_indicator(__(estado), color);

		if (frm.doc.advertencias) {
			frm.dashboard.set_headline_alert(
				frappe.utils.escape_html(frm.doc.advertencias).replace(/\n/g, "<br>"),
				"orange"
			);
		}
	},
});
