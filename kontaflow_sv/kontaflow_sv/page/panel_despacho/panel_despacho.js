frappe.pages["panel-despacho"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Panel del despacho"),
		single_column: true,
	});

	wrapper.panel_despacho = new kontaflow.PanelDespacho(page);
};

frappe.pages["panel-despacho"].refresh = function (wrapper) {
	wrapper.panel_despacho?.sincronizar_desde_ruta();
};

frappe.provide("kontaflow");

const MESES_PANEL = [
	{ valor: "01", etiqueta: "Enero" },
	{ valor: "02", etiqueta: "Febrero" },
	{ valor: "03", etiqueta: "Marzo" },
	{ valor: "04", etiqueta: "Abril" },
	{ valor: "05", etiqueta: "Mayo" },
	{ valor: "06", etiqueta: "Junio" },
	{ valor: "07", etiqueta: "Julio" },
	{ valor: "08", etiqueta: "Agosto" },
	{ valor: "09", etiqueta: "Septiembre" },
	{ valor: "10", etiqueta: "Octubre" },
	{ valor: "11", etiqueta: "Noviembre" },
	{ valor: "12", etiqueta: "Diciembre" },
];

const OPCIONES_ANEXO_REPORTE = {
	"1": "1 - Ventas a contribuyentes",
	"2": "2 - Ventas a consumidor final",
	"3": "3 - Compras",
	"5": "5 - Compras a sujetos excluidos",
};

const COLOR_ESTADO_PERIODO = {
	Abierto: "blue",
	"En revisión": "orange",
	Declarado: "cyan",
	Cerrado: "green",
};

function escapar_panel(valor) {
	return frappe.utils.escape_html(valor == null ? "" : String(valor));
}

function mes_anterior_local() {
	const hoy = new Date();
	let anio = hoy.getFullYear();
	let mes = hoy.getMonth(); // 0-11, equivale al mes anterior en base 1-12
	if (mes === 0) {
		anio -= 1;
		mes = 12;
	}
	return `${anio}-${String(mes).padStart(2, "0")}`;
}

function normalizar_mes_cadena(valor) {
	if (!valor || typeof valor !== "string") {
		return "";
	}
	const coincidencia = valor.trim().match(/^(\d{4})-(\d{1,2})$/);
	if (!coincidencia) {
		return "";
	}
	const anio = parseInt(coincidencia[1], 10);
	const mes = parseInt(coincidencia[2], 10);
	if (anio < 1900 || anio > 9999 || mes < 1 || mes > 12) {
		return "";
	}
	return `${String(anio).padStart(4, "0")}-${String(mes).padStart(2, "0")}`;
}

function etiqueta_cantidad_advertencia(cantidad, singular, plural) {
	return `${cantidad} ${cantidad === 1 ? singular : plural}`;
}

