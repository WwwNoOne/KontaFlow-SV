// Bandeja de compras (lista de KontaFlow DTE Compra).
// Muestra indicadores por estado, origen de clasificación, marcas de advertencias y fuera de período,
// sustituye «Agregar» por «Subir DTE», ofrece acciones en lote y un estado vacío con acciones.

const COLORES_ESTADO_BANDEJA = {
	Recibido: "gray",
	"En revisión": "blue",
	Aprobado: "cyan",
	Contabilizado: "green",
	Descartado: "darkgrey",
};

const ETIQUETAS_TIPO_DTE = {
	"03": "03 · CCF",
	"05": "05 · NC",
	"06": "06 · ND",
	"14": "14 · FSE",
};

const MAX_DTE_LOTE_SELECCION = 500;
const MAX_DTE_LOTE_TANDA = 10;

const RESULTADOS_LOTE_APROBACION = [
	{ clave: "contabilizado", etiqueta: "Contabilizado", plural: "Contabilizados: {0}", color: "green" },
	{ clave: "omitido", etiqueta: "Omitido", plural: "Omitidos: {0}", color: "gray" },
	{ clave: "rechazado", etiqueta: "Rechazado", plural: "Rechazados: {0}", color: "orange" },
	{ clave: "error", etiqueta: "Error", plural: "Errores: {0}", color: "red" },
];

const RESULTADOS_LOTE_CLASIFICACION = [
	{ clave: "clasificado", etiqueta: "Clasificado", plural: "Clasificados: {0}", color: "green" },
	{ clave: "sin_cambios", etiqueta: "Sin cambios", plural: "Sin cambios: {0}", color: "blue" },
	{ clave: "omitido", etiqueta: "Omitido", plural: "Omitidos: {0}", color: "gray" },
	{ clave: "rechazado", etiqueta: "Rechazado", plural: "Rechazados: {0}", color: "orange" },
	{ clave: "error", etiqueta: "Error", plural: "Errores: {0}", color: "red" },
];

function escapar_html(valor) {
	return frappe.utils.escape_html(valor == null ? "" : String(valor));
}

function usuario_puede_contabilizar_dte() {
	return (
		frappe.session.user === "Administrator" ||
		frappe.user.has_role("Accounts User") ||
		frappe.user.has_role("Accounts Manager") ||
		frappe.user.has_role("System Manager")
	);
}

function usuario_puede_revisar_dte() {
	return usuario_puede_contabilizar_dte() || frappe.user.has_role("Auxiliar KontaFlow");
}

function extraer_mensaje_error_tanda(err, mensaje_respaldo) {
	const server_messages = err?.responseJSON?._server_messages || err?._server_messages;
	if (window.kontaflow?.decodificar_mensajes_servidor && server_messages) {
		const mensajes = window.kontaflow.decodificar_mensajes_servidor(server_messages);
		if (mensajes.length) {
			return mensajes.join(" ");
		}
	}
	return (
		mensaje_respaldo ||
		__(
			"Se detuvo la operación en lote por un error de comunicación o de permisos. Se muestra lo procesado hasta este momento."
		)
	);
}

function renderizar_progreso_lote(procesados, total) {
	const porcentaje = total > 0 ? Math.round((procesados / total) * 100) : 0;
	return (
		`<div class="kf-lote-progreso">` +
		`<p class="mb-2" data-campo="kf-lote-progreso-texto">${escapar_html(
			__("Procesando {0} de {1} DTE...", [procesados, total])
		)}</p>` +
		`<div class="progress">` +
		`<div class="progress-bar" role="progressbar" data-campo="kf-lote-progreso-barra" ` +
		`style="width: ${porcentaje}%" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${porcentaje}"></div>` +
		`</div>` +
		`</div>`
	);
}

function insignia_resultado_lote(resultado, mapa_resultados) {
	const info = mapa_resultados[resultado] || {
		etiqueta: resultado || "",
		color: "gray",
	};
	return `<span class="indicator-pill ${info.color}">${escapar_html(__(info.etiqueta))}</span>`;
}

