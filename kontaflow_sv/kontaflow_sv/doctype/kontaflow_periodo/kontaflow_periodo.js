// Formulario de Período contable (KontaFlow Periodo).
// Muestra el indicador de estado, botones de transición según rol y estado,
// diálogos de verificación/confirmación y reapertura, checklist en vivo y bitácora.

const COLORES_ESTADO_PERIODO = {
	Abierto: "gray",
	"En revisión": "blue",
	Declarado: "cyan",
	Cerrado: "green",
};

const COLORES_CHECKLIST = {
	ok: "green",
	aviso: "orange",
	bloquea: "red",
	pendiente: "gray",
};

const ETIQUETAS_CHECKLIST = {
	ok: "Correcto",
	aviso: "Con aviso",
	bloquea: "Bloquea declarar y cerrar",
	pendiente: "Pendiente",
};

const ETIQUETAS_TIPO_DTE_PERIODO = {
	"03": "03 · CCF",
	"05": "05 · NC",
	"06": "06 · ND",
	"14": "14 · FSE",
};

const ORDEN_TIPOS_DTE_PERIODO = ["03", "05", "06", "14"];

function escapar_html_periodo(valor) {
	return frappe.utils.escape_html(valor == null ? "" : String(valor));
}

function etiqueta_estado_periodo(estado) {
	switch (estado) {
		case "Abierto":
			return __("Abierto");
		case "En revisión":
			return __("En revisión");
		case "Declarado":
			return __("Declarado");
		case "Cerrado":
			return __("Cerrado");
		default:
			return String(estado || "");
	}
}

function etiqueta_estado_checklist(estado) {
	switch (estado) {
		case "ok":
			return __("Correcto");
		case "aviso":
			return __("Con aviso");
		case "bloquea":
			return __("Bloquea declarar y cerrar");
		case "pendiente":
			return __("Pendiente");
		default:
			return String(ETIQUETAS_CHECKLIST[estado] || estado || "");
	}
}

function confirmacion_coincide_ui(texto, titulo) {
	const esperado = String(titulo || "").trim().toLowerCase();
	if (!esperado) {
		return false;
	}
	return String(texto || "").trim().toLowerCase() === esperado;
}

function usuario_es_gestor() {
	return (
		frappe.session.user === "Administrator" ||
		frappe.user.has_role("Accounts Manager") ||
		frappe.user.has_role("System Manager")
	);
}

function usuario_puede_revisar() {
	return usuario_es_gestor() || frappe.user.has_role("Accounts User");
}

function obtener_moneda_empresa(company) {
	const respaldo = frappe.defaults?.get_default?.("currency") || "USD";
	if (!company) {
		return Promise.resolve(respaldo);
	}
	return Promise.resolve(frappe.db.get_value("Company", company, "default_currency"))
		.then((r) => r?.message?.default_currency || respaldo)
		.catch(() => respaldo);
}

function ejecutar_transicion(frm, nuevo_estado, motivo) {
	frappe.call({
		method: "kontaflow_sv.api.cambiar_estado_periodo",
		args: {
			periodo: frm.doc.name,
			nuevo_estado: nuevo_estado,
			motivo: motivo || "",
		},
		freeze: true,
		freeze_message: __("Actualizando el estado del período..."),
		callback() {
			frm.reload_doc();
		},
	});
}

function renderizar_lista_alertas_periodo(elementos, clase_alerta, titulo, subtitulo) {
	if (!Array.isArray(elementos) || !elementos.length) {
		return "";
	}
	const items = elementos
		.map((texto) => `<li>${escapar_html_periodo(texto)}</li>`)
		.join("");
	const texto_subtitulo = subtitulo
		? `<p class="mb-1">${escapar_html_periodo(subtitulo)}</p>`
		: "";
	return (
		`<div class="alert ${clase_alerta} mb-3">` +
		`<div class="font-weight-bold mb-1">${escapar_html_periodo(titulo)}</div>` +
		texto_subtitulo +
		`<ul class="mb-0 pl-3">${items}</ul>` +
		`</div>`
	);
}

