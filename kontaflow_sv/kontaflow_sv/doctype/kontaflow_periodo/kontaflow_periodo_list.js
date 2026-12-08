// Vista de lista de Período contable (KontaFlow Periodo).

const COLORES_ESTADO_LISTA_PERIODO = {
	Abierto: "gray",
	"En revisión": "blue",
	Declarado: "cyan",
	Cerrado: "green",
};

frappe.listview_settings["KontaFlow Periodo"] = {
	add_fields: ["estado"],
	get_indicator(doc) {
		const estado = doc.estado || "Abierto";
		const color = COLORES_ESTADO_LISTA_PERIODO[estado] || "gray";
		return [__(estado), color, `estado,=,${estado}`];
	},
};