function celda_control_dte(fila) {
	const etiqueta_control = fila.numero_control || fila.dte || "";
	return fila.dte
		? frappe.utils.get_form_link(
				"KontaFlow DTE Compra",
				fila.dte,
				true,
				escapar_html(etiqueta_control)
			)
		: escapar_html(etiqueta_control);
}

function celda_texto_o_guion(valor) {
	return valor ? escapar_html(valor) : '<span class="text-muted">—</span>';
}

function construir_columnas_lote(mapa_resultados, columnas_intermedias) {
	return [
		{
			etiqueta: __("Número de control"),
			th_attr: 'style="white-space: nowrap"',
			td_attr: 'style="white-space: nowrap"',
			render: (fila) => celda_control_dte(fila),
		},
		{
			etiqueta: __("Proveedor"),
			th_attr: "",
			td_attr: "",
			render: (fila) => celda_texto_o_guion(fila.proveedor),
		},
		{
			etiqueta: __("Resultado"),
			th_attr: "",
			td_attr: 'class="text-nowrap"',
			render: (fila) => insignia_resultado_lote(fila.resultado, mapa_resultados),
		},
		...(columnas_intermedias || []),
		{
			etiqueta: __("Motivo"),
			th_attr: 'style="min-width: 22rem"',
			td_attr: 'style="min-width: 22rem"',
			render: (fila) => celda_texto_o_guion(fila.motivo),
		},
	];
}

function construir_columnas_aprobacion(mapa_resultados) {
	return construir_columnas_lote(mapa_resultados, [
		{
			etiqueta: __("Factura"),
			th_attr: "",
			td_attr: 'class="text-nowrap"',
			render: (fila) =>
				fila.factura
					? frappe.utils.get_form_link(
							"Purchase Invoice",
							fila.factura,
							true,
							escapar_html(fila.factura)
						)
					: '<span class="text-muted">—</span>',
		},
	]);
}

function construir_columnas_clasificacion(mapa_resultados) {
	return construir_columnas_lote(mapa_resultados, [
		{
			etiqueta: __("Clasificación"),
			th_attr: 'style="white-space: nowrap"',
			td_attr: 'class="text-nowrap"',
			render: (fila) => celda_texto_o_guion(fila.clasificacion),
		},
		{
			etiqueta: __("Origen"),
			th_attr: 'style="white-space: nowrap"',
			td_attr: 'class="text-nowrap"',
			render: (fila) => celda_texto_o_guion(fila.origen ? __(fila.origen) : ""),
		},
	]);
}

function renderizar_resumen_lote(resultados, error_tanda, config) {
	const filas = Array.isArray(resultados) ? resultados : [];
	const definiciones = config.resultados || RESULTADOS_LOTE_APROBACION;
	const mapa_resultados = {};
	for (const def of definiciones) {
		mapa_resultados[def.clave] = def;
	}
	const columnas = config.construir_columnas(mapa_resultados);

	const alerta_error = error_tanda
		? `<div class="alert alert-danger mb-3" role="alert">${escapar_html(error_tanda)}</div>`
		: "";

	const contadores_html =
		`<div class="d-flex flex-wrap mb-3" style="gap: 8px;">` +
		definiciones
			.map((def) => {
				const total = filas.filter((f) => f.resultado === def.clave).length;
				return `<span class="indicator-pill ${def.color}">${escapar_html(
					__(def.plural, [total])
				)}</span>`;
			})
			.join("") +
		`</div>`;

	const cuerpo_html = filas.length
		? filas
				.map(
					(fila) =>
						`<tr>` +
						columnas
							.map((col) => `<td ${col.td_attr}>${col.render(fila)}</td>`)
							.join("") +
						`</tr>`
				)
				.join("")
		: `<tr><td colspan="${columnas.length}" class="text-muted">${escapar_html(
				__("No se procesó ningún DTE.")
			)}</td></tr>`;

	const encabezados_html = columnas
		.map((col) => `<th ${col.th_attr}>${escapar_html(col.etiqueta)}</th>`)
		.join("");

	return (
		`${alerta_error}` +
		`${contadores_html}` +
		`<div style="max-height: 55vh; overflow-y: auto; overflow-x: auto;">` +
		`<table class="table table-bordered table-sm mb-0">` +
		`<thead><tr>${encabezados_html}</tr></thead>` +
		`<tbody>${cuerpo_html}</tbody>` +
		`</table>` +
		`</div>`
	);
}