function renderizar_resumen_verificacion(resumen, moneda) {
	const datos = resumen && typeof resumen === "object" ? resumen : {};
	const cantidad_dte = Number(datos.cantidad_dte || 0);
	const por_tipo = datos.por_tipo && typeof datos.por_tipo === "object" ? datos.por_tipo : {};

	const claves_ordenadas = [
		...ORDEN_TIPOS_DTE_PERIODO.filter((codigo) => Number(por_tipo[codigo] || 0) > 0),
		...Object.keys(por_tipo)
			.filter((codigo) => !ORDEN_TIPOS_DTE_PERIODO.includes(codigo) && Number(por_tipo[codigo] || 0) > 0)
			.sort(),
	];

	const detalle_tipos = claves_ordenadas.length
		? claves_ordenadas
				.map((codigo) => {
					const nombre = ETIQUETAS_TIPO_DTE_PERIODO[codigo] || codigo;
					return (
						`<span class="badge badge-light border mr-1">` +
						`${escapar_html_periodo(nombre)}: ${escapar_html_periodo(por_tipo[codigo])}` +
						`</span>`
					);
				})
				.join("")
		: `<span class="text-muted">${escapar_html_periodo(__("Sin documentos contabilizados"))}</span>`;

	const filas_importes = [
		{ clave: "total_gravado", etiqueta: __("Total gravado"), negrita: false },
		{ clave: "total_exento", etiqueta: __("Total exento"), negrita: false },
		{ clave: "total_no_sujeto", etiqueta: __("Total no sujeto"), negrita: false },
		{ clave: "iva_credito", etiqueta: __("IVA crédito fiscal"), negrita: false },
		{
			clave: "compras_sujetos_excluidos",
			etiqueta: __("Compras a sujetos excluidos"),
			negrita: false,
		},
		{ clave: "iva_percibido", etiqueta: __("IVA percibido"), negrita: false },
		{ clave: "iva_retenido", etiqueta: __("IVA retenido"), negrita: false },
		{ clave: "total_compras", etiqueta: __("Total de compras"), negrita: true },
	];

	const cuerpo_tabla = filas_importes
		.map((fila) => {
			const monto = escapar_html_periodo(format_currency(flt(datos[fila.clave] || 0), moneda, 2));
			const etiqueta = escapar_html_periodo(fila.etiqueta);
			if (fila.negrita) {
				return (
					`<tr class="table-active">` +
					`<td><strong>${etiqueta}</strong></td>` +
					`<td class="text-right text-nowrap"><strong>${monto}</strong></td>` +
					`</tr>`
				);
			}
			return (
				`<tr>` +
				`<td>${etiqueta}</td>` +
				`<td class="text-right text-nowrap">${monto}</td>` +
				`</tr>`
			);
		})
		.join("");

	return (
		`<div class="mb-3">` +
		`<div class="font-weight-bold mb-1">${escapar_html_periodo(__("Resumen del libro de compras definitivo"))}</div>` +
		`<div class="mb-2">` +
		`<span>${escapar_html_periodo(__("Cantidad de DTE:"))} <strong>${escapar_html_periodo(cantidad_dte)}</strong></span>` +
		`<div class="mt-1">${detalle_tipos}</div>` +
		`</div>` +
		`<table class="table table-bordered table-sm mb-0">` +
		`<thead><tr>` +
		`<th>${escapar_html_periodo(__("Concepto"))}</th>` +
		`<th class="text-right">${escapar_html_periodo(__("Monto"))}</th>` +
		`</tr></thead>` +
		`<tbody>${cuerpo_tabla}</tbody>` +
		`</table>` +
		`</div>`
	);
}

