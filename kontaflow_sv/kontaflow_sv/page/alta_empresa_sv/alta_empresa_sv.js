frappe.pages["alta-empresa-sv"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Alta de empresa SV"),
		single_column: true,
	});

	wrapper.alta_empresa_sv = new kontaflow.AltaEmpresaSV(page);
};

frappe.pages["alta-empresa-sv"].refresh = function (wrapper) {
	wrapper.alta_empresa_sv?.sincronizar_desde_ruta();
};

frappe.provide("kontaflow");

const OPCIONES_MAPA_CLASE = [
	{ valor: "", etiqueta: () => __("— Sin elegir —") },
	{ valor: "Asset", etiqueta: () => __("Asset") },
	{ valor: "Liability", etiqueta: () => __("Liability") },
	{ valor: "Equity", etiqueta: () => __("Equity") },
	{ valor: "Expense", etiqueta: () => __("Expense") },
	{ valor: "Income", etiqueta: () => __("Income") },
	{ valor: "__EXCLUIR__", etiqueta: () => __("Excluir") },
];

const COLOR_ESTADO = {
	hecho: "green",
	pendiente: "orange",
	bloqueado: "gray",
};

const ETIQUETA_ESTADO = {
	hecho: () => __("Hecho"),
	pendiente: () => __("Pendiente"),
	bloqueado: () => __("Bloqueado"),
};

function escapar(valor) {
	return frappe.utils.escape_html(valor == null ? "" : String(valor));
}

function etiqueta_tipo_raiz(tipo) {
	return tipo ? __(tipo) : "—";
}

function insignia_estado(estado) {
	const color = COLOR_ESTADO[estado] || "gray";
	const etiqueta = ETIQUETA_ESTADO[estado] ? ETIQUETA_ESTADO[estado]() : estado;
	return `<span class="indicator-pill ${color}">${escapar(etiqueta)}</span>`;
}

function renderizar_advertencias(lista) {
	if (!lista || !lista.length) {
		return "";
	}
	const items = lista.map((texto) => `<li>${escapar(texto)}</li>`).join("");
	return `
		<div class="kf-alta-advertencias" role="alert">
			<strong>${escapar(__("Advertencias"))}</strong>
			<ul>${items}</ul>
		</div>
	`;
}

function renderizar_errores(lista) {
	if (!lista || !lista.length) {
		return "";
	}
	const items = lista.map((texto) => `<li>${escapar(texto)}</li>`).join("");
	return `
		<div class="kf-alta-errores" role="alert">
			<strong>${escapar(__("Errores"))}</strong>
			<ul>${items}</ul>
		</div>
	`;
}