async function ejecutar_lote(listview, dtes, config) {
	listview._kf_ejecutando_lote = true;

	let dialogo;
	try {
		dialogo = new frappe.ui.Dialog({
			title: escapar_html(config.titulo),
			size: "extra-large",
			static: true,
			fields: [
				{
					fieldname: "contenido_lote",
					fieldtype: "HTML",
				},
			],
			primary_action_label: __("Cerrar"),
			primary_action() {
				dialogo.hide();
			},
			on_hide() {
				listview.refresh();
			},
		});

		const $wrapper = dialogo.fields_dict.contenido_lote.$wrapper;
		$wrapper.html(renderizar_progreso_lote(0, dtes.length));
		dialogo.get_primary_btn().prop("disabled", true);
		dialogo.show();
		dialogo.get_close_btn().hide();

		const resultados = [];
		let procesados = 0;
		let error_tanda = "";

		try {
			for (let i = 0; i < dtes.length; i += MAX_DTE_LOTE_TANDA) {
				const tanda = dtes.slice(i, i + MAX_DTE_LOTE_TANDA);
				const res = await frappe.call({
					method: config.metodo,
					type: "POST",
					args: Object.assign({}, config.args_fijos || {}, { dtes: tanda }),
					silent: true,
				});
				const filas = Array.isArray(res?.message) ? res.message : [];
				resultados.push(...filas);
				procesados = Math.min(dtes.length, procesados + tanda.length);
				$wrapper.html(renderizar_progreso_lote(procesados, dtes.length));
			}
		} catch (err) {
			error_tanda = extraer_mensaje_error_tanda(err, config.mensaje_error_tanda);
		} finally {
			$wrapper.html(renderizar_resumen_lote(resultados, error_tanda, config));
			dialogo.get_primary_btn().prop("disabled", false);
			dialogo.get_close_btn().show();
		}
	} finally {
		listview._kf_ejecutando_lote = false;
	}
}

function confirmar_lote(listview, mensaje, al_confirmar) {
	listview._kf_ejecutando_lote = true;
	try {
		frappe.confirm(
			mensaje,
			() => {
				try {
					al_confirmar();
				} catch (err) {
					// Si falla antes de que ejecutar_lote tome la guarda (p. ej. al ocultar un diálogo).
					listview._kf_ejecutando_lote = false;
					throw err;
				}
			},
			() => {
				listview._kf_ejecutando_lote = false;
			}
		);
	} catch (err) {
		listview._kf_ejecutando_lote = false;
		throw err;
	}
}

function ajustar_cabecera_proveedor(listview) {
	// «Emisor» (nombre según el DTE) y no «Proveedor», para no repetir la cabecera de la
	// columna del proveedor enlazado de ERPNext.
	const etiqueta = __("Emisor");
	if (Array.isArray(listview.columns) && listview.columns[0]?.df?.fieldname === "emisor_nombre") {
		listview.columns[0].df = Object.assign({}, listview.columns[0].df, { label: etiqueta });
	}
	const $cabecera = listview.$frappe_list?.find('.list-row-head [data-sort-by="emisor_nombre"]');
	if ($cabecera?.length) {
		$cabecera.text(etiqueta).attr("title", __("Click to sort by {0}", [etiqueta]));
	}
}