function mostrar_dialogo_verificacion(frm, nuevo_estado, datos, moneda) {
	const es_cierre = nuevo_estado === "Cerrado";
	const titulo_periodo = frm.doc.titulo || frm.doc.name;
	const empresa_doc = (frm.doc.company || "").trim();
	const titulo_dialogo = es_cierre
		? empresa_doc
			? __("Cerrar {0} de {1}", [titulo_periodo, empresa_doc])
			: __("Cerrar el período {0}", [titulo_periodo])
		: empresa_doc
			? __("Declarar {0} de {1}", [titulo_periodo, empresa_doc])
			: __("Declarar el período {0}", [titulo_periodo]);

	const bloqueos = Array.isArray(datos?.bloqueos) ? datos.bloqueos : [];
	const avisos = Array.isArray(datos?.avisos) ? datos.avisos : [];
	const resumen = datos?.resumen && typeof datos.resumen === "object" ? datos.resumen : {};
	const hay_bloqueos = bloqueos.length > 0;

	const bloques_html = [];
	if (hay_bloqueos) {
		bloques_html.push(
			renderizar_lista_alertas_periodo(
				bloqueos,
				"alert-danger",
				es_cierre ? __("No se puede cerrar el período") : __("No se puede declarar el período"),
				__("No se puede continuar hasta corregir los siguientes puntos:")
			)
		);
	}
	if (avisos.length) {
		bloques_html.push(renderizar_lista_alertas_periodo(avisos, "alert-warning", __("Avisos")));
	}
	bloques_html.push(renderizar_resumen_verificacion(resumen, moneda));

	if (es_cierre) {
		const aviso_cierre = __(
			"Al cerrar, el libro de compras de {0} quedará congelado y no podrá modificarse. ERPNext bloqueará los documentos contables del mes. Para cambiar algo habrá que reabrir el período con un motivo, y el libro congelado actual quedará como histórico.",
			[titulo_periodo]
		);
		bloques_html.push(
			`<div class="alert alert-danger mb-3"><strong>${escapar_html_periodo(aviso_cierre)}</strong></div>`
		);
	}

	const campos = [
		{
			fieldname: "verificacion_html",
			fieldtype: "HTML",
			options: bloques_html.join(""),
		},
	];

	if (hay_bloqueos) {
		const dialogo_bloqueado = new frappe.ui.Dialog({
			title: escapar_html_periodo(titulo_dialogo),
			size: "large",
			fields: campos,
			secondary_action_label: __("Cerrar"),
			// Sin secondary_action, Frappe deja oculto el pie del diálogo y el botón «Cerrar» no se ve.
			secondary_action() {
				dialogo_bloqueado.hide();
			},
		});
		dialogo_bloqueado.show();
		return;
	}

	const libro_vacio = Number(resumen.cantidad_dte || 0) === 0;
	let descargado = libro_vacio;
	let descargando = false;
	let enviando = false;

	const paso_descarga_contenido = libro_vacio
		? `<span class="indicator-pill green">${escapar_html_periodo(
				__("El libro está vacío: no hay nada que descargar")
			)}</span>`
		: `<button type="button" class="btn btn-default btn-sm" data-accion="descargar-libro-preliminar">` +
			`${escapar_html_periodo(__("Descargar el libro preliminar"))}` +
			`</button>` +
			`<span class="ml-2" data-campo="estado-descarga"></span>`;

	campos.push(
		{
			fieldname: "paso_descarga_html",
			fieldtype: "HTML",
			options:
				`<div class="form-group mb-3">` +
				`<label class="control-label d-block mb-1">` +
				`<strong>${escapar_html_periodo(__("1. Descargar el libro preliminar"))}</strong>` +
				`</label>` +
				`<div>${paso_descarga_contenido}</div>` +
				`</div>`,
		},
		{
			fieldname: "revisado",
			fieldtype: "Check",
			label: __("2. He revisado el libro de compras y los totales"),
			onchange() {
				actualizar_estado_boton();
			},
		},
		{
			fieldname: "confirmacion",
			fieldtype: "Data",
			label: __("3. Escriba el nombre del período para confirmar"),
			description: escapar_html_periodo(titulo_periodo),
			onchange() {
				actualizar_estado_boton();
			},
		}
	);

	const dialogo = new frappe.ui.Dialog({
		title: escapar_html_periodo(titulo_dialogo),
		size: "large",
		fields: campos,
		primary_action_label: es_cierre ? __("Cerrar el período") : __("Declarar el período"),
		secondary_action_label: __("Cancelar"),
		primary_action() {
			if (enviando) {
				return;
			}
			const texto_confirmacion = obtener_texto_confirmacion();
			if (
				!descargado ||
				!dialogo.get_value("revisado") ||
				!confirmacion_coincide_ui(texto_confirmacion, titulo_periodo)
			) {
				actualizar_estado_boton();
				return;
			}
			enviando = true;
			actualizar_estado_boton();
			frappe.call({
				method: "kontaflow_sv.api.cambiar_estado_periodo",
				args: {
					periodo: frm.doc.name,
					nuevo_estado: nuevo_estado,
					motivo: "",
					confirmacion: texto_confirmacion,
				},
				freeze: true,
				freeze_message: es_cierre
					? __("Cerrando y congelando el período...")
					: __("Declarando el período..."),
				callback() {
					dialogo.hide();
					frm.reload_doc();
				},
				always() {
					enviando = false;
					actualizar_estado_boton();
				},
			});
		},
	});

	function obtener_texto_confirmacion() {
		const $input = dialogo.fields_dict.confirmacion?.$input;
		if ($input && $input.length) {
			return String($input.val() || "");
		}
		return String(dialogo.get_value("confirmacion") || "");
	}

	function actualizar_estado_boton() {
		const revisado = Boolean(dialogo.get_value("revisado"));
		const texto = obtener_texto_confirmacion();
		const listo = !enviando && descargado && revisado && confirmacion_coincide_ui(texto, titulo_periodo);
		dialogo.get_primary_btn().prop("disabled", !listo);
	}

	dialogo.show();

	const $input_confirmacion = dialogo.fields_dict.confirmacion?.$input;
	if ($input_confirmacion && $input_confirmacion.length) {
		$input_confirmacion.attr("placeholder", titulo_periodo);
		$input_confirmacion.on("input", actualizar_estado_boton);
	}

	if (!libro_vacio) {
		const $wrapper_descarga = dialogo.fields_dict.paso_descarga_html?.$wrapper;
		const $boton_descarga = $wrapper_descarga?.find('[data-accion="descargar-libro-preliminar"]');
		const $estado_descarga = $wrapper_descarga?.find('[data-campo="estado-descarga"]');
		$boton_descarga?.on("click", async () => {
			if (descargando) {
				return;
			}
			descargando = true;
			$boton_descarga.prop("disabled", true);
			try {
				const ok = await kontaflow.descargar_libro_compras({
					company: frm.doc.company,
					periodo: frm.doc.name,
					modo: "Definitivo",
				});
				if (ok) {
					descargado = true;
					$estado_descarga?.html(
						`<span class="indicator-pill green">${escapar_html_periodo(__("Descargado"))}</span>`
					);
					actualizar_estado_boton();
				}
			} finally {
				descargando = false;
				$boton_descarga.prop("disabled", false);
			}
		});
	}

	actualizar_estado_boton();
}

