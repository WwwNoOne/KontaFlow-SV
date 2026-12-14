// Opciones y helpers compartidos para la clasificación F-07 (columnas Q, R, S y T)
// en el formulario del DTE de compra y en las acciones en lote de la bandeja.

frappe.provide("kontaflow_sv.clasificacion_anexos");

(function (ns) {
	const OPCION_NO_DEDUCIBLE = "9 - No deducible o institución pública";

	const OPCIONES_Q = [
		"",
		"1 - Gravada",
		"2 - No gravada o exenta",
		"3 - Excluido o no constituye renta",
		"4 - Mixta",
		OPCION_NO_DEDUCIBLE,
	];

	const OPCIONES_R = ["", "1 - Costo", "2 - Gasto", OPCION_NO_DEDUCIBLE];

	const OPCIONES_S = [
		"",
		"1 - Industria",
		"2 - Comercio",
		"3 - Agropecuaria",
		"4 - Servicios, profesiones, artes y oficios",
		OPCION_NO_DEDUCIBLE,
	];

	const OPCIONES_T = [
		"",
		"1 - Gastos de venta sin donación",
		"2 - Gastos de administración sin donación",
		"3 - Gastos financieros sin donación",
		"4 - Costo artículos producidos/comprados importaciones/internaciones",
		"5 - Costo artículos producidos/comprados interno",
		"6 - Costos indirectos de fabricación",
		"7 - Mano de obra",
		OPCION_NO_DEDUCIBLE,
	];

	function codigo_opcion(valor) {
		const texto = String(valor || "").trim();
		if (!texto) {
			return "";
		}
		return texto.split(" - ", 1)[0].trim();
	}

	function opciones_t_para_r_y_s(clasificacion, sector) {
		const cr = codigo_opcion(clasificacion);
		const cs = codigo_opcion(sector);
		if (!cr) {
			return OPCIONES_T;
		}
		if (cr === "9") {
			return ["", OPCION_NO_DEDUCIBLE];
		}
		let permitidos = [];
		if (cr === "1") {
			permitidos = cs === "1" ? ["4", "5", "6", "7"] : ["4", "5"];
		} else if (cr === "2") {
			permitidos = ["1", "2", "3"];
		}
		return OPCIONES_T.filter(
			(opcion) => opcion === "" || permitidos.includes(codigo_opcion(opcion))
		);
	}

	function actualizar_opciones_t(dialogo) {
		if (!dialogo) {
			return;
		}
		const r = dialogo.get_value("clasificacion");
		const s = dialogo.get_value("sector");
		const permitidas = opciones_t_para_r_y_s(r, s);
		const campo_t = dialogo.get_field("tipo_costo_gasto");
		if (!campo_t) {
			return;
		}
		campo_t.df.options = permitidas.join("\n");
		campo_t.refresh();
		const actual_t = dialogo.get_value("tipo_costo_gasto") || "";
		if (actual_t && !permitidas.includes(actual_t)) {
			dialogo.set_value("tipo_costo_gasto", "");
		}
	}

	function campos_dialogo({ con_casilla_proveedor = false, valores = {} } = {}) {
		const r_inicial = valores.clasificacion || "";
		const s_inicial = valores.sector || "";

		const campos = [
			{
				fieldname: "tipo_operacion",
				fieldtype: "Select",
				label: __("Tipo de operación (Q)"),
				options: OPCIONES_Q.join("\n"),
				default: valores.tipo_operacion || "",
				reqd: 1,
			},
			{
				fieldname: "clasificacion",
				fieldtype: "Select",
				label: __("Clasificación (R)"),
				options: OPCIONES_R.join("\n"),
				default: r_inicial,
				reqd: 1,
				onchange() {
					actualizar_opciones_t(this.layout);
				},
			},
			{
				fieldname: "sector",
				fieldtype: "Select",
				label: __("Sector (S)"),
				options: OPCIONES_S.join("\n"),
				default: s_inicial,
				reqd: 1,
				onchange() {
					actualizar_opciones_t(this.layout);
				},
			},
			{
				fieldname: "tipo_costo_gasto",
				fieldtype: "Select",
				label: __("Tipo de costo o gasto (T)"),
				options: opciones_t_para_r_y_s(r_inicial, s_inicial).join("\n"),
				default: valores.tipo_costo_gasto || "",
				reqd: 1,
			},
		];

		if (con_casilla_proveedor) {
			campos.push({
				fieldname: "guardar_en_proveedor",
				fieldtype: "Check",
				label: __("Usar para este proveedor en esta empresa"),
				default: 0,
			});
		}

		return campos;
	}

	ns.OPCION_NO_DEDUCIBLE = OPCION_NO_DEDUCIBLE;
	ns.OPCIONES_Q = OPCIONES_Q;
	ns.OPCIONES_R = OPCIONES_R;
	ns.OPCIONES_S = OPCIONES_S;
	ns.OPCIONES_T = OPCIONES_T;
	ns.codigo_opcion = codigo_opcion;
	ns.opciones_t_para_r_y_s = opciones_t_para_r_y_s;
	ns.actualizar_opciones_t = actualizar_opciones_t;
	ns.campos_dialogo = campos_dialogo;
})(kontaflow_sv.clasificacion_anexos);