function obtener_seleccion_lote(listview, mensaje_vacio) {
	const seleccionados = listview.get_checked_items(true) || [];
	const dtes = [...new Set(seleccionados.filter(Boolean))];
	if (!dtes.length) {
		frappe.msgprint(mensaje_vacio);
		return null;
	}
	if (dtes.length > MAX_DTE_LOTE_SELECCION) {
		frappe.msgprint(
			__("Puede seleccionar hasta {0} DTE por lote. Elija una cantidad menor.", [
				MAX_DTE_LOTE_SELECCION,
			])
		);
		return null;
	}
	return dtes;
}

function empresas_de_seleccion_lote(listview, dtes) {
	const por_nombre = new Map();
	for (const fila of listview.data || []) {
		if (fila && fila.name && fila.company) {
			por_nombre.set(fila.name, String(fila.company).trim());
		}
	}
	return [...new Set(dtes.map((n) => por_nombre.get(n)).filter(Boolean))];
}

function iniciar_aprobacion_lote(listview) {
	if (listview._kf_ejecutando_lote) {
		return;
	}
	const dtes = obtener_seleccion_lote(
		listview,
		__("Seleccione al menos un DTE para aprobar y contabilizar.")
	);
	if (!dtes) {
		return;
	}

	const empresas = empresas_de_seleccion_lote(listview, dtes);
	const titulo_lote =
		empresas.length === 1
			? __("Aprobar y contabilizar DTE de {0}", [empresas[0]])
			: __("Aprobar y contabilizar DTE");

	const config = {
		titulo: titulo_lote,
		metodo: "kontaflow_sv.api.aprobar_lote_dte_compra",
		args_fijos: {},
		mensaje_error_tanda: __(
			"Se detuvo la aprobación en lote por un error de comunicación o de permisos. Se muestra lo procesado hasta este momento."
		),
		resultados: RESULTADOS_LOTE_APROBACION,
		construir_columnas: construir_columnas_aprobacion,
	};

	const cantidad = Number.parseInt(dtes.length, 10) || 0;
	const cantidad_html = escapar_html(cantidad);
	const encabezado_empresa =
		empresas.length === 1
			? `<p class="mb-2"><strong>${escapar_html(__("Empresa: {0}", [empresas[0]]))}</strong></p>`
			: empresas.length > 1
				? `<p class="mb-2"><strong>${escapar_html(__("Empresas: {0}", [empresas.join(", ")]))}</strong></p>`
				: "";
	const cuerpo =
		cantidad === 1
			? __(
					"Se creará y validará la factura para el DTE seleccionado si no tiene advertencias, tiene la clasificación de los anexos, su partida cuadra y su cuenta de gasto está asignada. Si no cumple, se saltará. ¿Continuar?"
				)
			: __(
					"Se crearán y validarán las facturas de los {0} DTE seleccionados que no tengan advertencias, tengan la clasificación de los anexos, cuya partida cuadre y cuya cuenta de gasto esté asignada. Los demás se saltarán. ¿Continuar?",
					[cantidad_html]
				);
	const mensaje = `${encabezado_empresa}${cuerpo}`;
	confirmar_lote(listview, mensaje, () => {
		ejecutar_lote(listview, dtes, config);
	});
}