function abrir_dialogo_verificacion(frm, nuevo_estado) {
	const promesa_moneda = obtener_moneda_empresa(frm.doc.company);
	frappe.call({
		method: "kontaflow_sv.api.verificar_periodo",
		args: {
			periodo: frm.doc.name,
			nuevo_estado: nuevo_estado,
		},
		freeze: true,
		freeze_message: __("Verificando el período..."),
		callback(r) {
			promesa_moneda.then((moneda) => {
				mostrar_dialogo_verificacion(frm, nuevo_estado, r?.message || {}, moneda);
			});
		},
	});
}

function abrir_dialogo_reapertura(frm) {
	const desde_cerrado = frm.doc.estado === "Cerrado";
	const desde_declarado = frm.doc.estado === "Declarado";
	let enviando = false;

	const campos = [];
	if (desde_cerrado) {
		campos.push({
			fieldname: "aviso_reapertura_html",
			fieldtype: "HTML",
			options:
				`<div class="alert alert-warning mb-3">` +
				`${escapar_html_periodo(
					__(
						"El libro de compras congelado actual se conservará como histórico. Al volver a cerrar se generará uno nuevo."
					)
				)}` +
				`</div>`,
		});
	} else if (desde_declarado) {
		campos.push({
			fieldname: "aviso_reapertura_html",
			fieldtype: "HTML",
			options:
				`<div class="alert alert-warning mb-3">` +
				`${escapar_html_periodo(
					__(
						"Si ya presentó la declaración, los cambios pueden requerir una declaración modificativa."
					)
				)}` +
				`</div>`,
		});
	}

	campos.push({
		fieldname: "motivo",
		fieldtype: "Small Text",
		label: __("Motivo de la reapertura"),
		description: __(
			"Indique por qué necesita reabrir este período. Quedará registrado en la bitácora."
		),
		reqd: 1,
	});

	if (desde_cerrado) {
		campos.push({
			fieldname: "confirmar_reapertura",
			fieldtype: "Check",
			label: __(
				"Entiendo que el período vuelve a «En revisión» y que ERPNext desbloqueará los documentos del mes."
			),
			reqd: 1,
			onchange() {
				actualizar_boton_reapertura();
			},
		});
	}

	const titulo_periodo = frm.doc.titulo || frm.doc.name;
	const empresa_doc = (frm.doc.company || "").trim();
	const titulo_reapertura = empresa_doc
		? __("Reabrir {0} de {1}", [titulo_periodo, empresa_doc])
		: __("Reabrir período contable");

	const dialogo = new frappe.ui.Dialog({
		title: escapar_html_periodo(titulo_reapertura),
		fields: campos,
		primary_action_label: __("Reabrir"),
		primary_action(valores) {
			if (enviando) {
				return;
			}
			const motivo = (valores.motivo || "").trim();
			if (!motivo) {
				frappe.msgprint(__("Debe indicar un motivo para reabrir el período."));
				return;
			}
			if (desde_cerrado && !valores.confirmar_reapertura) {
				frappe.msgprint(
					__("Debe confirmar que entiende las consecuencias de reabrir un período cerrado.")
				);
				return;
			}
			enviando = true;
			actualizar_boton_reapertura();
			frappe.call({
				method: "kontaflow_sv.api.cambiar_estado_periodo",
				args: {
					periodo: frm.doc.name,
					nuevo_estado: "En revisión",
					motivo: motivo,
				},
				freeze: true,
				freeze_message: __("Reabriendo el período..."),
				callback() {
					dialogo.hide();
					frm.reload_doc();
				},
				always() {
					enviando = false;
					actualizar_boton_reapertura();
				},
			});
		},
	});

	function actualizar_boton_reapertura() {
		const confirmado = !desde_cerrado || Boolean(dialogo.get_value("confirmar_reapertura"));
		dialogo.get_primary_btn().prop("disabled", enviando || !confirmado);
	}

	dialogo.show();
	actualizar_boton_reapertura();
}

