// Franja fija del espacio de trabajo por empresa, selector obligatorio,
// sincronización entre pestañas e interceptor de documentos de otra empresa (KF-29.2).

(function () {
	frappe.provide("kontaflow");

	const DOCTYPES_ESPACIO = new Set([
		"KontaFlow DTE Compra",
		"KontaFlow DTE Venta",
		"KontaFlow Periodo",
		"KontaFlow Descarga Anexo",
		"KontaFlow F07 Presentado",
	]);

	const PAGINAS_ESPACIO = new Set(["subir-dte-compra", "subir-dte-venta"]);

	const REPORTES_ESPACIO = new Set([
		"Vista previa del Libro de Compras",
		"Libro de Ventas a Contribuyentes",
		"Libro de Ventas a Consumidor Final",
		"Anexos del F-07",
	]);

	const EVENTO_CONTEXTO = "kf_contexto_trabajo";

	const ROLES_ACCESO_APP = [
		"Auxiliar KontaFlow",
		"System Manager",
		"Accounts Manager",
		"Accounts User",
	];

	// Identifica a esta pestaña ante el servidor, que lo devuelve en el evento de tiempo real.
	const ID_PESTANA = frappe.utils.get_random(20);
	const ESPERA_REINTENTO_MS = 5000;
	const LIMITE_LECTURA_MS = 15000;
	const LIMITE_CAMBIO_MS = 30000;
	// Al volver a una pestaña no se consulta de nuevo si la última consulta es más reciente.
	const VIGENCIA_CONSULTA_MS = 30000;

	let contexto_actual = null;
	let $franja = null;
	let dialogo_selector_abierto = null;
	let filtro_empresa_reporte = null;
	let iniciado = false;

	// Estado de la sincronización con el servidor (ver sincronizar()).
	let sincronizando = false;
	let cambio_pedido = null; // último cambio pedido y todavía sin enviar
	let falta_leer = false; // hay que preguntar al servidor cuál es la empresa vigente
	let esperas = []; // promesas de fijar_empresa sin resolver
	let eventos = []; // eventos de tiempo real sin contrastar con el servidor
	let empresa_conocida = null; // la última elegida en esta pestaña o ya avisada
	let empresa_sin_respuesta = null; // la del último cambio de aquí que falló: pudo guardarse
	let revision_externa = false; // se lee por si hubo cambios cuyo evento no llegó
	let ultima_consulta = 0;
	let temporizador_reintento = null;

	function cerrar_selector_obligatorio() {
		const dialogo = dialogo_selector_abierto;
		if (!dialogo || !dialogo._kf_obligatorio) {
			return;
		}
		if (dialogo.display) {
			dialogo.hide();
			return;
		}
		if (dialogo.is_visible && dialogo.$wrapper) {
			dialogo._kf_cerrar_al_mostrar = true;
			dialogo.$wrapper
				.off("shown.bs.modal.kf_cerrar")
				.one("shown.bs.modal.kf_cerrar", () => {
					if (dialogo._kf_cerrar_al_mostrar) {
						dialogo._kf_cerrar_al_mostrar = false;
						dialogo.hide();
					}
				});
		}
	}

	function escapar(valor) {
		return frappe.utils.escape_html(valor == null ? "" : String(valor));
	}

	function es_administrator() {
		const usuario = frappe.session?.user || frappe.boot?.user?.name;
		return !usuario || usuario === "Administrator" || usuario === "Guest";
	}

	function tiene_rol_app() {
		if (es_administrator()) {
			return false;
		}
		const roles = frappe.boot?.user?.roles;
		if (Array.isArray(roles)) {
			return ROLES_ACCESO_APP.some((rol) => roles.includes(rol));
		}
		if (frappe.user && typeof frappe.user.has_role === "function") {
			return Boolean(frappe.user.has_role(ROLES_ACCESO_APP));
		}
		return false;
	}

	function obtener_paleta() {
		return (frappe.boot && frappe.boot.kf_paleta_empresas) || {};
	}

	function estilo_color(clave_color) {
		const paleta = obtener_paleta();
		if (clave_color && paleta[clave_color]) {
			return paleta[clave_color];
		}
		return null;
	}

	function obtener_contexto() {
		if (contexto_actual) {
			return contexto_actual;
		}
		if (frappe.boot && frappe.boot.kf_contexto_trabajo) {
			contexto_actual = frappe.boot.kf_contexto_trabajo;
			return contexto_actual;
		}
		return {
			company: null,
			color: null,
			periodo: null,
			requiere_eleccion: false,
			empresas: [],
		};
	}

	function actualizar_contexto_local(nuevo_ctx) {
		if (!nuevo_ctx || typeof nuevo_ctx !== "object") {
			return;
		}
		contexto_actual = nuevo_ctx;
		if (frappe.boot) {
			frappe.boot.kf_contexto_trabajo = nuevo_ctx;
		}
		if (frappe.user_defaults && typeof frappe.user_defaults === "object") {
			if (nuevo_ctx.company) {
				frappe.user_defaults.kf_empresa_trabajo = nuevo_ctx.company;
				frappe.user_defaults.company = nuevo_ctx.company;
			} else {
				delete frappe.user_defaults.kf_empresa_trabajo;
			}
		}
	}

	function ruta_actual() {
		if (typeof frappe.get_route === "function") {
			return frappe.get_route() || [];
		}
		return frappe.router?.current_route || [];
	}

	function es_ruta_panel(ruta) {
		return Array.isArray(ruta) && ruta[0] === "panel-despacho";
	}

	function es_ruta_de_espacio(ruta) {
		if (!Array.isArray(ruta) || !ruta.length) {
			return false;
		}
		const tipo = ruta[0];
		if ((tipo === "Form" || tipo === "List") && DOCTYPES_ESPACIO.has(ruta[1])) {
			return true;
		}
		if (PAGINAS_ESPACIO.has(tipo)) {
			return true;
		}
		if (tipo === "query-report" && REPORTES_ESPACIO.has(ruta[1])) {
			return true;
		}
		return false;
	}

	// La franja se dibuja a partir de una lista de segmentos para que sumar
	// el período de trabajo más adelante sea solo agregar un segmento nuevo.
	function construir_segmentos(ctx, ruta) {
		const en_panel = es_ruta_panel(ruta);
		if (en_panel) {
			return [
				{
					id: "empresa",
					muestra_color: "#64748B",
					texto: __("Todas las empresas"),
					boton_etiqueta: __("Cambiar"),
					al_pulsar: () => abrir_selector({ obligatorio: false }),
				},
			];
		}

		if (ctx.company) {
			const estilo = estilo_color(ctx.color);
			return [
				{
					id: "empresa",
					muestra_color: estilo ? estilo.fondo : "#64748B",
					texto: ctx.company,
					boton_etiqueta: __("Cambiar"),
					al_pulsar: () => abrir_selector({ obligatorio: false }),
				},
			];
		}

		return [
			{
				id: "empresa",
				muestra_color: "#94A3B8",
				texto: __("Sin empresa de trabajo"),
				boton_etiqueta: __("Elegir"),
				al_pulsar: () => abrir_selector({ obligatorio: false }),
			},
		];
	}

	function asegurar_franja() {
		if (!tiene_rol_app()) {
			return null;
		}
		if ($franja && $franja.length && $.contains(document, $franja[0])) {
			return $franja;
		}
		if (!$("#body").length) {
			return null;
		}
		$franja = $('<div class="kf-franja-trabajo" role="region"></div>');
		$franja.attr("aria-label", __("Empresa de trabajo"));
		$franja.insertBefore("#body");
		return $franja;
	}

	function renderizar_franja() {
		const $el = asegurar_franja();
		if (!$el) {
			return;
		}
		const ctx = obtener_contexto();
		const ruta = ruta_actual();
		const en_panel = es_ruta_panel(ruta);
		const estilo = !en_panel && ctx.company ? estilo_color(ctx.color) : null;

		if (estilo) {
			$el.removeClass("kf-franja-neutra");
			$el.css({
				"background-color": estilo.fondo,
				color: estilo.texto,
			});
		} else {
			$el.addClass("kf-franja-neutra");
			$el.css({
				"background-color": "",
				color: "",
			});
		}

		const segmentos = construir_segmentos(ctx, ruta);
		const $contenedor = $('<div class="container kf-franja-contenido"></div>');

		segmentos.forEach((seg) => {
			const $seg = $(`<div class="kf-franja-segmento" data-segmento="${escapar(seg.id)}"></div>`);
			if (seg.muestra_color) {
				const $muestra = $('<span class="kf-franja-muestra"></span>');
				$muestra.css("background-color", seg.muestra_color);
				$seg.append($muestra);
			}
			const $texto = $('<span class="kf-franja-texto"></span>').text(seg.texto);
			$seg.append($texto);

			if (seg.boton_etiqueta && typeof seg.al_pulsar === "function") {
				const $btn = $('<button type="button" class="kf-franja-boton"></button>').text(
					seg.boton_etiqueta
				);
				$btn.on("click", () => seg.al_pulsar());
				$seg.append($btn);
			}
			$contenedor.append($seg);
		});

		$el.empty().append($contenedor);
	}

	// Pide un cambio de empresa. La promesa se cumple solo si, al terminar, el servidor quedó en
	// esa empresa; si falló o ganó otro cambio (de aquí o de otra pestaña), se rechaza.
	async function fijar_empresa(company, { recargar = false } = {}) {
		const empresa = typeof company === "string" ? company.trim() : company;
		const aplicado = new Promise((resolve, reject) => {
			esperas.push({ empresa, resolve, reject });
		});
		cambio_pedido = { empresa };
		sincronizar();
		const ctx = await aplicado;
		if (recargar) {
			recargar_vista_actual();
		}
		return ctx;
	}

	function exigir_contexto(ctx) {
		if (!ctx || typeof ctx !== "object" || !("company" in ctx)) {
			throw new Error("Respuesta sin contexto de trabajo");
		}
		return ctx;
	}

	async function enviar_cambio(empresa) {
		const peticion = frappe.call({
			method: "kontaflow_sv.api.fijar_empresa_trabajo",
			type: "POST",
			args: { company: empresa, origen: ID_PESTANA },
		});
		let limite;
		const vencida = new Promise((_, reject) => {
			limite = setTimeout(() => {
				reject(new Error("fijar_empresa_trabajo: sin respuesta"));
				peticion.abort?.();
			}, LIMITE_CAMBIO_MS);
		});
		try {
			const res = await Promise.race([peticion, vencida]);
			return exigir_contexto(res?.message);
		} finally {
			clearTimeout(limite);
		}
	}

	// Lectura silenciosa: frappe.call mostraría un mensaje de error en cada reintento.
	async function leer_contexto_servidor() {
		const respuesta = await fetch("/api/method/kontaflow_sv.api.contexto_trabajo", {
			headers: { Accept: "application/json" },
			cache: "no-store",
			signal: AbortSignal.timeout(LIMITE_LECTURA_MS),
		});
		const a_inicio_de_sesion =
			respuesta.redirected && new URL(respuesta.url).pathname.startsWith("/login");
		if (!respuesta.ok || a_inicio_de_sesion) {
			const error = new Error(`contexto_trabajo: HTTP ${respuesta.status}`);
			error.sin_sesion = a_inicio_de_sesion || [401, 403].includes(respuesta.status);
			throw error;
		}
		return exigir_contexto((await respuesta.json())?.message);
	}

	// Lee la empresa vigente cuando pudo cambiar sin que llegara el evento.
	function revisar_contexto() {
		falta_leer = true;
		revision_externa = true;
		sincronizar();
	}

	function mostrar_contexto(ctx) {
		actualizar_contexto_local(ctx);
		renderizar_franja();
		try {
			$(document).trigger("kf_contexto_trabajo_cambiado", [ctx]);
		} catch (err) {
			// Una pantalla que falle al enterarse no debe detener la sincronización.
			console.error(err);
		}
	}

	function evento_coincide(evento) {
		const ctx = obtener_contexto();
		return (
			(evento.ctx.company || null) === (ctx.company || null) &&
			(evento.ctx.periodo || null) === (ctx.periodo || null)
		);
	}

	// Único punto que habla con el servidor sobre la empresa de trabajo, una operación a la vez:
	// 1. si hay un cambio pedido, se envía (de varios seguidos, solo el último);
	// 2. si un cambio falló, un evento no coincide con la franja o hay que revisar, se lee la
	//    empresa vigente.
	// Los eventos solo indican que hay que mirar: su contenido puede ser viejo y no se muestra.
	// Como cada cambio guardado publica un evento, el último siempre termina contrastado.
	async function sincronizar() {
		if (sincronizando) {
			return;
		}
		sincronizando = true;
		const empresa_antes = obtener_contexto().company;
		let error = null;

		while (
			cambio_pedido ||
			falta_leer ||
			eventos.some((evento) => !evento.contrastado && !evento_coincide(evento))
		) {
			// Se baja antes de consultar: si vuelve a subir durante la espera, se lee otra vez.
			falta_leer = false;
			ultima_consulta = Date.now();
			if (cambio_pedido) {
				const { empresa } = cambio_pedido;
				cambio_pedido = null;
				try {
					mostrar_contexto(await enviar_cambio(empresa));
					empresa_conocida = obtener_contexto().company;
					empresa_sin_respuesta = null;
				} catch (err) {
					error = err;
					falta_leer = true;
					empresa_sin_respuesta = empresa;
				}
				continue;
			}
			eventos.forEach((evento) => {
				evento.contrastado = true;
			});
			try {
				mostrar_contexto(await leer_contexto_servidor());
			} catch (err) {
				error = error || err;
				falta_leer = true;
				if (!cambio_pedido) {
					clearTimeout(temporizador_reintento);
					if (!err.sin_sesion) {
						temporizador_reintento = setTimeout(sincronizar, ESPERA_REINTENTO_MS);
					}
					break;
				}
			}
		}

		sincronizando = false;
		terminar_sincronizacion(empresa_antes, error);
	}

	// Responde a quien pidió cambios, avisa si el cambio vino de otra pestaña y recarga la vista
	// cuando la empresa cambió sin que nadie de aquí vaya a hacerlo.
	function terminar_sincronizacion(empresa_antes, error) {
		const ctx = obtener_contexto();
		const coincidentes = eventos.filter(evento_coincide);
		const cumplidas = falta_leer
			? []
			: esperas.filter((espera) => espera.empresa && espera.empresa === ctx.company);

		esperas.forEach((espera) => {
			if (cumplidas.includes(espera)) {
				espera.resolve(ctx);
			} else {
				espera.reject(error || new Error("La empresa de trabajo quedó en otro valor"));
			}
		});
		esperas = [];

		const cambio_propio =
			cumplidas.length > 0 || coincidentes.some((evento) => evento.propio);
		const cambio_ajeno =
			!cambio_propio &&
			Boolean(ctx.company) &&
			ctx.company !== empresa_conocida &&
			(coincidentes.length > 0 ||
				(revision_externa && !falta_leer && ctx.company !== empresa_sin_respuesta));
		if (cambio_propio || cambio_ajeno) {
			empresa_conocida = ctx.company;
		}
		if (!falta_leer) {
			eventos = [];
			revision_externa = false;
		}

		if (!ctx.requiere_eleccion) {
			cerrar_selector_obligatorio();
		}
		if (!es_ruta_de_espacio(ruta_actual())) {
			return;
		}
		if (cambio_ajeno) {
			frappe.show_alert(
				{
					message: __("La empresa de trabajo cambió a {0} en otra pestaña.", [
						escapar(ctx.company),
					]),
					indicator: "blue",
				},
				7
			);
		}
		if (ctx.company !== empresa_antes && !cumplidas.length) {
			recargar_vista_actual();
			exigir_eleccion_si_corresponde();
		}
	}

	function recargar_vista_actual() {
		const ruta = ruta_actual();
		if (!ruta.length) {
			return;
		}
		if (ruta[0] === "List" && window.cur_list && typeof window.cur_list.refresh === "function") {
			recargar_lista(window.cur_list, ruta[1]);
			return;
		}
		if (ruta[0] === "query-report" && frappe.query_report) {
			poner_al_dia_reporte();
			return;
		}
		if (frappe.router && typeof frappe.router.route === "function") {
			frappe.router.route();
		}
	}

	// Quita el período (es de la empresa anterior), pone la empresa vigente donde había un filtro
	// de empresa y conserva los demás filtros.
	function filtros_para_empresa(filtros, company, doctype) {
		const nuevos = [];
		let ya_puso_company = false;
		for (const filtro of filtros) {
			const campo = filtro && filtro[1];
			if (campo === "periodo") {
				continue;
			}
			if (campo === "company" && company) {
				if (!ya_puso_company) {
					const vigente = filtro[2] === "=" && filtro[3] === company;
					nuevos.push(vigente ? filtro : [filtro[0] || doctype, "company", "=", company]);
					ya_puso_company = true;
				}
				continue;
			}
			nuevos.push(filtro);
		}
		return nuevos;
	}

	async function recargar_lista(lista, doctype) {
		const area = lista.filter_area;
		if (area && area._kf_ajustando) {
			// El ajuste en curso compara con la empresa vigente antes de terminar.
			return;
		}
		if (
			DOCTYPES_ESPACIO.has(doctype) &&
			lista.doctype === doctype &&
			area &&
			typeof area.get === "function" &&
			typeof area.clear === "function" &&
			typeof area.set === "function"
		) {
			await ajustar_filtros_lista(lista, area);
		}
		const ruta = ruta_actual();
		if (window.cur_list === lista && ruta[0] === "List" && ruta[1] === doctype) {
			// Con «Cargar más» en curso, start apunta a la página siguiente de la empresa anterior.
			lista.start = 0;
			lista.last_args = null;
			lista.refresh();
		}
	}

	async function ajustar_filtros_lista(lista, area) {
		// Se parte siempre de los filtros que tenía la persona: si clear o set falla a medias,
		// el siguiente intento los repone completos. También se reponen si ya salió de la lista.
		const originales = area.get() || [];
		const deseados = () =>
			filtros_para_empresa(originales, obtener_contexto().company, lista.doctype);
		let aplicados = JSON.stringify(originales);
		if (JSON.stringify(deseados()) === aplicados) {
			return;
		}

		const refrescar_original = area.debounced_refresh_list_view;
		area._kf_ajustando = true;
		area.debounced_refresh_list_view = () => {};
		let fallos = 0;
		try {
			while (fallos < 3 && JSON.stringify(deseados()) !== aplicados) {
				const nuevos = deseados();
				const texto = JSON.stringify(nuevos);
				try {
					await area.clear(false);
					await area.set(nuevos);
					aplicados = texto;
				} catch (err) {
					console.error(err);
					aplicados = null;
					fallos += 1;
				}
			}
		} finally {
			area.debounced_refresh_list_view = refrescar_original;
			area.trigger_refresh = true;
			area._kf_ajustando = false;
		}
		if (aplicados === null) {
			frappe.show_alert(
				{
					message: __(
						"No se pudieron conservar los filtros de la lista {0} al cambiar de empresa. Revíselos antes de continuar.",
						[escapar(__(lista.doctype))]
					),
					indicator: "orange",
				},
				15
			);
		}
	}

	// Usa set_input, como Frappe con los valores por defecto (query_report.js, setup_filters):
	// es inmediato y no dispara onchange ni toca _no_refresh, así que quien llama decide
	// si refresca. Devuelve si cambió la empresa.
	function poner_empresa_en_reporte(report) {
		const filtro = report.get_filter("company", false);
		if (!filtro) {
			return false;
		}
		const { company } = obtener_contexto();
		// Sin empresa de trabajo el filtro queda vacío: no conserva la anterior.
		const cambia = (filtro.get_value() || "") !== (company || "");
		if (cambia) {
			filtro.set_input(company || "");
			const periodo = report.get_filter("periodo", false);
			if (periodo) {
				periodo.set_input("");
			}
			report.previous_filters = null;
		}
		filtro.df.read_only = company ? 1 : 0;
		filtro.refresh();
		return cambia;
	}

	// frappe.query_report es una sola instancia para todos los reportes: solo se toca si el que
	// está en pantalla es uno de los nuestros y sus filtros ya son los que preparó su onload.
	function poner_al_dia_reporte() {
		const report = frappe.query_report;
		const ruta = ruta_actual();
		if (
			!report ||
			ruta[0] !== "query-report" ||
			ruta[1] !== report.report_name ||
			!REPORTES_ESPACIO.has(report.report_name) ||
			!filtro_empresa_reporte ||
			report.get_filter("company", false) !== filtro_empresa_reporte
		) {
			return;
		}
		if (!poner_empresa_en_reporte(report)) {
			return;
		}
		// Se cancela la consulta en curso: mostraría los datos de la empresa anterior.
		report.last_ajax?.abort?.();
		report.toggle_report(false);
		try {
			// Pide en pantalla los filtros que faltan. Se comprueba antes de llamar a refresh()
			// porque este puede ejecutarse hasta 300 ms después y lanzar fuera de aquí.
			report.get_filter_values(true);
		} catch (err) {
			if (err !== "Filter missing") {
				throw err;
			}
			return;
		}
		report.refresh();
	}

	function abrir_selector({ obligatorio = false } = {}) {
		if (!tiene_rol_app()) {
			return;
		}
		if (
			dialogo_selector_abierto &&
			(dialogo_selector_abierto.display || dialogo_selector_abierto.is_visible)
		) {
			return;
		}

		const ctx = obtener_contexto();
		const empresas = Array.isArray(ctx.empresas) ? ctx.empresas : [];
		if (!empresas.length) {
			frappe.msgprint(
				__("No tiene empresas asignadas. Pida acceso a la administración del despacho.")
			);
			return;
		}

		const opciones_dialogo = {
			title: __("Elija la empresa de trabajo"),
			static: Boolean(obligatorio),
			fields: [
				{
					fieldname: "lista_empresas_html",
					fieldtype: "HTML",
				},
			],
		};

		if (obligatorio) {
			opciones_dialogo.secondary_action_label = __("Ir al panel del despacho");
			opciones_dialogo.secondary_action = () => {
				dialogo.hide();
				frappe.set_route("panel-despacho");
			};
		}

		const dialogo = new frappe.ui.Dialog(opciones_dialogo);
		dialogo._kf_obligatorio = Boolean(obligatorio);
		dialogo_selector_abierto = dialogo;

		const filas_html = empresas
			.map((emp) => {
				const estilo = estilo_color(emp.color);
				const color_muestra = estilo ? estilo.fondo : "#94A3B8";
				const activa = ctx.company === emp.company;
				const insignia = activa
					? `<span class="indicator-pill green">${escapar(__("Actual"))}</span>`
					: "";
				return `
					<button
						type="button"
						class="kf-selector-empresa-opcion ${activa ? "kf-activa" : ""}"
						data-company="${escapar(emp.company)}"
					>
						<span class="kf-selector-empresa-izq">
							<span class="kf-selector-empresa-muestra" style="background-color: ${escapar(color_muestra)};"></span>
							<span>${escapar(emp.company)}</span>
						</span>
						${insignia}
					</button>
				`;
			})
			.join("");

		const $wrapper = dialogo.fields_dict.lista_empresas_html.$wrapper;
		$wrapper.html(`<div class="kf-selector-empresas-lista">${filas_html}</div>`);

		$wrapper.on("click", ".kf-selector-empresa-opcion", async (evento) => {
			const empresa = $(evento.currentTarget).attr("data-company");
			if (!empresa) {
				return;
			}
			$wrapper.find(".kf-selector-empresa-opcion").prop("disabled", true);
			try {
				await fijar_empresa(empresa, { recargar: false });
				dialogo.hide();
				if (es_ruta_de_espacio(ruta_actual())) {
					recargar_vista_actual();
				}
			} catch {
				$wrapper.find(".kf-selector-empresa-opcion").prop("disabled", false);
			}
		});

		dialogo.$wrapper.on("hidden.bs.modal", () => {
			if (dialogo_selector_abierto === dialogo) {
				dialogo_selector_abierto = null;
			}
		});

		dialogo.show();
		if (obligatorio) {
			dialogo.get_close_btn().hide();
		}
	}

	function mostrar_bloqueo_otra_empresa({ empresa, es_pantalla = false, al_cambiar, al_cancelar }) {
		const mensaje = es_pantalla
			? __("Esta pantalla es de {0}. Cambie la empresa de trabajo para abrirla.", [
					escapar(empresa),
				])
			: __("Este documento es de {0}. Cambie la empresa de trabajo para abrirlo.", [
					escapar(empresa),
				]);

		let resuelto = false;
		const ejecutar_cancelacion = () => {
			if (resuelto) {
				return;
			}
			resuelto = true;
			if (typeof al_cancelar === "function") {
				al_cancelar();
			} else {
				frappe.set_route("panel-despacho");
			}
		};

		const dialogo = new frappe.ui.Dialog({
			title: __("Otra empresa de trabajo"),
			fields: [
				{
					fieldname: "mensaje_html",
					fieldtype: "HTML",
					options: `<p class="mb-0">${mensaje}</p>`,
				},
			],
			primary_action_label: __("Cambiar a {0} y abrir", [empresa]),
			primary_action: async () => {
				dialogo.get_primary_btn().prop("disabled", true);
				try {
					await fijar_empresa(empresa, { recargar: false });
					if (resuelto) {
						return;
					}
					resuelto = true;
					dialogo.hide();
					if (typeof al_cambiar === "function") {
						al_cambiar();
					}
				} catch {
					if (!resuelto) {
						dialogo.get_primary_btn().prop("disabled", false);
					}
				}
			},
			secondary_action_label: __("Volver"),
			secondary_action: () => {
				dialogo.hide();
				ejecutar_cancelacion();
			},
			onhide: () => {
				ejecutar_cancelacion();
			},
		});
		dialogo.show();
	}

	function exigir_eleccion_si_corresponde() {
		if (!tiene_rol_app()) {
			return;
		}
		const ctx = obtener_contexto();
		if (ctx.requiere_eleccion && !ctx.company && es_ruta_de_espacio(ruta_actual())) {
			abrir_selector({ obligatorio: true });
		}
	}

	function configurar_realtime() {
		if (!tiene_rol_app() || !frappe.realtime || typeof frappe.realtime.on !== "function") {
			return;
		}
		frappe.realtime.on(EVENTO_CONTEXTO, (mensaje) => {
			if (!mensaje || typeof mensaje !== "object") {
				return;
			}
			eventos.push({ ctx: mensaje, propio: mensaje.origen === ID_PESTANA, contrastado: false });
			sincronizar();
		});
		// Los eventos publicados sin conexión se pierden. «connect» se emite en cada conexión.
		frappe.realtime.on("connect", revisar_contexto);
	}

	function revisar_al_volver_a_la_pestana() {
		if (
			document.visibilityState === "visible" &&
			Date.now() - ultima_consulta >= VIGENCIA_CONSULTA_MS
		) {
			revisar_contexto();
		}
	}

	function sigue_en_ruta_documento(doctype, name) {
		const actual = ruta_actual();
		if (!Array.isArray(actual) || actual[0] !== "Form" || actual[1] !== doctype) {
			return false;
		}
		return actual.slice(2).join("/") === name;
	}

	// Enganche del enrutador de Frappe v17 (frappe/public/js/frappe/views/formview.js):
	// interceptamos FormFactory.prototype.show_doc antes de que with_doc dispare getdoc
	// y muestre el 403 genérico de permisos, para mostrar el mensaje claro de §8.
	function instalar_interceptor_formularios() {
		const FormFactory = frappe.views && frappe.views.FormFactory;
		if (!FormFactory || !FormFactory.prototype || FormFactory.prototype._kf_espacio_envuelto) {
			return;
		}
		const show_doc_original = FormFactory.prototype.show_doc;
		FormFactory.prototype._kf_espacio_envuelto = true;

		FormFactory.prototype.show_doc = function (route) {
			const doctype = Array.isArray(route) ? route[1] : null;
			const name = Array.isArray(route) ? route.slice(2).join("/") : "";

			if (
				!tiene_rol_app() ||
				!doctype ||
				!DOCTYPES_ESPACIO.has(doctype) ||
				!name ||
				name.startsWith("new-")
			) {
				return show_doc_original.call(this, route);
			}

			const ctx = obtener_contexto();
			if (!ctx.company) {
				if (ctx.requiere_eleccion) {
					abrir_selector({ obligatorio: true });
					return;
				}
				return show_doc_original.call(this, route);
			}

			const doc_local = frappe.get_doc(doctype, name);
			if (doc_local && doc_local.company === ctx.company) {
				return show_doc_original.call(this, route);
			}

			frappe.call({
				method: "kontaflow_sv.api.empresa_de_documento",
				type: "GET",
				args: { doctype, name },
				silent: true,
				callback: (r) => {
					if (!sigue_en_ruta_documento(doctype, name)) {
						return;
					}
					const empresa_doc = r && r.message && r.message.company;
					const empresa_actual = obtener_contexto().company;
					if (empresa_doc && empresa_actual && empresa_doc !== empresa_actual) {
						mostrar_bloqueo_otra_empresa({
							empresa: empresa_doc,
							es_pantalla: false,
							al_cambiar: () => {
								frappe.model.remove_from_locals(doctype, name);
								show_doc_original.call(this, route);
							},
						});
						return;
					}
					show_doc_original.call(this, route);
				},
				error: () => {
					if (!sigue_en_ruta_documento(doctype, name)) {
						return;
					}
					show_doc_original.call(this, route);
				},
			});
		};
	}

	function configurar_filtro_empresa_reporte(report) {
		if (!report || !tiene_rol_app() || !REPORTES_ESPACIO.has(report.report_name)) {
			return;
		}
		// Se llama desde onload; Frappe refresca el reporte una vez al terminar.
		poner_empresa_en_reporte(report);
		filtro_empresa_reporte = report.get_filter("company", false);
		$(document)
			.off("kf_contexto_trabajo_cambiado.kf_reporte")
			.on("kf_contexto_trabajo_cambiado.kf_reporte", poner_al_dia_reporte);
	}

	function iniciar() {
		if (iniciado) {
			return;
		}
		iniciado = true;
		empresa_conocida = obtener_contexto().company;
		ultima_consulta = Date.now();
		instalar_interceptor_formularios();
		renderizar_franja();
		configurar_realtime();
		if (tiene_rol_app()) {
			document.addEventListener("visibilitychange", revisar_al_volver_a_la_pestana);
		}
		exigir_eleccion_si_corresponde();

		if (frappe.router && typeof frappe.router.on === "function") {
			frappe.router.on("change", () => {
				renderizar_franja();
				exigir_eleccion_si_corresponde();
				// Al volver a un reporte ya cargado, Frappe conserva sus filtros. Si la ruta trae
				// filtros, lo carga de nuevo y onload pone la empresa.
				if (!frappe.has_route_options()) {
					poner_al_dia_reporte();
				}
			});
		}
	}

	// Se instala el interceptor de formularios en cuanto carga el script (antes de startup/set_route)
	// para cubrir la carga en frío directa a una URL de documento.
	instalar_interceptor_formularios();
	$(document).on("startup", iniciar);
	$(document).on("app_ready", iniciar);

	kontaflow.espacio_trabajo = {
		obtener_contexto,
		empresa_activa: () => obtener_contexto().company || "",
		paleta: obtener_paleta,
		estilo_color,
		fijar_empresa,
		abrir_selector,
		mostrar_bloqueo_otra_empresa,
		configurar_filtro_empresa_reporte,
		renderizar_franja,
	};
})();