function iniciar_clasificacion_lote(listview) {
	if (listview._kf_ejecutando_lote) {
		return;
	}
	const dtes = obtener_seleccion_lote(listview, __("Seleccione al menos un DTE para clasificar."));
	if (!dtes) {
		return;
	}

	const clasif_ui = kontaflow_sv.clasificacion_anexos;
	const dialogo = new frappe.ui.Dialog({
		title: __("Clasificar DTE para los anexos"),
		fields: clasif_ui.campos_dialogo({ con_casilla_proveedor: false }),
		primary_action_label: __("Clasificar"),
		primary_action(valores) {
			if (listview._kf_ejecutando_lote) {
				return;
			}
			const config = {
				titulo: __("Clasificar DTE para los anexos"),
				metodo: "kontaflow_sv.api.clasificar_lote_dte_compra",
				args_fijos: {
					tipo_operacion: valores.tipo_operacion || "",
					clasificacion: valores.clasificacion || "",
					sector: valores.sector || "",
					tipo_costo_gasto: valores.tipo_costo_gasto || "",
				},
				mensaje_error_tanda: __(
					"Se detuvo la clasificación en lote por un error de comunicación o de permisos. Se muestra lo procesado hasta este momento."
				),
				resultados: RESULTADOS_LOTE_CLASIFICACION,
				construir_columnas: construir_columnas_clasificacion,
			};

			const cantidad = Number.parseInt(dtes.length, 10) || 0;
			const cantidad_html = escapar_html(cantidad);
			const mensaje =
				cantidad === 1
					? __(
							"Se aplicará esta clasificación en el DTE seleccionado; se registrará como manual. ¿Continuar?"
						)
					: __(
							"Se aplicará esta clasificación a los {0} DTE seleccionados; se registrará como manual. ¿Continuar?",
							[cantidad_html]
						);
			confirmar_lote(listview, mensaje, () => {
				dialogo.hide();
				ejecutar_lote(listview, dtes, config);
			});
		},
	});
	dialogo.show();
	clasif_ui.actualizar_opciones_t(dialogo);
}

function iniciar_aplicar_clasificacion_lote(listview) {
	if (listview._kf_ejecutando_lote) {
		return;
	}
	const dtes = obtener_seleccion_lote(
		listview,
		__("Seleccione al menos un DTE para aplicar la clasificación por defecto.")
	);
	if (!dtes) {
		return;
	}

	const config = {
		titulo: __("Aplicar clasificación por defecto"),
		metodo: "kontaflow_sv.api.aplicar_clasificacion_por_defecto_lote",
		args_fijos: {},
		mensaje_error_tanda: __(
			"Se detuvo la clasificación en lote por un error de comunicación o de permisos. Se muestra lo procesado hasta este momento."
		),
		resultados: RESULTADOS_LOTE_CLASIFICACION,
		construir_columnas: construir_columnas_clasificacion,
	};

	const cantidad = Number.parseInt(dtes.length, 10) || 0;
	const cantidad_html = escapar_html(cantidad);
	const mensaje =
		cantidad === 1
			? __(
					"Se propondrá la clasificación del proveedor o, si no la tiene, la de la empresa, en el DTE seleccionado. Si está clasificado a mano no se toca. ¿Continuar?"
				)
			: __(
					"Se propondrá la clasificación del proveedor o, si no la tiene, la de la empresa, en los {0} DTE seleccionados. Los clasificados a mano no se tocan. ¿Continuar?",
					[cantidad_html]
				);
	confirmar_lote(listview, mensaje, () => {
		ejecutar_lote(listview, dtes, config);
	});
}