kontaflow.AltaEmpresaSV = class AltaEmpresaSV {
	constructor(page) {
		this.page = page;
		this.company = "";
		this.estado = null;
		this.paso_activo = null;
		this.resaltar_papel = null;
		this.papeles_cache = null;
		this.campos_fiscales_cache = null;
		this._campos_fiscales_promesa = null;
		this.metodos_valuacion_cache = null;
		this._metodos_valuacion_promesa = null;
		this._abriendo_nueva_empresa = false;
		this._actualizando_selector = false;
		this._cargando_company = null;
		this._catalogo_estado = {
			file_url: "",
			file_name: "",
			selecciones: {},
		};

		this.$contenedor = $('<div class="kf-alta-contenedor"></div>').appendTo(this.page.main);
		this.configurar_cabecera();
		this.sincronizar_desde_ruta();
	}

	es_system_manager() {
		return Boolean(frappe.user && frappe.user.has_role("System Manager"));
	}

	configurar_cabecera() {
		this.campo_empresa = this.page.add_field({
			fieldname: "company",
			label: __("Empresa"),
			fieldtype: "Link",
			options: "Company",
			change: () => {
				if (this._actualizando_selector) {
					return;
				}
				const valor = (this.campo_empresa.get_value() || "").trim();
				this.seleccionar_empresa(valor, { actualizar_ruta: true, forzar: false });
			},
		});
		if (this.campo_empresa && this.campo_empresa.$wrapper) {
			this.campo_empresa.$wrapper.removeClass("col-md-2").addClass("kf-alta-selector-empresa");
		}

		if (this.es_system_manager()) {
			this.page.set_primary_action(__("Nueva empresa"), () => {
				this.abrir_dialogo_nueva_empresa();
			});
		}

		this.page.add_inner_button(__("Actualizar"), () => {
			if (this.company) {
				this.cargar_estado({ mantener_paso: true });
			} else {
				this.renderizar_vacio();
			}
		});
	}

	leer_empresa_de_ruta() {
		if (frappe.route_options && frappe.route_options.company) {
			const valor = String(frappe.route_options.company).trim();
			delete frappe.route_options.company;
			return valor;
		}
		const params = frappe.utils.get_query_params();
		return params && params.company ? String(params.company).trim() : "";
	}

	escribir_empresa_en_ruta(company) {
		const base = window.location.pathname;
		const destino = company ? `${base}?company=${encodeURIComponent(company)}` : base;
		if (`${window.location.pathname}${window.location.search}` !== destino) {
			window.history.replaceState(null, "", destino);
		}
	}

	sincronizar_desde_ruta() {
		const empresa_ruta = this.leer_empresa_de_ruta();
		if (empresa_ruta) {
			this.seleccionar_empresa(empresa_ruta, { actualizar_ruta: true, forzar: empresa_ruta !== this.company });
		} else if (!this.company) {
			this.renderizar_vacio();
		}
	}

	seleccionar_empresa(company, { actualizar_ruta = true, forzar = false } = {}) {
		const limpia = (company || "").trim();
		if (actualizar_ruta) {
			this.escribir_empresa_en_ruta(limpia);
		}
		if (this.campo_empresa && this.campo_empresa.get_value() !== limpia) {
			this._actualizando_selector = true;
			this.campo_empresa.set_value(limpia).finally(() => {
				this._actualizando_selector = false;
			});
		}
		if (!limpia) {
			this.company = "";
			this.estado = null;
			this.paso_activo = null;
			this.renderizar_vacio();
			return;
		}
		if (!forzar && limpia === this.company && this.estado) {
			return;
		}
		if (this._cargando_company === limpia) {
			return;
		}
		this.company = limpia;
		this.paso_activo = null;
		this.resaltar_papel = null;
		this._catalogo_estado = { file_url: "", file_name: "", selecciones: {} };
		this.cargar_estado({ mantener_paso: false });
	}

	async cargar_estado({ mantener_paso = false, ir_a_siguiente = false } = {}) {
		if (!this.company) {
			this.renderizar_vacio();
			return;
		}
		const empresa = this.company;
		this._cargando_company = empresa;
		this.$contenedor.html(`<div class="text-muted p-4">${escapar(__("Cargando estado del alta..."))}</div>`);

		try {
			const res = await frappe.call({
				method: "kontaflow_sv.api.estado_alta_empresa",
				type: "GET",
				args: { company: empresa },
			});
			if (this.company !== empresa) {
				return;
			}
			this.estado = res.message;
			const pasos = this.estado?.pasos || [];
			const mapa_pasos = Object.fromEntries(pasos.map((p) => [p.clave, p]));

			if (ir_a_siguiente) {
				this.paso_activo = this.estado.siguiente_paso || this.paso_activo || pasos[0]?.clave || null;
			} else if (
				!mantener_paso ||
				!this.paso_activo ||
				!mapa_pasos[this.paso_activo] ||
				mapa_pasos[this.paso_activo].estado === "bloqueado"
			) {
				this.paso_activo = this.estado.siguiente_paso || pasos[0]?.clave || null;
			}

			this.renderizar_layout();
		} catch {
			if (this.company === empresa) {
				this.estado = null;
				this.renderizar_vacio();
			}
		} finally {
			if (this._cargando_company === empresa) {
				this._cargando_company = null;
			}
		}
	}

	renderizar_vacio() {
		const boton_nueva = this.es_system_manager()
			? `<button class="btn btn-primary btn-sm mt-3" data-accion="nueva-empresa">${escapar(__("Nueva empresa"))}</button>`
			: "";
		const mensaje = this.es_system_manager()
			? __("Elija una empresa en el selector superior o cree una nueva para iniciar el alta guiada SV.")
			: __("Elija una empresa en el selector superior para ver y continuar su alta guiada SV.");

		this.$contenedor.html(`
			<div class="kf-alta-vacio">
				<h4>${escapar(__("Alta de empresa SV"))}</h4>
				<p class="text-muted mb-0">${escapar(mensaje)}</p>
				${boton_nueva}
			</div>
		`);
		this.$contenedor.find('[data-accion="nueva-empresa"]').on("click", () => {
			this.abrir_dialogo_nueva_empresa();
		});
	}

	renderizar_layout() {
		if (!this.estado) {
			this.renderizar_vacio();
			return;
		}
		const pasos = this.estado.pasos || [];
		const hechos = pasos.filter((p) => p.estado === "hecho").length;
		const total = pasos.length || 7;

		const items_html = pasos
			.map((paso, idx) => {
				const bloqueado = paso.estado === "bloqueado";
				const activo = paso.clave === this.paso_activo ? " activo" : "";
				return `
					<li class="kf-alta-paso-item">
						<button
							type="button"
							class="kf-alta-paso-btn${activo}"
							data-paso="${escapar(paso.clave)}"
							${bloqueado ? "disabled" : ""}
						>
							<span class="kf-alta-paso-titulo">${idx + 1}. ${escapar(__(paso.titulo))}</span>
							${insignia_estado(paso.estado)}
						</button>
					</li>
				`;
			})
			.join("");

		const completa_html = this.estado.completa
			? `<div class="kf-alta-completa">${escapar(__("Alta completa"))}</div>`
			: "";

		this.$contenedor.html(`
			<div class="kf-alta-layout">
				<aside class="kf-alta-sidebar">
					<ul class="kf-alta-lista-pasos">${items_html}</ul>
					<div class="kf-alta-avance">
						<div>${escapar(__("Avance: {0} de {1}", [hechos, total]))}</div>
						${completa_html}
					</div>
				</aside>
				<section class="kf-alta-panel"></section>
			</div>
		`);

		this.$contenedor.find(".kf-alta-paso-btn").on("click", (e) => {
			const clave = $(e.currentTarget).data("paso");
			const paso = pasos.find((p) => p.clave === clave);
			if (!paso || paso.estado === "bloqueado") {
				return;
			}
			this.paso_activo = clave;
			this.resaltar_papel = null;
			this.renderizar_layout();
		});

		const $panel = this.$contenedor.find(".kf-alta-panel");
		const paso_actual = pasos.find((p) => p.clave === this.paso_activo);
		if (paso_actual) {
			this.renderizar_panel_paso($panel, paso_actual);
		}
	}

	renderizar_panel_paso($panel, paso) {
		const detalle_html = paso.detalle
			? `<p class="kf-alta-detalle">${escapar(paso.detalle)}</p>`
			: `<p class="kf-alta-detalle">${escapar(__("Este paso está completado."))}</p>`;

		$panel.html(`
			<div class="kf-alta-panel-cabecera">
				<h4>${escapar(__(paso.titulo))}</h4>
				${insignia_estado(paso.estado)}
			</div>
			${detalle_html}
			${renderizar_advertencias(this.estado?.advertencias)}
			<div class="kf-alta-cuerpo-paso"></div>
		`);

		const $cuerpo = $panel.find(".kf-alta-cuerpo-paso");
		switch (paso.clave) {
			case "empresa":
				this.renderizar_paso_empresa($cuerpo);
				break;
			case "catalogo":
				this.renderizar_paso_catalogo($cuerpo);
				break;
			case "cuentas_enlace":
				this.renderizar_paso_cuentas_enlace($cuerpo);
				break;
			case "iva_credito":
				this.renderizar_paso_iva_credito($cuerpo);
				break;
			case "cuentas_operativas":
				this.renderizar_paso_cuentas_operativas($cuerpo);
				break;
			case "impuestos":
				this.renderizar_paso_impuestos($cuerpo);
				break;
			case "anio_fiscal":
				this.renderizar_paso_anio_fiscal($cuerpo, paso);
				break;
			default:
				$cuerpo.html(`<p class="text-muted">${escapar(__("Paso no reconocido."))}</p>`);
		}
	}

	// ------------------------------------------------------------------
	// Paso 1: Empresa (vista solo lectura + diálogo «Nueva empresa»)
	// ------------------------------------------------------------------

	async renderizar_paso_empresa($cuerpo) {
		const empresa = this.company;
		$cuerpo.html(`<div class="text-muted">${escapar(__("Cargando datos de la empresa..."))}</div>`);

		const campos = [
			"company_name",
			"abbr",
			"country",
			"default_currency",
			"tax_id",
			"kf_tipo_documento",
			"kf_nrc",
			"kf_actividad_economica",
			"kf_tipo_contribuyente",
			"kf_departamento",
			"kf_municipio",
			"kf_distrito",
			"enable_perpetual_inventory",
			"valuation_method",
			"kf_almacen_ventas",
		];

		try {
			const [res, metodos_valuacion] = await Promise.all([
				frappe.db.get_value("Company", empresa, campos),
				this.obtener_metodos_valuacion().catch(() => []),
			]);
			if (this.company !== empresa || this.paso_activo !== "empresa") {
				return;
			}
			const doc = res?.message || {};
			const etiqueta_metodo = (valor) => {
				if (!valor) {
					return "—";
				}
				const encontrado = metodos_valuacion.find((m) => m.valor === valor);
				return encontrado ? encontrado.etiqueta : valor;
			};
			const campos_catalogo = [
				"kf_tipo_documento",
				"kf_actividad_economica",
				"kf_departamento",
				"kf_municipio",
				"kf_distrito",
			];
			const nombres_catalogo = [...new Set(campos_catalogo.map((c) => doc[c]).filter(Boolean))];
			const etiquetas_catalogo = {};
			if (nombres_catalogo.length) {
				const registros = await new Promise((resolve) =>
					frappe.call({
						method: "frappe.desk.reportview.get_list",
						type: "GET",
						silent: true,
						args: {
							doctype: "KontaFlow Catalogo Hacienda",
							filters: { name: ["in", nombres_catalogo] },
							fields: ["name", "codigo", "descripcion"],
							limit: nombres_catalogo.length,
						},
						callback: (r) => resolve(r?.message || []),
						error: () => resolve([]),
						// Algunos manejadores de request.js (p. ej. 403 con «Not permitted») no llaman a
						// `error`; `always` se ejecuta siempre y, tras un éxito, el segundo resolve se ignora.
						always: () => resolve([]),
					})
				);
				if (this.company !== empresa || this.paso_activo !== "empresa") {
					return;
				}
				for (const reg of registros) {
					const codigo = reg.codigo ? String(reg.codigo).trim() : "";
					const descripcion = reg.descripcion ? String(reg.descripcion).trim() : "";
					if (codigo && descripcion) {
						etiquetas_catalogo[reg.name] = `${codigo} · ${descripcion}`;
					} else if (descripcion || codigo) {
						etiquetas_catalogo[reg.name] = descripcion || codigo;
					}
				}
			}
			const valor_catalogo = (campo) => {
				const valor = doc[campo];
				if (!valor) {
					return "—";
				}
				return etiquetas_catalogo[valor] || valor;
			};

			const filas = [
				[__("Nombre de la empresa"), doc.company_name || empresa],
				[__("Abreviatura"), doc.abbr || "—"],
				[__("País"), doc.country || "—"],
				[__("Moneda por defecto"), doc.default_currency || "—"],
				[__("NIT / DUI (Tax ID)"), doc.tax_id || "—"],
				[__("Tipo de documento de identificación"), valor_catalogo("kf_tipo_documento")],
				[__("NRC"), doc.kf_nrc || "—"],
				[__("Actividad económica"), valor_catalogo("kf_actividad_economica")],
				[__("Tipo de contribuyente"), doc.kf_tipo_contribuyente || "—"],
				[__("Departamento"), valor_catalogo("kf_departamento")],
				[__("Municipio"), valor_catalogo("kf_municipio")],
				[__("Distrito"), valor_catalogo("kf_distrito")],
				[__("Lleva inventario"), doc.enable_perpetual_inventory ? __("Sí") : __("No")],
			];
			if (doc.enable_perpetual_inventory) {
				filas.push([
					__("Método de valuación del inventario"),
					etiqueta_metodo(doc.valuation_method),
				]);
				filas.push([__("Almacén de ventas"), doc.kf_almacen_ventas || "—"]);
			}

			const tarjetas = filas
				.map(
					([etiqueta, valor]) => `
					<div class="kf-alta-dato-item">
						<div class="kf-alta-dato-etiqueta">${escapar(etiqueta)}</div>
						<div class="kf-alta-dato-valor">${escapar(valor)}</div>
					</div>
				`
				)
				.join("");

			const enlace_form = frappe.utils.get_form_link("Company", empresa, true, __("Abrir formulario de la empresa"));

			$cuerpo.html(`
				<div class="kf-alta-datos-empresa">${tarjetas}</div>
				<div class="kf-alta-acciones">
					<span class="btn btn-default btn-sm">${enlace_form}</span>
				</div>
			`);
		} catch {
			// El servidor ya mostró el error mediante frappe.msgprint.
		}
	}

	obtener_campos_fiscales() {
		if (this.campos_fiscales_cache) {
			return Promise.resolve(this.campos_fiscales_cache);
		}
		if (!this._campos_fiscales_promesa) {
			this._campos_fiscales_promesa = (async () => {
				try {
					const res = await frappe.call({
						method: "kontaflow_sv.api.definicion_campos_fiscales",
						type: "GET",
					});
					this.campos_fiscales_cache = res.message || [];
					return this.campos_fiscales_cache;
				} finally {
					this._campos_fiscales_promesa = null;
				}
			})();
		}
		return this._campos_fiscales_promesa;
	}

	obtener_metodos_valuacion() {
		if (this.metodos_valuacion_cache) {
			return Promise.resolve(this.metodos_valuacion_cache);
		}
		if (!this._metodos_valuacion_promesa) {
			this._metodos_valuacion_promesa = (async () => {
				try {
					const res = await frappe.call({
						method: "kontaflow_sv.api.metodos_valuacion_inventario",
						type: "GET",
					});
					this.metodos_valuacion_cache = res.message || [];
					return this.metodos_valuacion_cache;
				} finally {
					this._metodos_valuacion_promesa = null;
				}
			})();
		}
		return this._metodos_valuacion_promesa;
	}

	construir_campos_fiscales_dialogo(campos_fiscales, obtener_dialogo) {
		const dependientes_por_origen = {};
		for (const campo of campos_fiscales) {
			const origen = campo.filtro_dependiente?.campo_origen;
			if (origen) {
				if (!dependientes_por_origen[origen]) {
					dependientes_por_origen[origen] = [];
				}
				dependientes_por_origen[origen].push(campo.fieldname);
			}
		}

		const mitad = Math.ceil(campos_fiscales.length / 2);
		const salida = [];

		campos_fiscales.forEach((campo, idx) => {
			if (idx === mitad && campos_fiscales.length > 1) {
				salida.push({ fieldtype: "Column Break" });
			}

			const def = {
				fieldname: campo.fieldname,
				label: __(campo.label),
				fieldtype: campo.fieldtype,
			};

			if (campo.options != null) {
				def.options = campo.options;
			}
			if (campo.depends_on) {
				def.depends_on = `eval:doc.${campo.depends_on}`;
			}
			if (campo.filtros || campo.filtro_dependiente) {
				def.get_query = () => {
					const dialogo = obtener_dialogo();
					const filters = { ...(campo.filtros || {}) };
					const dep = campo.filtro_dependiente;
					if (dep) {
						const valor = dialogo?.get_value(dep.campo_origen) || "";
						let derivado = valor;
						if (valor === dep.valor_vacio) {
							derivado = "";
						} else if (dep.prefijo_a_quitar && valor.startsWith(dep.prefijo_a_quitar)) {
							derivado = valor.slice(dep.prefijo_a_quitar.length);
						}
						filters[dep.campo_filtro] = derivado;
					}
					return { filters };
				};
			}

			const dependientes = dependientes_por_origen[campo.fieldname];
			if (dependientes && dependientes.length) {
				def.onchange = () => {
					const dialogo = obtener_dialogo();
					for (const campo_dep of dependientes) {
						if (dialogo?.get_value(campo_dep)) {
							dialogo.set_value(campo_dep, "");
						}
					}
				};
			}

			salida.push(def);
		});

		return salida;
	}

	async abrir_dialogo_nueva_empresa() {
		if (!this.es_system_manager() || this._abriendo_nueva_empresa) {
			return;
		}
		this._abriendo_nueva_empresa = true;
		try {
			let campos_fiscales = [];
			let metodos_valuacion = [];
			try {
				[campos_fiscales, metodos_valuacion] = await Promise.all([
					this.obtener_campos_fiscales(),
					this.obtener_metodos_valuacion(),
				]);
			} catch {
				frappe.msgprint(__("No se pudo cargar el formulario de la empresa. Intente de nuevo."));
				return;
			}

			const etiqueta_metodo = (valor) => {
				if (!valor) {
					return "—";
				}
				const encontrado = metodos_valuacion.find((m) => m.valor === valor);
				return encontrado ? encontrado.etiqueta : valor;
			};
			const opciones_valuacion = [
				{ value: "", label: "" },
				...metodos_valuacion.map((m) => ({
					value: m.valor,
					label: m.etiqueta,
				})),
			];

			let dialogo = null;
			const campos_fiscales_ui = this.construir_campos_fiscales_dialogo(campos_fiscales, () => dialogo);

			dialogo = new frappe.ui.Dialog({
				title: __("Nueva empresa SV"),
				size: "large",
				fields: [
					{
						fieldname: "company_name",
						label: __("Nombre de la empresa"),
						fieldtype: "Data",
						reqd: 1,
					},
					{
						fieldname: "abbr",
						label: __("Abreviatura (opcional)"),
						fieldtype: "Data",
					},
					{
						fieldname: "tax_id",
						label: __("NIT / DUI (Tax ID)"),
						fieldtype: "Data",
					},
					{
						fieldtype: "Section Break",
						label: __("Datos fiscales SV"),
					},
					...campos_fiscales_ui,
					{
						fieldtype: "Section Break",
					},
					{
						fieldname: "lleva_inventario",
						label: __("Lleva inventario"),
						fieldtype: "Check",
						default: 0,
						onchange: () => {
							if (!dialogo?.get_value("lleva_inventario") && dialogo?.get_value("valuation_method")) {
								dialogo.set_value("valuation_method", "");
							}
						},
					},
					{
						fieldname: "valuation_method",
						label: __("Método de valuación del inventario"),
						fieldtype: "Select",
						options: opciones_valuacion,
						default: "",
						depends_on: "eval:doc.lleva_inventario",
						mandatory_depends_on: "eval:doc.lleva_inventario",
					},
					{
						fieldname: "vista_previa_html",
						fieldtype: "HTML",
					},
				],
				primary_action_label: __("Crear"),
				primary_action: () => {
					const datos = this.leer_datos_dialogo_empresa(dialogo, campos_fiscales);
					if (!datos.company_name) {
						frappe.msgprint(__("El nombre de la empresa es obligatorio."));
						return;
					}
					if (datos.lleva_inventario && !datos.valuation_method) {
						frappe.msgprint(__("Seleccione el método de valuación del inventario."));
						return;
					}
					const detalle_inventario = datos.lleva_inventario
						? `<br>${escapar(__("Método de valuación del inventario"))}: ${escapar(etiqueta_metodo(datos.valuation_method))}`
						: "";
					frappe.confirm(
						`${__("¿Desea crear la empresa «{0}»?", [escapar(datos.company_name)])}${detalle_inventario}`,
						async () => {
							try {
								const res = await frappe.call({
									method: "kontaflow_sv.api.crear_empresa_sv",
									args: { datos, confirmar: 1 },
									freeze: true,
									freeze_message: __("Creando empresa..."),
								});
								const salida = res.message;
								if (salida && salida.company) {
									dialogo.hide();
									frappe.show_alert({
										message: __("Empresa «{0}» creada.", [escapar(salida.company)]),
										indicator: "green",
									});
									if (Array.isArray(salida.advertencias) && salida.advertencias.length) {
										frappe.msgprint({
											title: __("Advertencias"),
											indicator: "orange",
											message: salida.advertencias.map((a) => escapar(a)).join("<br>"),
										});
									}
									this.seleccionar_empresa(salida.company, {
										actualizar_ruta: true,
										forzar: true,
									});
								}
							} catch {
								// Error del servidor mostrado por Frappe tal cual llega.
							}
						}
					);
				},
				secondary_action_label: __("Vista previa"),
				secondary_action: async () => {
					const datos = this.leer_datos_dialogo_empresa(dialogo, campos_fiscales);
					const $preview = dialogo.fields_dict.vista_previa_html.$wrapper;
					$preview.html(`<div class="text-muted">${escapar(__("Consultando vista previa..."))}</div>`);
					try {
						const res = await frappe.call({
							method: "kontaflow_sv.api.crear_empresa_sv",
							args: { datos, confirmar: 0 },
						});
						const salida = res.message || {};
						const datos_plan = salida.datos || {};
						const fila_valuacion = datos_plan.enable_perpetual_inventory
							? `<li>${escapar(__("Método de valuación del inventario"))}: ${escapar(etiqueta_metodo(datos_plan.valuation_method))}</li>`
							: "";
						const resumen = `
							<div class="kf-alta-preview">
								<div><strong>${escapar(__("Vista previa de la empresa"))}</strong></div>
								<ul class="mb-0 mt-2">
									<li>${escapar(__("Nombre"))}: ${escapar(datos_plan.company_name || "—")}</li>
									<li>${escapar(__("Abreviatura"))}: ${escapar(datos_plan.abbr || "—")}</li>
									<li>${escapar(__("País"))}: ${escapar(datos_plan.country || "—")}</li>
									<li>${escapar(__("Moneda"))}: ${escapar(datos_plan.default_currency || "—")}</li>
									<li>${escapar(__("Lleva inventario"))}: ${escapar(datos_plan.enable_perpetual_inventory ? __("Sí") : __("No"))}</li>
									${fila_valuacion}
								</ul>
								${renderizar_errores(salida.errores)}
							</div>
						`;
						$preview.html(resumen);
					} catch {
						$preview.empty();
					}
				},
			});

			dialogo.show();
		} finally {
			this._abriendo_nueva_empresa = false;
		}
	}

	leer_datos_dialogo_empresa(dialogo, campos_fiscales = []) {
		const v = dialogo.get_values(true) || {};
		const lleva_inventario = v.lleva_inventario ? 1 : 0;
		const datos = {
			company_name: (v.company_name || "").trim(),
			abbr: (v.abbr || "").trim(),
			tax_id: (v.tax_id || "").trim(),
			lleva_inventario,
		};
		if (lleva_inventario) {
			datos.valuation_method = (v.valuation_method || "").trim();
		}
		for (const campo of campos_fiscales) {
			datos[campo.fieldname] = (v[campo.fieldname] || "").trim();
		}
		return datos;
	}

	// ------------------------------------------------------------------
	// Paso 2: Catálogo de cuentas
	// ------------------------------------------------------------------

	renderizar_paso_catalogo($cuerpo) {
		const estado_cat = this._catalogo_estado;

		$cuerpo.html(`
			<div>
				<div class="mb-3">
					<button type="button" class="btn btn-default btn-sm" data-accion="subir-catalogo">
						${escapar(__("Subir catálogo Excel (.xls / .xlsx)"))}
					</button>
					<span class="ml-2 text-muted" data-campo="archivo-actual">
						${estado_cat.file_url ? escapar(estado_cat.file_name || estado_cat.file_url) : escapar(__("Ningún archivo cargado."))}
					</span>
				</div>
				<div data-area="mapa-clases"></div>
				<div class="kf-alta-acciones">
					<button type="button" class="btn btn-default btn-sm" data-accion="vista-previa-catalogo" ${estado_cat.file_url ? "" : "disabled"}>
						${escapar(__("Vista previa"))}
					</button>
					<button type="button" class="btn btn-primary btn-sm" data-accion="importar-catalogo" ${estado_cat.file_url ? "" : "disabled"}>
						${escapar(__("Importar"))}
					</button>
				</div>
				<div data-area="resultado-catalogo"></div>
			</div>
		`);

		const actualizar_botones = () => {
			const hay_archivo = Boolean(this._catalogo_estado.file_url);
			$cuerpo.find('[data-accion="vista-previa-catalogo"]').prop("disabled", !hay_archivo);
			$cuerpo.find('[data-accion="importar-catalogo"]').prop("disabled", !hay_archivo);
		};

		const leer_parametros_clases = () => {
			const mapa_clases = {};
			const excluir_clases = [];
			$cuerpo.find("select[data-clase]").each((_, el) => {
				const clase = String($(el).data("clase"));
				const valor = $(el).val();
				this._catalogo_estado.selecciones[clase] = valor;
				if (valor === "__EXCLUIR__") {
					excluir_clases.push(clase);
				} else if (valor) {
					mapa_clases[clase] = valor;
				}
			});
			return { mapa_clases, excluir_clases };
		};

		const renderizar_mapa_clases = (clases_encontradas) => {
			const $mapa = $cuerpo.find('[data-area="mapa-clases"]');
			if (!clases_encontradas || !clases_encontradas.length) {
				$mapa.empty();
				return;
			}
			const filas = clases_encontradas
				.map((item) => {
					const valor_actual = item.excluida
						? "__EXCLUIR__"
						: item.tiene_mapa && item.tipo_raiz
							? item.tipo_raiz
							: "";
					this._catalogo_estado.selecciones[item.clase] = valor_actual;
					const sin_mapa = !item.excluida && !item.tiene_mapa;
					const opciones = OPCIONES_MAPA_CLASE.filter((op) => op.valor !== "" || sin_mapa)
						.map((op) => {
							const sel = op.valor === valor_actual ? " selected" : "";
							return `<option value="${escapar(op.valor)}"${sel}>${escapar(op.etiqueta())}</option>`;
						})
						.join("");
					const alerta_sin_mapa = sin_mapa
						? ` <span class="indicator-pill orange">${escapar(__("Sin mapa"))}</span>`
						: "";
					return `
						<tr>
							<td><strong>${escapar(item.clase)}</strong>${alerta_sin_mapa}</td>
							<td>${escapar(item.nombre || "—")}</td>
							<td>${escapar(item.total_cuentas)}</td>
							<td>
								<select class="form-control input-sm" data-clase="${escapar(item.clase)}">
									${opciones}
								</select>
							</td>
						</tr>
					`;
				})
				.join("");

			$mapa.html(`
				<div class="mb-3">
					<label class="control-label">${escapar(__("Mapa de clases del archivo"))}</label>
					<table class="table table-bordered table-sm kf-alta-tabla">
						<thead>
							<tr>
								<th>${escapar(__("Clase"))}</th>
								<th>${escapar(__("Nombre"))}</th>
								<th>${escapar(__("Cuentas"))}</th>
								<th>${escapar(__("Tipo raíz"))}</th>
							</tr>
						</thead>
						<tbody>${filas}</tbody>
					</table>
				</div>
			`);
		};

		const renderizar_resultado = (salida) => {
			const $res = $cuerpo.find('[data-area="resultado-catalogo"]');
			const resumen = salida.resumen || {};
			renderizar_mapa_clases(resumen.clases_encontradas || []);

			const muestra_filas = (salida.muestra || [])
				.map(
					(c) => `
					<tr>
						<td>${escapar(c.codigo)}</td>
						<td>${escapar(c.nombre)}</td>
						<td>${escapar(c.es_grupo ? __("Grupo") : __("Detalle"))}</td>
						<td>${escapar(etiqueta_tipo_raiz(c.tipo_raiz))}</td>
					</tr>
				`
				)
				.join("");

			const tabla_muestra = muestra_filas
				? `
					<div class="mt-3">
						<strong>${escapar(__("Muestra de cuentas"))}</strong>
						<table class="table table-bordered table-sm kf-alta-tabla">
							<thead>
								<tr>
									<th>${escapar(__("Código"))}</th>
									<th>${escapar(__("Nombre"))}</th>
									<th>${escapar(__("Tipo"))}</th>
									<th>${escapar(__("Tipo raíz"))}</th>
								</tr>
							</thead>
							<tbody>${muestra_filas}</tbody>
						</table>
					</div>
				`
				: "";

			const estado_badge = salida.valido
				? `<span class="indicator-pill green">${escapar(__("Listo para importar"))}</span>`
				: `<span class="indicator-pill orange">${escapar(__("Con errores por corregir"))}</span>`;

			$res.html(`
				<div class="kf-alta-preview">
					<div class="d-flex justify-content-between align-items-center mb-2">
						<strong>${escapar(__("Vista previa del catálogo"))}</strong>
						${estado_badge}
					</div>
					<div>
						${escapar(__("Cuentas: {0} · Grupos: {1} · Detalle: {2}", [resumen.total_cuentas || 0, resumen.grupos || 0, resumen.detalle || 0]))}
					</div>
					${renderizar_errores(salida.errores)}
					${tabla_muestra}
				</div>
			`);
		};

		const ejecutar_vista_previa = async () => {
			if (!this._catalogo_estado.file_url) {
				frappe.msgprint(__("Suba primero un archivo Excel (.xls o .xlsx)."));
				return;
			}
			const { mapa_clases, excluir_clases } = leer_parametros_clases();
			try {
				const res = await frappe.call({
					method: "kontaflow_sv.api.importar_catalogo_cuentas",
					args: {
						company: this.company,
						file_url: this._catalogo_estado.file_url,
						mapa_clases,
						excluir_clases,
						confirmar: 0,
					},
					freeze: true,
					freeze_message: __("Analizando catálogo..."),
				});
				if (res.message) {
					renderizar_resultado(res.message);
				}
			} catch {
				// Error del servidor mostrado tal cual llega.
			}
		};

		$cuerpo.find('[data-accion="subir-catalogo"]').on("click", () => {
			new frappe.ui.FileUploader({
				make_attachments_public: 0,
				allow_toggle_private: false,
				allow_multiple: false,
				allow_web_link: false,
				allow_take_photo: false,
				restrictions: {
					allowed_file_types: [".xls", ".xlsx"],
				},
				on_success: (file_doc) => {
					this._catalogo_estado = {
						file_url: file_doc.file_url,
						file_name: file_doc.file_name || file_doc.file_url,
						selecciones: {},
					};
					$cuerpo
						.find('[data-campo="archivo-actual"]')
						.text(this._catalogo_estado.file_name);
					$cuerpo.find('[data-area="mapa-clases"]').empty();
					actualizar_botones();
					ejecutar_vista_previa();
				},
			});
		});

		$cuerpo.find('[data-accion="vista-previa-catalogo"]').on("click", ejecutar_vista_previa);

		$cuerpo.find('[data-accion="importar-catalogo"]').on("click", () => {
			if (!this._catalogo_estado.file_url) {
				frappe.msgprint(__("Suba primero un archivo Excel (.xls o .xlsx)."));
				return;
			}
			const { mapa_clases, excluir_clases } = leer_parametros_clases();
			frappe.confirm(
				__(
					"¿Desea importar el catálogo de cuentas para «{0}»? Esta acción reemplaza el catálogo de cuentas actual de la empresa.",
					[escapar(this.company)]
				),
				async () => {
					try {
						await frappe.call({
							method: "kontaflow_sv.api.importar_catalogo_cuentas",
							args: {
								company: this.company,
								file_url: this._catalogo_estado.file_url,
								mapa_clases,
								excluir_clases,
								confirmar: 1,
							},
							freeze: true,
							freeze_message: __("Importando catálogo de cuentas..."),
						});
						frappe.show_alert({
							message: __("Catálogo de cuentas importado."),
							indicator: "green",
						});
						this.cargar_estado({ mantener_paso: false, ir_a_siguiente: true });
					} catch {
						// Error del servidor mostrado tal cual llega.
					}
				}
			);
		});
	}

	// ------------------------------------------------------------------
	// Paso 3: Cuentas de enlace
	// ------------------------------------------------------------------

	async obtener_papeles_enlace() {
		if (this.papeles_cache) {
			return this.papeles_cache;
		}
		const res = await frappe.call({
			method: "kontaflow_sv.api.papeles_cuentas_enlace",
			type: "GET",
		});
		this.papeles_cache = res.message || [];
		return this.papeles_cache;
	}

	async renderizar_paso_cuentas_enlace($cuerpo) {
		const empresa = this.company;
		$cuerpo.html(`<div class="text-muted">${escapar(__("Cargando papeles y propuesta de cuentas..."))}</div>`);

		try {
			const [papeles, res_prop] = await Promise.all([
				this.obtener_papeles_enlace(),
				frappe.call({
					method: "kontaflow_sv.api.proponer_cuentas_enlace",
					type: "GET",
					args: { company: empresa },
				}),
			]);
			if (this.company !== empresa || this.paso_activo !== "cuentas_enlace") {
				return;
			}

			const datos_prop = res_prop.message || {};
			const actuales = datos_prop.actuales || {};
			const propuesta = datos_prop.propuesta || {};

			$cuerpo.html(`
				<p class="text-muted small mb-2">
					${escapar(__("Los papeles marcados con * son obligatorios. Si una cuenta no está asignada aún, se precarga la propuesta automática cuando existe un único candidato."))}
				</p>
				<table class="table table-bordered table-sm kf-alta-tabla">
					<thead>
						<tr>
							<th style="width: 30%;">${escapar(__("Papel"))}</th>
							<th style="width: 45%;">${escapar(__("Cuenta"))}</th>
							<th style="width: 25%;">${escapar(__("Estado"))}</th>
						</tr>
					</thead>
					<tbody data-area="filas-enlace"></tbody>
				</table>
				<div class="kf-alta-acciones">
					<button type="button" class="btn btn-default btn-sm" data-accion="vista-previa-enlace">
						${escapar(__("Vista previa"))}
					</button>
					<button type="button" class="btn btn-primary btn-sm" data-accion="aplicar-enlace">
						${escapar(__("Aplicar"))}
					</button>
				</div>
				<div data-area="resultado-enlace"></div>
			`);

			const $tbody = $cuerpo.find('[data-area="filas-enlace"]');
			const controles = {};

			for (const papel of papeles) {
				const actual = actuales[papel.clave] || "";
				const prop_info = propuesta[papel.clave] || {};
				const valor_propuesto = prop_info.propuesta || "";
				const valor_inicial = actual || valor_propuesto || "";
				const es_propuesto = !actual && Boolean(valor_propuesto);
				const resaltada = this.resaltar_papel === papel.clave ? " kf-alta-fila-resaltada" : "";

				const marca_req = papel.obligatorio
					? ' <span class="text-danger" title="' + escapar(__("Obligatorio")) + '">*</span>'
					: "";

				let nota_inicial = "";
				if (es_propuesto) {
					nota_inicial = `<span class="kf-alta-etiqueta-propuesto">${escapar(__("propuesto"))}</span>`;
				} else if (!actual && prop_info.candidatos && prop_info.candidatos.length > 1) {
					nota_inicial = `<span class="text-muted small">${escapar(prop_info.motivo || "")}</span>`;
				}

				const $tr = $(`
					<tr data-papel="${escapar(papel.clave)}" class="${resaltada}">
						<td>
							<div>${escapar(__(papel.etiqueta))}${marca_req}</div>
							<div class="text-muted small">${escapar((papel.tipos_raiz || []).map((t) => etiqueta_tipo_raiz(t)).join(", "))}</div>
						</td>
						<td class="kf-alta-celda-control"></td>
						<td data-celda="estado-papel">${nota_inicial}</td>
					</tr>
				`).appendTo($tbody);

				const $celda_control = $tr.find(".kf-alta-celda-control");
				const $celda_estado = $tr.find('[data-celda="estado-papel"]');

				const control = frappe.ui.form.make_control({
					parent: $celda_control,
					df: {
						fieldname: `kf_papel_${papel.clave}`,
						label: __(papel.etiqueta),
						fieldtype: "Link",
						options: "Account",
						get_query: () => ({
							filters: {
								company: empresa,
								is_group: 0,
								root_type:
									papel.tipos_raiz.length === 1
										? papel.tipos_raiz[0]
										: ["in", papel.tipos_raiz],
							},
						}),
						change: () => {
							const nuevo = (control.get_value() || "").trim();
							if (nuevo !== valor_propuesto) {
								$celda_estado.find(".kf-alta-etiqueta-propuesto").remove();
							}
						},
					},
					render_input: true,
				});
				control.refresh();
				if (valor_inicial) {
					control.set_value(valor_inicial);
				}
				controles[papel.clave] = control;
			}

			if (this.resaltar_papel) {
				const $fila = $tbody.find(`tr[data-papel="${this.resaltar_papel}"]`);
				if ($fila.length && $fila[0].scrollIntoView) {
					$fila[0].scrollIntoView({ behavior: "smooth", block: "center" });
				}
			}

			const recolectar_cuentas = () => {
				const cuentas = {};
				for (const papel of papeles) {
					const val = (controles[papel.clave]?.get_value() || "").trim();
					cuentas[papel.clave] = val || null;
				}
				return cuentas;
			};

			$cuerpo.find('[data-accion="vista-previa-enlace"]').on("click", async () => {
				const cuentas = recolectar_cuentas();
				const $res = $cuerpo.find('[data-area="resultado-enlace"]');
				try {
					const res = await frappe.call({
						method: "kontaflow_sv.api.aplicar_cuentas_enlace",
						args: { company: empresa, cuentas, confirmar: 0 },
						freeze: true,
						freeze_message: __("Validando cuentas de enlace..."),
					});
					const salida = res.message || {};
					const faltantes = salida.obligatorios_faltantes || [];
					const etiquetas_por_clave = Object.fromEntries(
						papeles.map((p) => [p.clave, __(p.etiqueta)])
					);
					const faltantes_etiquetas = faltantes.map(
						(clave) => etiquetas_por_clave[clave] || clave
					);
					const badge = salida.valido
						? `<span class="indicator-pill green">${escapar(__("Validación correcta"))}</span>`
						: `<span class="indicator-pill red">${escapar(__("Hay errores"))}</span>`;
					const aviso_faltantes = faltantes_etiquetas.length
						? renderizar_advertencias([
								__("Papeles obligatorios aún sin asignar: {0}", [faltantes_etiquetas.join(", ")]),
							])
						: "";
					$res.html(`
						<div class="kf-alta-preview">
							<div class="d-flex justify-content-between align-items-center mb-2">
								<strong>${escapar(__("Vista previa de cuentas de enlace"))}</strong>
								${badge}
							</div>
							${aviso_faltantes}
							${renderizar_errores(salida.errores)}
						</div>
					`);
				} catch {
					// Error del servidor mostrado tal cual llega.
				}
			});

			$cuerpo.find('[data-accion="aplicar-enlace"]').on("click", () => {
				const cuentas = recolectar_cuentas();
				frappe.confirm(
					__("¿Desea guardar las cuentas de enlace para «{0}»?", [escapar(empresa)]),
					async () => {
						try {
							await frappe.call({
								method: "kontaflow_sv.api.aplicar_cuentas_enlace",
								args: { company: empresa, cuentas, confirmar: 1 },
								freeze: true,
								freeze_message: __("Guardando cuentas de enlace..."),
							});
							frappe.show_alert({
								message: __("Cuentas de enlace guardadas."),
								indicator: "green",
							});
							this.cargar_estado({ mantener_paso: false, ir_a_siguiente: true });
						} catch {
							// Error del servidor mostrado tal cual llega.
						}
					}
				);
			});
		} catch {
			// Error del servidor mostrado tal cual llega.
		}
	}

	// ------------------------------------------------------------------
	// Paso 4: IVA crédito fiscal
	// ------------------------------------------------------------------

	renderizar_paso_iva_credito($cuerpo) {
		const empresa = this.company;

		$cuerpo.html(`
			<div>
				<div class="mb-3">
					<p class="mb-2">${escapar(__("Si la cuenta de IVA crédito fiscal ya existe en su catálogo, puede asignarla directamente en el paso de cuentas de enlace."))}</p>
					<button type="button" class="btn btn-default btn-sm" data-accion="usar-cuenta-existente">
						${escapar(__("Usar una cuenta existente"))}
					</button>
				</div>

				<div class="kf-alta-seccion">
					<h5>${escapar(__("Crear la cuenta"))}</h5>
					<div class="form-group" style="max-width: 420px;">
						<label class="control-label">${escapar(__("Forma de creación"))}</label>
						<select class="form-control input-sm" data-campo="forma-iva">
							<option value="mayor">${escapar(__("Cuenta de mayor (1106 / 1107)"))}</option>
							<option value="subcuenta">${escapar(__("Subcuenta bajo cuenta de grupo"))}</option>
						</select>
					</div>
					<div class="form-group d-none" style="max-width: 420px;" data-area="madre-iva"></div>
					<div class="kf-alta-acciones">
						<button type="button" class="btn btn-default btn-sm" data-accion="vista-previa-iva">
							${escapar(__("Vista previa"))}
						</button>
						<button type="button" class="btn btn-primary btn-sm" data-accion="crear-iva">
							${escapar(__("Crear"))}
						</button>
					</div>
					<div data-area="resultado-iva"></div>
				</div>
			</div>
		`);

		const $select_forma = $cuerpo.find('[data-campo="forma-iva"]');
		const $area_madre = $cuerpo.find('[data-area="madre-iva"]');

		const control_madre = frappe.ui.form.make_control({
			parent: $area_madre,
			df: {
				fieldname: "madre_iva",
				label: __("Cuenta madre (grupo)"),
				fieldtype: "Link",
				options: "Account",
				get_query: () => ({
					filters: {
						company: empresa,
						is_group: 1,
						root_type: "Asset",
						disabled: 0,
					},
				}),
			},
			render_input: true,
		});
		control_madre.refresh();

		$select_forma.on("change", () => {
			const es_subcuenta = $select_forma.val() === "subcuenta";
			$area_madre.toggleClass("d-none", !es_subcuenta);
		});

		$cuerpo.find('[data-accion="usar-cuenta-existente"]').on("click", () => {
			this.paso_activo = "cuentas_enlace";
			this.resaltar_papel = "iva_credito";
			this.renderizar_layout();
		});

		const obtener_args = (confirmar) => {
			const forma = $select_forma.val();
			const madre = forma === "subcuenta" ? (control_madre.get_value() || "").trim() || null : null;
			return { company: empresa, forma, madre, confirmar, asignar: 1 };
		};

		$cuerpo.find('[data-accion="vista-previa-iva"]').on("click", async () => {
			const $res = $cuerpo.find('[data-area="resultado-iva"]');
			try {
				const res = await frappe.call({
					method: "kontaflow_sv.api.crear_cuenta_iva_credito",
					args: obtener_args(0),
					freeze: true,
					freeze_message: __("Calculando propuesta de cuenta IVA crédito..."),
				});
				const salida = res.message || {};
				if (salida.ya_existe) {
					$res.html(`
						<div class="kf-alta-preview">
							<strong>${escapar(salida.mensaje || __("La cuenta ya existe."))}</strong>
							<div class="mt-2">${escapar(__("Cuenta"))}: ${escapar(salida.cuenta || "—")}</div>
							${renderizar_advertencias(salida.avisos)}
						</div>
					`);
					return;
				}
				const op = salida.opcion || {};
				$res.html(`
					<div class="kf-alta-preview">
						<strong>${escapar(__("Cuenta propuesta"))}</strong>
						<ul class="mb-0 mt-2">
							<li>${escapar(__("Código"))}: ${escapar(op.codigo || "—")}</li>
							<li>${escapar(__("Nombre"))}: ${escapar(op.nombre || "—")}</li>
							<li>${escapar(__("Cuenta madre"))}: ${escapar(op.madre || "—")}</li>
							<li>${escapar(__("Nombre en ERPNext"))}: ${escapar(salida.cuenta || op.nombre_cuenta_erpnext || "—")}</li>
						</ul>
						${renderizar_advertencias(salida.avisos)}
					</div>
				`);
			} catch {
				// Error del servidor mostrado tal cual llega.
			}
		});

		$cuerpo.find('[data-accion="crear-iva"]').on("click", () => {
			frappe.confirm(
				__("¿Desea crear la cuenta de IVA crédito fiscal y asignarla a «{0}»?", [escapar(empresa)]),
				async () => {
					try {
						const res = await frappe.call({
							method: "kontaflow_sv.api.crear_cuenta_iva_credito",
							args: obtener_args(1),
							freeze: true,
							freeze_message: __("Creando cuenta de IVA crédito fiscal..."),
						});
						const salida = res.message || {};
						if (salida.ya_existe) {
							frappe.msgprint(
								salida.mensaje ? escapar(salida.mensaje) : __("La cuenta ya existe.")
							);
						} else {
							frappe.show_alert({
								message: __("Cuenta «{0}» creada y asignada.", [escapar(salida.cuenta || "")]),
								indicator: "green",
							});
						}
						this.cargar_estado({ mantener_paso: false, ir_a_siguiente: true });
					} catch {
						// Error del servidor mostrado tal cual llega.
					}
				}
			);
		});
	}

	// ------------------------------------------------------------------
	// Paso 5: Cuentas operativas
	// ------------------------------------------------------------------

	renderizar_paso_cuentas_operativas($cuerpo) {
		const empresa = this.company;

		$cuerpo.html(`
			<div>
				<div class="form-group" style="max-width: 460px;" data-area="cuenta-redondeo"></div>
				<p class="text-muted small">
					${escapar(__("Opcional. Si se deja vacío, se usará la cuenta actual o «Gastos por clasificar»."))}
				</p>
				<div class="kf-alta-acciones">
					<button type="button" class="btn btn-default btn-sm" data-accion="vista-previa-operativas">
						${escapar(__("Vista previa"))}
					</button>
					<button type="button" class="btn btn-primary btn-sm" data-accion="aplicar-operativas">
						${escapar(__("Aplicar"))}
					</button>
				</div>
				<div data-area="resultado-operativas"></div>
			</div>
		`);

		const control_redondeo = frappe.ui.form.make_control({
			parent: $cuerpo.find('[data-area="cuenta-redondeo"]'),
			df: {
				fieldname: "cuenta_redondeo",
				label: __("Cuenta de redondeo"),
				fieldtype: "Link",
				options: "Account",
				get_query: () => ({
					filters: {
						company: empresa,
						is_group: 0,
						root_type: ["in", ["Expense", "Income"]],
					},
				}),
			},
			render_input: true,
		});
		control_redondeo.refresh();

		const obtener_cuenta_redondeo = () => (control_redondeo.get_value() || "").trim() || null;

		$cuerpo.find('[data-accion="vista-previa-operativas"]').on("click", async () => {
			const $res = $cuerpo.find('[data-area="resultado-operativas"]');
			try {
				const res = await frappe.call({
					method: "kontaflow_sv.api.aplicar_cuentas_operativas",
					args: {
						company: empresa,
						cuenta_redondeo: obtener_cuenta_redondeo(),
						confirmar: 0,
					},
					freeze: true,
					freeze_message: __("Calculando vista previa..."),
				});
				const salida = res.message || {};
				const ro = salida.round_off_account || {};
				const cc = salida.round_off_cost_center || {};
				const modos = salida.modos_pago || [];
				const colgantes = salida.filas_colgantes || [];

				const filas_mp = modos
					.map(
						(m) => `
						<tr>
							<td>${escapar(m.mode_of_payment)}</td>
							<td>${escapar(m.actual || "—")}</td>
							<td>${escapar(m.nuevo || "—")}</td>
							<td>${escapar(m.accion)}${m.motivo ? ` — ${escapar(m.motivo)}` : ""}</td>
						</tr>
					`
					)
					.join("");

				const colgantes_html = colgantes.length
					? `
						<div class="mt-3">
							<strong>${escapar(__("Filas colgantes que se eliminarán"))}</strong>
							<ul class="mb-0 mt-1">
								${colgantes
									.map(
										(f) =>
											`<li>${escapar(f.mode_of_payment)}: ${escapar(f.actual || __("(vacía)"))} — ${escapar(f.motivo || "")}</li>`
									)
									.join("")}
							</ul>
						</div>
					`
					: `<div class="mt-2 text-muted small">${escapar(__("No hay filas colgantes por eliminar."))}</div>`;

				$res.html(`
					<div class="kf-alta-preview">
						<strong>${escapar(__("Vista previa de cuentas operativas"))}</strong>
						<ul class="mt-2 mb-3">
							<li>
								<strong>${escapar(__("Cuenta de redondeo"))}:</strong>
								${escapar(ro.nuevo || "—")} (${escapar(ro.accion || "—")}${ro.origen ? `, ${escapar(ro.origen)}` : ""})
							</li>
							<li>
								<strong>${escapar(__("Centro de costo de redondeo"))}:</strong>
								${escapar(cc.nuevo || "—")} (${escapar(cc.accion || "—")})
							</li>
						</ul>
						<strong>${escapar(__("Modos de pago"))}</strong>
						<table class="table table-bordered table-sm kf-alta-tabla">
							<thead>
								<tr>
									<th>${escapar(__("Modo de pago"))}</th>
									<th>${escapar(__("Actual"))}</th>
									<th>${escapar(__("Nuevo"))}</th>
									<th>${escapar(__("Acción"))}</th>
								</tr>
							</thead>
							<tbody>${filas_mp}</tbody>
						</table>
						${colgantes_html}
						${renderizar_errores(salida.errores)}
					</div>
				`);
			} catch {
				// Error del servidor mostrado tal cual llega.
			}
		});

		$cuerpo.find('[data-accion="aplicar-operativas"]').on("click", () => {
			frappe.confirm(
				__("¿Desea aplicar las cuentas operativas y modos de pago para «{0}»?", [escapar(empresa)]),
				async () => {
					try {
						await frappe.call({
							method: "kontaflow_sv.api.aplicar_cuentas_operativas",
							args: {
								company: empresa,
								cuenta_redondeo: obtener_cuenta_redondeo(),
								confirmar: 1,
							},
							freeze: true,
							freeze_message: __("Aplicando cuentas operativas..."),
						});
						frappe.show_alert({
							message: __("Cuentas operativas aplicadas."),
							indicator: "green",
						});
						this.cargar_estado({ mantener_paso: false, ir_a_siguiente: true });
					} catch {
						// Error del servidor mostrado tal cual llega.
					}
				}
			);
		});
	}

	// ------------------------------------------------------------------
	// Paso 6: Plantillas de impuestos SV
	// ------------------------------------------------------------------

	renderizar_paso_impuestos($cuerpo) {
		const empresa = this.company;

		$cuerpo.html(`
			<div>
				<p class="text-muted">
					${escapar(__("Instala o actualiza las categorías de impuesto y plantillas SV de artículo, compra y venta para esta empresa."))}
				</p>
				<div class="kf-alta-acciones">
					<button type="button" class="btn btn-default btn-sm" data-accion="vista-previa-impuestos">
						${escapar(__("Vista previa"))}
					</button>
					<button type="button" class="btn btn-primary btn-sm" data-accion="aplicar-impuestos">
						${escapar(__("Aplicar"))}
					</button>
				</div>
				<div data-area="resultado-impuestos"></div>
			</div>
		`);

		const renderizar_lista_plantillas = (titulo, lista, incluir_motivo = false) => {
			if (!lista || !lista.length) {
				return "";
			}
			const items = lista
				.map((p) => {
					const motivo = incluir_motivo && p.motivo ? ` — ${escapar(p.motivo)}` : "";
					return `<li><strong>${escapar(p.titulo || p.name)}</strong> (${escapar(p.doctype)})${motivo}</li>`;
				})
				.join("");
			return `
				<div class="mt-2">
					<strong>${escapar(titulo)} (${lista.length})</strong>
					<ul class="mb-0 mt-1">${items}</ul>
				</div>
			`;
		};

		$cuerpo.find('[data-accion="vista-previa-impuestos"]').on("click", async () => {
			const $res = $cuerpo.find('[data-area="resultado-impuestos"]');
			try {
				const res = await frappe.call({
					method: "kontaflow_sv.api.instalar_impuestos_sv",
					args: { company: empresa, confirmar: 0 },
					freeze: true,
					freeze_message: __("Calculando plantillas de impuestos SV..."),
				});
				const salida = res.message || {};
				const cats = salida.categorias_crear || [];
				const cats_html = cats.length
					? `<div class="mt-2"><strong>${escapar(__("Categorías por crear"))}:</strong> ${escapar(cats.join(", "))}</div>`
					: "";

				$res.html(`
					<div class="kf-alta-preview">
						<strong>${escapar(__("Vista previa de impuestos SV"))}</strong>
						${cats_html}
						${renderizar_lista_plantillas(__("Plantillas que se crearán"), salida.crear)}
						${renderizar_lista_plantillas(__("Plantillas que se actualizarán"), salida.actualizar)}
						${renderizar_lista_plantillas(__("Plantillas sin cambios"), salida.sin_cambios)}
						${renderizar_lista_plantillas(__("Plantillas omitidas"), salida.omitidas, true)}
					</div>
				`);
			} catch {
				// Error del servidor mostrado tal cual llega.
			}
		});

		$cuerpo.find('[data-accion="aplicar-impuestos"]').on("click", () => {
			frappe.confirm(
				__("¿Desea instalar o actualizar las plantillas de impuestos SV para «{0}»?", [escapar(empresa)]),
				async () => {
					try {
						await frappe.call({
							method: "kontaflow_sv.api.instalar_impuestos_sv",
							args: { company: empresa, confirmar: 1 },
							freeze: true,
							freeze_message: __("Instalando impuestos SV..."),
						});
						frappe.show_alert({
							message: __("Plantillas de impuestos SV instaladas."),
							indicator: "green",
						});
						this.cargar_estado({ mantener_paso: false, ir_a_siguiente: true });
					} catch {
						// Error del servidor mostrado tal cual llega.
					}
				}
			);
		});
	}

	// ------------------------------------------------------------------
	// Paso 7: Año fiscal vigente (solo lectura)
	// ------------------------------------------------------------------

	renderizar_paso_anio_fiscal($cuerpo, paso) {
		if (paso.estado === "hecho") {
			$cuerpo.html(`
				<p class="text-muted mb-0">
					${escapar(__("Existe un año fiscal activo vigente para esta empresa."))}
				</p>
			`);
			return;
		}
		$cuerpo.html(
			renderizar_advertencias([
				__(
					"El año fiscal vigente lo configura el administrador del sistema, como parte de la configuración SV del sitio. Solicítele que complete esa configuración."
				),
			])
		);
	}
};