kontaflow.PanelDespacho = class PanelDespacho {
	constructor(page) {
		this.page = page;
		this.mes_actual = "";
		this.datos = null;
		this.impuestos_por_empresa = {};
		this._cargando = false;
		this._error_carga = "";
		this._actualizando_selectores = false;
		this._id_carga = 0;

		this.$contenedor = $('<div class="kf-panel-contenedor"></div>').appendTo(this.page.main);
		this.configurar_cabecera();
		this.enlazar_eventos();
	}

	opciones_anio(anio_incluir) {
		const anio_base = new Date().getFullYear();
		const lista = [];
		for (let a = anio_base + 1; a >= anio_base - 5; a -= 1) {
			lista.push(String(a));
		}
		if (anio_incluir && !lista.includes(String(anio_incluir))) {
			lista.push(String(anio_incluir));
			lista.sort((a, b) => Number(b) - Number(a));
		}
		return lista;
	}

	configurar_cabecera() {
		const opciones_mes = MESES_PANEL.map((m) => ({
			value: m.valor,
			label: __(m.etiqueta),
		}));

		this.campo_mes = this.page.add_field({
			fieldname: "mes",
			label: __("Mes"),
			fieldtype: "Select",
			options: opciones_mes,
			change: () => {
				if (this._actualizando_selectores) {
					return;
				}
				this.aplicar_desde_selectores();
			},
		});

		this.campo_anio = this.page.add_field({
			fieldname: "anio",
			label: __("Año"),
			fieldtype: "Select",
			options: this.opciones_anio(),
			change: () => {
				if (this._actualizando_selectores) {
					return;
				}
				this.aplicar_desde_selectores();
			},
		});

		if (this.campo_mes?.$wrapper) {
			this.campo_mes.$wrapper.addClass("kf-panel-selector-mes");
		}
		if (this.campo_anio?.$wrapper) {
			this.campo_anio.$wrapper.addClass("kf-panel-selector-anio");
		}

		this.page.set_primary_action(__("Actualizar"), () => {
			this.cargar_panel(this.mes_actual, { actualizar_ruta: false });
		});
	}

	leer_mes_de_ruta() {
		if (frappe.route_options && frappe.route_options.mes) {
			const valor = normalizar_mes_cadena(String(frappe.route_options.mes));
			delete frappe.route_options.mes;
			if (valor) {
				return valor;
			}
		}
		const params = frappe.utils.get_query_params();
		if (params && params.mes) {
			return normalizar_mes_cadena(String(params.mes));
		}
		return "";
	}

	escribir_mes_en_ruta(mes) {
		const base = window.location.pathname;
		const destino = mes ? `${base}?mes=${encodeURIComponent(mes)}` : base;
		if (`${window.location.pathname}${window.location.search}` !== destino) {
			window.history.replaceState(null, "", destino);
		}
	}

	sincronizar_selectores(mes_cadena) {
		const [anio_str, mes_str] = mes_cadena.split("-");
		this._actualizando_selectores = true;
		try {
			const opciones = this.opciones_anio(anio_str);
			if (this.campo_anio) {
				this.campo_anio.df.options = opciones.join("\n");
				this.campo_anio.refresh();
				this.campo_anio.set_input(anio_str);
			}
			if (this.campo_mes) {
				this.campo_mes.set_input(mes_str);
			}
		} finally {
			this._actualizando_selectores = false;
		}
	}

	aplicar_desde_selectores() {
		const anio = (this.campo_anio?.get_value() || "").trim();
		const mes = (this.campo_mes?.get_value() || "").trim();
		const combinado = normalizar_mes_cadena(`${anio}-${mes}`);
		if (!combinado || combinado === this.mes_actual) {
			return;
		}
		this.cargar_panel(combinado, { actualizar_ruta: true });
	}

	sincronizar_desde_ruta() {
		const mes_ruta = this.leer_mes_de_ruta() || this.mes_actual || mes_anterior_local();
		this.cargar_panel(mes_ruta, { actualizar_ruta: true });
	}

	async cargar_panel(mes, { actualizar_ruta = true } = {}) {
		const mes_elegido = normalizar_mes_cadena(mes) || mes_anterior_local();
		this.mes_actual = mes_elegido;
		this.sincronizar_selectores(mes_elegido);
		if (actualizar_ruta) {
			this.escribir_mes_en_ruta(mes_elegido);
		}

		const id_carga = ++this._id_carga;
		this._cargando = true;
		this._error_carga = "";
		this.impuestos_por_empresa = {};
		this.renderizar();

		const url = `/api/method/kontaflow_sv.api.panel_despacho?mes=${encodeURIComponent(
			mes_elegido
		)}`;
		try {
			const respuesta = await fetch(url, {
				method: "GET",
				headers: { Accept: "application/json" },
			});
			if (id_carga !== this._id_carga) {
				return;
			}
			let cuerpo = null;
			try {
				cuerpo = await respuesta.json();
			} catch {
				cuerpo = null;
			}
			if (id_carga !== this._id_carga) {
				return;
			}
			if (respuesta.status === 401 && frappe.request?.handle_session_expiry?.(cuerpo)) {
				return;
			}
			if (!respuesta.ok || !cuerpo || !cuerpo.message) {
				throw new Error("panel_despacho_error");
			}
			const datos = cuerpo.message;
			this.datos = datos;
			this._cargando = false;
			if (datos?.mes && datos.mes !== this.mes_actual) {
				this.mes_actual = datos.mes;
				this.sincronizar_selectores(datos.mes);
				this.escribir_mes_en_ruta(datos.mes);
			}
			this.renderizar();
			this.cargar_impuestos_en_paralelo(id_carga, datos?.filas || []);
		} catch {
			if (id_carga !== this._id_carga) {
				return;
			}
			this._cargando = false;
			this._error_carga = __("No se pudo cargar el panel del despacho. Intente de nuevo.");
			this.renderizar();
		}
	}

	cargar_impuestos_en_paralelo(id_carga, filas) {
		for (const fila of filas) {
			if (!fila.tiene_periodo || !fila.periodo) {
				continue;
			}
			this.cargar_impuestos_fila(id_carga, fila);
		}
	}

	async cargar_impuestos_fila(id_carga, fila) {
		const url = `/api/method/kontaflow_sv.api.panel_despacho_impuestos?periodo=${encodeURIComponent(
			fila.periodo
		)}`;
		try {
			const respuesta = await fetch(url, {
				method: "GET",
				headers: { Accept: "application/json" },
			});
			if (id_carga !== this._id_carga) {
				return;
			}
			if (respuesta.status === 403) {
				this.impuestos_por_empresa[fila.company] = { estado: "sin_permiso" };
				this.actualizar_celdas_impuestos(fila);
				return;
			}
			if (!respuesta.ok) {
				this.impuestos_por_empresa[fila.company] = { estado: "error" };
				this.actualizar_celdas_impuestos(fila);
				return;
			}
			const cuerpo = await respuesta.json();
			if (id_carga !== this._id_carga) {
				return;
			}
			if (cuerpo && cuerpo.message) {
				this.impuestos_por_empresa[fila.company] = {
					estado: "listo",
					datos: cuerpo.message,
				};
			} else {
				this.impuestos_por_empresa[fila.company] = { estado: "error" };
			}
			this.actualizar_celdas_impuestos(fila);
		} catch {
			if (id_carga !== this._id_carga) {
				return;
			}
			this.impuestos_por_empresa[fila.company] = { estado: "error" };
			this.actualizar_celdas_impuestos(fila);
		}
	}

	actualizar_celdas_impuestos(fila) {
		const $fila = this.$contenedor
			.find("tr[data-company]")
			.filter((_, el) => el.getAttribute("data-company") === fila.company);
		if (!$fila.length) {
			return;
		}
		$fila.find('[data-celda="iva"]').html(this.renderizar_celda_iva(fila));
		$fila.find('[data-celda="anexos"]').html(this.renderizar_celda_anexos(fila));
	}

	renderizar_celda_periodo(fila) {
		if (!fila.tiene_periodo || !fila.periodo) {
			return `<span class="kf-panel-apagado">${escapar_panel(
				fila.periodo_estado || __("Sin movimientos en el mes")
			)}</span>`;
		}
		const color = COLOR_ESTADO_PERIODO[fila.periodo_estado] || "gray";
		return `<a href="#" class="kf-panel-enlace-pildora" data-accion="abrir_periodo" data-company="${escapar_panel(
			fila.company
		)}"><span class="indicator-pill ${color}">${escapar_panel(fila.periodo_estado)}</span></a>`;
	}

	renderizar_contador(cantidad, accion, company) {
		const numero = Number(cantidad || 0);
		if (numero <= 0) {
			return '<span class="kf-panel-cero">0</span>';
		}
		return `<a href="#" class="kf-panel-enlace kf-panel-numero" data-accion="${escapar_panel(
			accion
		)}" data-company="${escapar_panel(company)}">${numero}</a>`;
	}

	renderizar_celda_advertencias(fila) {
		const compras = Number(fila.advertencias_compra || 0);
		const ventas = Number(fila.advertencias_venta || 0);
		if (compras <= 0 && ventas <= 0) {
			return '<span class="kf-panel-cero">0</span>';
		}
		if (compras > 0 && ventas > 0) {
			const enlace_c = `<a href="#" class="kf-panel-enlace kf-panel-aviso" data-accion="advertencias_compra" data-company="${escapar_panel(
				fila.company
			)}">${escapar_panel(etiqueta_cantidad_advertencia(compras, __("compra"), __("compras")))}</a>`;
			const enlace_v = `<a href="#" class="kf-panel-enlace kf-panel-aviso" data-accion="advertencias_venta" data-company="${escapar_panel(
				fila.company
			)}">${escapar_panel(etiqueta_cantidad_advertencia(ventas, __("venta"), __("ventas")))}</a>`;
			return `${enlace_c} <span class="kf-panel-separador">·</span> ${enlace_v}`;
		}
		if (compras > 0) {
			return `<a href="#" class="kf-panel-enlace kf-panel-aviso kf-panel-numero" data-accion="advertencias_compra" data-company="${escapar_panel(
				fila.company
			)}">${compras}</a>`;
		}
		return `<a href="#" class="kf-panel-enlace kf-panel-aviso kf-panel-numero" data-accion="advertencias_venta" data-company="${escapar_panel(
			fila.company
		)}">${ventas}</a>`;
	}

	renderizar_celda_atrasados(fila) {
		const atrasados = fila.meses_atrasados || { al_dia: true, texto: __("Al día") };
		if (atrasados.al_dia) {
			return `<span class="kf-panel-apagado">${escapar_panel(
				atrasados.texto || __("Al día")
			)}</span>`;
		}
		return `<a href="#" class="kf-panel-enlace kf-panel-aviso" data-accion="meses_atrasados" data-company="${escapar_panel(
			fila.company
		)}">${escapar_panel(atrasados.texto)}</a>`;
	}

	renderizar_celda_iva(fila) {
		if (!fila.tiene_periodo || !fila.periodo) {
			return '<span class="kf-panel-apagado">—</span>';
		}
		const estado = this.impuestos_por_empresa[fila.company];
		if (!estado) {
			return `<span class="kf-panel-calculando">${escapar_panel(__("Calculando…"))}</span>`;
		}
		if (estado.estado === "sin_permiso") {
			return '<span class="kf-panel-apagado">—</span>';
		}
		if (estado.estado !== "listo" || !estado.datos) {
			return `<span class="kf-panel-apagado">${escapar_panel(__("No disponible"))}</span>`;
		}
		const clase = estado.datos.iva_nivel === "bloqueo" ? "kf-panel-bloqueo" : "";
		return `<a href="#" class="kf-panel-enlace ${clase}" data-accion="abrir_periodo" data-company="${escapar_panel(
			fila.company
		)}">${escapar_panel(estado.datos.iva_texto || "—")}</a>`;
	}

	renderizar_celda_anexos(fila) {
		if (!fila.tiene_periodo || !fila.periodo) {
			return '<span class="kf-panel-apagado">—</span>';
		}
		const estado = this.impuestos_por_empresa[fila.company];
		if (!estado) {
			return `<span class="kf-panel-calculando">${escapar_panel(__("Calculando…"))}</span>`;
		}
		if (estado.estado === "sin_permiso") {
			return '<span class="kf-panel-apagado">—</span>';
		}
		if (estado.estado !== "listo" || !estado.datos) {
			return `<span class="kf-panel-apagado">${escapar_panel(__("No disponible"))}</span>`;
		}
		const clase = estado.datos.anexos_nivel === "bloqueo" ? "kf-panel-bloqueo" : "";
		return `<a href="#" class="kf-panel-enlace ${clase}" data-accion="abrir_anexos" data-company="${escapar_panel(
			fila.company
		)}">${escapar_panel(estado.datos.anexos_texto || "—")}</a>`;
	}

	renderizar() {
		if (this._cargando) {
			this.$contenedor.html(`
				<div class="kf-panel-estado text-muted">
					${escapar_panel(__("Cargando empresas del despacho…"))}
				</div>
			`);
			return;
		}

		if (this._error_carga) {
			this.$contenedor.html(`
				<div class="kf-panel-estado kf-panel-bloqueo" role="alert">
					${escapar_panel(this._error_carga)}
				</div>
			`);
			return;
		}

		const filas = this.datos?.filas || [];
		if (!filas.length) {
			this.$contenedor.html(`
				<div class="kf-panel-estado text-muted">
					${escapar_panel(
						__("No tiene empresas asignadas. Pida acceso a la administración del despacho.")
					)}
				</div>
			`);
			return;
		}

		const cuerpo = filas
			.map((fila) => {
				return `
					<tr data-company="${escapar_panel(fila.company)}">
						<td class="kf-panel-col-empresa">
							<a href="#" class="kf-panel-enlace kf-panel-empresa" data-accion="abrir_empresa" data-company="${escapar_panel(
								fila.company
							)}">${escapar_panel(fila.company_name || fila.company)}</a>
						</td>
						<td class="kf-panel-col-periodo">${this.renderizar_celda_periodo(fila)}</td>
						<td class="text-right kf-panel-col-num">${this.renderizar_contador(
							fila.compras_por_revisar,
							"compras_por_revisar",
							fila.company
						)}</td>
						<td class="text-right kf-panel-col-num">${this.renderizar_contador(
							fila.compras_por_contabilizar,
							"compras_por_contabilizar",
							fila.company
						)}</td>
						<td class="text-right kf-panel-col-num">${this.renderizar_contador(
							fila.ventas_por_revisar,
							"ventas_por_revisar",
							fila.company
						)}</td>
						<td class="text-right kf-panel-col-num">${this.renderizar_contador(
							fila.ventas_por_contabilizar,
							"ventas_por_contabilizar",
							fila.company
						)}</td>
						<td class="text-right kf-panel-col-num">${this.renderizar_celda_advertencias(fila)}</td>
						<td class="kf-panel-col-atrasados">${this.renderizar_celda_atrasados(fila)}</td>
						<td class="text-right kf-panel-col-iva" data-celda="iva">${this.renderizar_celda_iva(fila)}</td>
						<td class="kf-panel-col-anexos" data-celda="anexos">${this.renderizar_celda_anexos(fila)}</td>
					</tr>
				`;
			})
			.join("");

		const titulo_mes = this.datos?.titulo_mes || this.mes_actual;
		const total_empresas = filas.length;
		const resumen_empresas =
			total_empresas === 1
				? __("1 empresa")
				: __("{0} empresas", [total_empresas]);

		this.$contenedor.html(`
			<div class="kf-panel-barra-resumen text-muted">
				<span>${escapar_panel(titulo_mes)} · ${escapar_panel(resumen_empresas)}</span>
			</div>
			<div class="kf-panel-tabla-envoltura">
				<table class="table table-hover kf-panel-tabla">
					<thead>
						<tr>
							<th class="kf-panel-col-empresa">${escapar_panel(__("Empresa"))}</th>
							<th class="kf-panel-col-periodo">${escapar_panel(__("Período"))}</th>
							<th class="text-right kf-panel-col-num">${escapar_panel(__("Compras"))}<br>${escapar_panel(__("por revisar"))}</th>
							<th class="text-right kf-panel-col-num">${escapar_panel(__("Compras por"))}<br>${escapar_panel(__("contabilizar"))}</th>
							<th class="text-right kf-panel-col-num">${escapar_panel(__("Ventas"))}<br>${escapar_panel(__("por revisar"))}</th>
							<th class="text-right kf-panel-col-num">${escapar_panel(__("Ventas por"))}<br>${escapar_panel(__("contabilizar"))}</th>
							<th class="text-right kf-panel-col-num">${escapar_panel(__("Con"))}<br>${escapar_panel(__("advertencias"))}</th>
							<th class="kf-panel-col-atrasados">${escapar_panel(__("Meses"))}<br>${escapar_panel(__("atrasados"))}</th>
							<th class="text-right kf-panel-col-iva">${escapar_panel(__("IVA"))}<br>${escapar_panel(__("del mes"))}</th>
							<th class="kf-panel-col-anexos">${escapar_panel(__("Anexos"))}</th>
						</tr>
					</thead>
					<tbody>${cuerpo}</tbody>
				</table>
			</div>
		`);
	}

	obtener_fila(company) {
		const filas = this.datos?.filas || [];
		return filas.find((f) => f.company === company) || null;
	}

	enlazar_eventos() {
		this.$contenedor.on("click", "[data-accion]", (evento) => {
			evento.preventDefault();
			const $el = $(evento.currentTarget);
			const accion = $el.attr("data-accion");
			const company = $el.attr("data-company");
			const fila = this.obtener_fila(company);
			if (!fila) {
				return;
			}
			this.ejecutar_accion(accion, fila);
		});
	}

	async ejecutar_accion(accion, fila) {
		if (accion === "abrir_empresa") {
			frappe.set_route("Form", "Company", fila.company);
			return;
		}
		if (
			fila.company &&
			frappe.session?.user !== "Administrator" &&
			window.kontaflow?.espacio_trabajo?.fijar_empresa &&
			window.kontaflow.espacio_trabajo.empresa_activa() !== fila.company
		) {
			try {
				await window.kontaflow.espacio_trabajo.fijar_empresa(fila.company, {
					recargar: false,
				});
			} catch {
				return;
			}
		}
		if (accion === "abrir_periodo" && fila.periodo) {
			frappe.set_route("Form", "KontaFlow Periodo", fila.periodo);
			return;
		}
		if (accion === "compras_por_revisar" && fila.periodo) {
			frappe.route_options = {
				company: fila.company,
				periodo: fila.periodo,
				estado: ["in", ["Recibido", "En revisión"]],
			};
			frappe.set_route("List", "KontaFlow DTE Compra");
			return;
		}
		if (accion === "compras_por_contabilizar" && fila.periodo) {
			frappe.route_options = {
				company: fila.company,
				periodo: fila.periodo,
				estado: "Aprobado",
			};
			frappe.set_route("List", "KontaFlow DTE Compra");
			return;
		}
		if (accion === "ventas_por_revisar" && fila.periodo) {
			frappe.route_options = {
				company: fila.company,
				periodo: fila.periodo,
				estado: ["in", ["Recibido", "En revisión"]],
			};
			frappe.set_route("List", "KontaFlow DTE Venta");
			return;
		}
		if (accion === "ventas_por_contabilizar" && fila.periodo) {
			frappe.route_options = {
				company: fila.company,
				periodo: fila.periodo,
				estado: "Aprobado",
			};
			frappe.set_route("List", "KontaFlow DTE Venta");
			return;
		}
		if (accion === "advertencias_compra" && fila.periodo) {
			frappe.route_options = {
				company: fila.company,
				periodo: fila.periodo,
				estado: ["not in", ["Contabilizado", "Descartado"]],
				advertencias: ["is", "set"],
			};
			frappe.set_route("List", "KontaFlow DTE Compra");
			return;
		}
		if (accion === "advertencias_venta" && fila.periodo) {
			frappe.route_options = {
				company: fila.company,
				periodo: fila.periodo,
				estado: ["not in", ["Contabilizado", "Descartado"]],
				advertencias: ["is", "set"],
			};
			frappe.set_route("List", "KontaFlow DTE Venta");
			return;
		}
		if (accion === "meses_atrasados") {
			const opciones = {
				company: fila.company,
				estado: ["in", ["Abierto", "En revisión", "Declarado"]],
			};
			if (this.datos?.fecha_inicio_mes) {
				opciones.fecha_inicio = ["<", this.datos.fecha_inicio_mes];
			}
			frappe.route_options = opciones;
			frappe.set_route("List", "KontaFlow Periodo");
			return;
		}
		if (accion === "abrir_anexos" && fila.periodo) {
			const opciones = {
				company: fila.company,
				periodo: fila.periodo,
			};
			const imp = this.impuestos_por_empresa[fila.company]?.datos;
			const num_error = imp?.primer_anexo_con_errores;
			if (num_error && OPCIONES_ANEXO_REPORTE[num_error]) {
				opciones.anexo = OPCIONES_ANEXO_REPORTE[num_error];
			}
			frappe.route_options = opciones;
			frappe.set_route("query-report", "Anexos del F-07");
		}
	}
};