frappe.listview_settings["KontaFlow DTE Compra"] = {
	hide_name_column: true,
	add_fields: [
		"company",
		"estado",
		"periodo",
		"fuera_de_periodo",
		"advertencias",
		"tipo_dte",
		"fecha_emision",
		"proveedor",
		"emisor_nombre",
		"monto_total_operacion",
		"clasif_origen",
	],

	get_indicator(doc) {
		const estado = doc.estado || "Recibido";
		const color = COLORES_ESTADO_BANDEJA[estado] || "gray";
		return [__(estado), color, `estado,=,${estado}`];
	},

	formatters: {
		tipo_dte(value) {
			const codigo = String(value || "").trim();
			const etiqueta = ETIQUETAS_TIPO_DTE[codigo] || codigo;
			const texto = frappe.utils.escape_html(etiqueta);
			const valor_filtro = frappe.utils.escape_html(codigo);
			return `<a class="filterable ellipsis" data-filter="tipo_dte,=,${valor_filtro}">${texto}</a>`;
		},

		periodo(value, df, doc) {
			const valor = String(value || "").trim();
			const etiqueta = doc.periodo_titulo || valor;
			const texto = frappe.utils.escape_html(etiqueta);
			const valor_filtro = frappe.utils.escape_html(valor);
			const enlace = valor
				? `<a class="filterable ellipsis" data-filter="periodo,=,${valor_filtro}">${texto}</a>`
				: "";
			const marca_fuera = doc.fuera_de_periodo
				? `<span class="indicator-pill orange" style="margin-left: 6px;">${frappe.utils.escape_html(__("Fuera de período"))}</span>`
				: "";
			return `<span class="ellipsis" title="${texto}">${enlace}${marca_fuera}</span>`;
		},

		proveedor(value, df, doc) {
			const valor = String(value || "").trim();
			if (!valor) {
				return frappe.utils.escape_html(String(doc.emisor_nombre || "").trim());
			}
			const texto = frappe.utils.escape_html(valor);
			const url = frappe.utils.get_form_link("Supplier", valor);
			return `<a class="ellipsis" href="${url}" title="${texto}">${texto}</a>`;
		},

		clasif_origen(value) {
			const origen = String(value || "Sin clasificar").trim() || "Sin clasificar";
			const es_sin_clasificar = origen === "Sin clasificar";
			const color = es_sin_clasificar ? "red" : "gray";
			const etiqueta = frappe.utils.escape_html(__(origen));
			return `<span class="indicator-pill ${color}">${etiqueta}</span>`;
		},

		advertencias(value) {
			const texto = String(value || "").trim();
			if (!texto) {
				return "";
			}
			const detalle = frappe.utils.escape_html(texto);
			const etiqueta = frappe.utils.escape_html(__("Con advertencias"));
			return `<span class="indicator-pill amber" title="${detalle}">${etiqueta}</span>`;
		},
	},

	onload(listview) {
		listview.can_create = false;
		frappe.ui.keys.off("ctrl+b", listview.page);

		listview.page_title = __("Bandeja de compras");
		listview.page.set_title(__("Bandeja de compras"));
		ajustar_cabecera_proveedor(listview);

		const abrir_subida = () => {
			frappe.set_route("subir-dte-compra");
		};

		listview.set_primary_action = () => {
			listview.page.set_primary_action(__("Subir DTE"), abrir_subida);
		};
		listview.set_primary_action();

		if (usuario_puede_contabilizar_dte()) {
			listview.page.add_actions_menu_item(__("Aprobar y contabilizar"), () => {
				iniciar_aprobacion_lote(listview);
			});
		}

		if (usuario_puede_revisar_dte()) {
			listview.page.add_actions_menu_item(__("Clasificar"), () => {
				iniciar_clasificacion_lote(listview);
			});
			listview.page.add_actions_menu_item(__("Aplicar clasificación por defecto"), () => {
				iniciar_aplicar_clasificacion_lote(listview);
			});
		}

		listview.$frappe_list
			.off("click.kf_subir_dte")
			.on("click.kf_subir_dte", ".kf-ir-subir-dte", abrir_subida)
			.off("click.kf_alta_empresa")
			.on("click.kf_alta_empresa", ".kf-ir-alta-empresa", () => {
				frappe.set_route("alta-empresa-sv");
			});

		listview.get_no_result_message = () =>
			frappe.ui.empty_state.html({
				icon: "inbox",
				title: __("Aún no hay DTE de compra"),
				description: __(
					"Los DTE de compra se registran al subir sus archivos JSON; no se crean a mano."
				),
				actions: [
					{
						label: __("Subir DTE"),
						css_class: "kf-ir-subir-dte",
						icon: "upload",
						variant: "primary",
					},
					{
						label: __("Ir al alta de empresa"),
						css_class: "kf-ir-alta-empresa",
						icon: "building",
						variant: "outline",
					},
				],
			});
	},

	refresh(listview) {
		listview.page.set_title(__("Bandeja de compras"));
		ajustar_cabecera_proveedor(listview);
	},
};