function renderizar_checklist(frm, elementos) {
	const campo = frm.fields_dict.checklist_html;
	if (!campo) {
		return;
	}
	if (!elementos || !elementos.length) {
		campo.$wrapper.html(
			`<p class="text-muted">${escapar_html_periodo(__("No hay elementos de verificación disponibles."))}</p>`
		);
		return;
	}

	const filas = elementos
		.map((item) => {
			const color = COLORES_CHECKLIST[item.estado] || "gray";
			const texto_estado = etiqueta_estado_checklist(item.estado);
			const etiqueta = escapar_html_periodo(item.etiqueta || "");
			const valor = escapar_html_periodo(item.valor ?? "");
			return `
				<tr>
					<td>${etiqueta}</td>
					<td class="text-right"><strong>${valor}</strong></td>
					<td class="text-right">
						<span class="indicator-pill ${color}">${escapar_html_periodo(texto_estado)}</span>
					</td>
				</tr>
			`;
		})
		.join("");

	const hay_bloqueos = elementos.some((item) => item.estado === "bloquea");
	const aviso_bloqueo = hay_bloqueos
		? `<p class="text-danger mt-2 mb-0">${escapar_html_periodo(
				__("Mientras haya puntos en rojo no se puede declarar ni cerrar el período.")
			)}</p>`
		: "";

	campo.$wrapper.html(`
		<table class="table table-bordered table-sm" style="margin-bottom: 0;">
			<thead>
				<tr>
					<th>${escapar_html_periodo(__("Concepto"))}</th>
					<th class="text-right">${escapar_html_periodo(__("Cantidad"))}</th>
					<th class="text-right">${escapar_html_periodo(__("Estado"))}</th>
				</tr>
			</thead>
			<tbody>${filas}</tbody>
		</table>
		${aviso_bloqueo}
	`);
}

function cargar_checklist(frm) {
	const campo = frm.fields_dict.checklist_html;
	if (!campo) {
		return;
	}
	if (frm.is_new()) {
		campo.$wrapper.html(
			`<p class="text-muted">${escapar_html_periodo(__("Guarde el período para ver su lista de verificación."))}</p>`
		);
		return;
	}

	frappe.call({
		method: "kontaflow_sv.api.checklist_periodo",
		args: { periodo: frm.doc.name },
		callback(r) {
			if (r && Array.isArray(r.message)) {
				renderizar_checklist(frm, r.message);
			}
		},
	});
}

function configurar_botones(frm) {
	if (frm.is_new()) {
		return;
	}
	const estado = frm.doc.estado;
	const gestor = usuario_es_gestor();
	const revisor = usuario_puede_revisar();

	if (estado === "Abierto" && revisor) {
		frm.add_custom_button(__("Pasar a revisión"), () => {
			ejecutar_transicion(frm, "En revisión");
		});
	} else if (estado === "En revisión") {
		if (revisor) {
			frm.add_custom_button(__("Volver a abierto"), () => {
				ejecutar_transicion(frm, "Abierto");
			});
		}
		if (gestor) {
			frm.add_custom_button(__("Marcar como declarado"), () => {
				abrir_dialogo_verificacion(frm, "Declarado");
			});
		}
	} else if (estado === "Declarado" && gestor) {
		frm.add_custom_button(__("Cerrar período"), () => {
			abrir_dialogo_verificacion(frm, "Cerrado");
		});
		frm.add_custom_button(__("Reabrir"), () => {
			abrir_dialogo_reapertura(frm);
		});
	} else if (estado === "Cerrado" && gestor) {
		frm.add_custom_button(__("Reabrir"), () => {
			abrir_dialogo_reapertura(frm);
		});
	}
}

frappe.ui.form.on("KontaFlow Periodo", {
	refresh(frm) {
		const estado = frm.doc.estado || "Abierto";
		const color = COLORES_ESTADO_PERIODO[estado] || "gray";
		frm.page.set_indicator(etiqueta_estado_periodo(estado), color);
		frm.set_df_property("bitacora", "read_only", 1);
		configurar_botones(frm);
		cargar_checklist(frm);
	},
});
