frappe.pages["usuarios-despacho"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Usuarios del despacho"),
		single_column: true,
	});

	wrapper.usuarios_despacho = new kontaflow.UsuariosDespacho(page);
};

frappe.pages["usuarios-despacho"].refresh = function (wrapper) {
	wrapper.usuarios_despacho?.cargar();
};

frappe.provide("kontaflow");

const PERFIL_ADMIN_DESPACHO = "Administración del despacho";

function escapar_usuarios(valor) {
	return frappe.utils.escape_html(valor == null ? "" : String(valor));
}

function formatear_ultimo_acceso(valor) {
	if (!valor) {
		return __("Nunca");
	}
	try {
		return frappe.datetime.prettyDate(valor);
	} catch (_e) {
		return String(valor);
	}
}

function mostrar_dialogo_enlace_contrasena(usuario, enlace, correo_enviado) {
	const aviso_correo = correo_enviado
		? `<p class="text-muted small mb-2">${escapar_usuarios(
				__("También se envió una invitación por correo electrónico.")
			)}</p>`
		: "";

	const dialogo = new frappe.ui.Dialog({
		title: __("Enlace para crear la contraseña"),
		fields: [
			{
				fieldname: "contenido_enlace",
				fieldtype: "HTML",
			},
		],
		primary_action_label: __("Cerrar"),
		primary_action() {
			dialogo.hide();
		},
	});

	const html = `
		<p class="mb-2"><strong>${escapar_usuarios(usuario)}</strong></p>
		<p class="mb-3">${escapar_usuarios(__("Envíe este enlace al usuario; sirve una sola vez."))}</p>
		${aviso_correo}
		<div class="kf-enlace-caja">
			<input type="text" class="form-control" readonly value="${escapar_usuarios(enlace)}" data-campo="kf-enlace-url">
			<button type="button" class="btn btn-default btn-sm" data-accion="kf-copiar-enlace">${escapar_usuarios(__("Copiar"))}</button>
		</div>
	`;
	const $wrapper = dialogo.fields_dict.contenido_enlace.$wrapper;
	$wrapper.html(html);
	$wrapper.on("click", '[data-accion="kf-copiar-enlace"]', () => {
		const texto = $wrapper.find('[data-campo="kf-enlace-url"]').val() || "";
		if (frappe.utils.copy_to_clipboard) {
			frappe.utils.copy_to_clipboard(texto);
		} else if (navigator.clipboard && navigator.clipboard.writeText) {
			navigator.clipboard.writeText(texto);
		}
		frappe.show_alert({
			message: __("Enlace copiado al portapapeles."),
			indicator: "green",
		});
	});
	dialogo.show();
}

kontaflow.UsuariosDespacho = class UsuariosDespacho {
	constructor(page) {
		this.page = page;
		this.datos = null;
		this._cargando = false;
		this.$contenedor = $('<div class="kf-usuarios-contenedor"></div>').appendTo(this.page.main);

		this.page.set_primary_action(__("Nuevo usuario"), () => this.abrir_dialogo_nuevo(), "add");
		this.page.set_secondary_action(__("Actualizar"), () => this.cargar());
		this.enlazar_eventos();
		this.cargar();
	}

	cargar() {
		if (this._cargando) {
			return;
		}
		this._cargando = true;
		this.$contenedor.html(
			`<div class="text-muted p-4">${escapar_usuarios(__("Cargando usuarios del despacho..."))}</div>`
		);

		frappe.call({
			method: "kontaflow_sv.api.listar_usuarios_despacho",
			type: "GET",
			callback: (r) => {
				this._cargando = false;
				this.datos = r?.message || { perfiles: [], empresas: [], usuarios: [] };
				this.renderizar();
			},
			error: () => {
				this._cargando = false;
				this.$contenedor.html(
					`<div class="alert alert-danger">${escapar_usuarios(
						__("No se pudo cargar la lista de usuarios del despacho.")
					)}</div>`
				);
			},
		});
	}

	_buscar_usuario(nombre) {
		return (this.datos?.usuarios || []).find((u) => u.name === nombre) || null;
	}

	renderizar() {
		const usuarios = this.datos?.usuarios || [];
		const empresas = this.datos?.empresas || [];

		const tabla_html = this.renderizar_tabla_usuarios(usuarios);
		const matriz_html = this.renderizar_matriz(usuarios, empresas);

		this.$contenedor.html(`
			<div class="kf-usuarios-seccion">
				<h4 class="kf-usuarios-seccion-titulo">${escapar_usuarios(__("Usuarios"))}</h4>
				<p class="kf-usuarios-seccion-subtitulo">${escapar_usuarios(
					__("Administre los perfiles, el estado y los enlaces de contraseña del equipo del despacho.")
				)}</p>
				<div class="kf-usuarios-tabla-envoltura">${tabla_html}</div>
			</div>
			<div class="kf-usuarios-seccion">
				<h4 class="kf-usuarios-seccion-titulo">${escapar_usuarios(__("Matriz usuarios × empresas"))}</h4>
				<p class="kf-usuarios-seccion-subtitulo">${escapar_usuarios(
					__("Marque o desmarque las empresas a las que tiene acceso cada usuario.")
				)}</p>
				<div class="kf-usuarios-tabla-envoltura">${matriz_html}</div>
			</div>
		`);
	}

	renderizar_tabla_usuarios(usuarios) {
		if (!usuarios.length) {
			return `<p class="text-muted mb-0">${escapar_usuarios(
				__("Aún no hay usuarios del despacho registrados.")
			)}</p>`;
		}

		const filas = usuarios
			.map((u) => {
				const empresas_texto = u.es_admin
					? `<span class="text-muted">${escapar_usuarios(__("Todas"))}</span>`
					: u.empresas.length
						? escapar_usuarios(u.empresas.join(", "))
						: `<span class="text-danger">${escapar_usuarios(__("Sin empresas"))}</span>`;

				const estado_pill = u.enabled
					? `<span class="indicator-pill green">${escapar_usuarios(__("Activo"))}</span>`
					: `<span class="indicator-pill gray">${escapar_usuarios(__("Inactivo"))}</span>`;

				const perfil_texto = u.perfil
					? escapar_usuarios(u.perfil)
					: `<span class="text-muted">${escapar_usuarios(__("Sin perfil"))}</span>`;

				const btn_estado = u.enabled
					? `<button type="button" class="btn btn-xs btn-default" data-accion="desactivar" data-usuario="${escapar_usuarios(u.name)}" ${u.es_actual ? "disabled" : ""}>${escapar_usuarios(__("Desactivar"))}</button>`
					: `<button type="button" class="btn btn-xs btn-default" data-accion="reactivar" data-usuario="${escapar_usuarios(u.name)}">${escapar_usuarios(__("Reactivar"))}</button>`;

				const btn_enlace = u.enabled
					? `<button type="button" class="btn btn-xs btn-default" data-accion="enlace" data-usuario="${escapar_usuarios(u.name)}">${escapar_usuarios(__("Enlace de contraseña"))}</button>`
					: "";

				return `
					<tr>
						<td><strong>${escapar_usuarios(u.full_name)}</strong></td>
						<td>${escapar_usuarios(u.email)}</td>
						<td>${perfil_texto}</td>
						<td>${empresas_texto}</td>
						<td>${estado_pill}</td>
						<td class="text-muted">${escapar_usuarios(formatear_ultimo_acceso(u.last_active))}</td>
						<td>
							<div class="kf-usuarios-acciones">
								<button type="button" class="btn btn-xs btn-default" data-accion="cambiar-perfil" data-usuario="${escapar_usuarios(u.name)}">${escapar_usuarios(__("Cambiar perfil"))}</button>
								${btn_enlace}
								${btn_estado}
							</div>
						</td>
					</tr>
				`;
			})
			.join("");

		return `
			<table class="table table-bordered table-sm kf-usuarios-tabla mb-0">
				<thead>
					<tr>
						<th>${escapar_usuarios(__("Nombre"))}</th>
						<th>${escapar_usuarios(__("Correo"))}</th>
						<th>${escapar_usuarios(__("Perfil"))}</th>
						<th>${escapar_usuarios(__("Empresas asignadas"))}</th>
						<th>${escapar_usuarios(__("Estado"))}</th>
						<th>${escapar_usuarios(__("Último acceso"))}</th>
						<th>${escapar_usuarios(__("Acciones"))}</th>
					</tr>
				</thead>
				<tbody>${filas}</tbody>
			</table>
		`;
	}

	renderizar_matriz(usuarios, empresas) {
		if (!usuarios.length) {
			return `<p class="text-muted mb-0">${escapar_usuarios(
				__("No hay usuarios del despacho para mostrar en la matriz.")
			)}</p>`;
		}
		if (!empresas.length) {
			return `<p class="text-muted mb-0">${escapar_usuarios(
				__("Aún no hay empresas registradas en el sitio.")
			)}</p>`;
		}

		const encabezados = empresas
			.map(
				(e) =>
					`<th class="kf-matriz-col-empresa" title="${escapar_usuarios(e.name)}">${escapar_usuarios(
						e.name
					)}</th>`
			)
			.join("");

		const filas = usuarios
			.map((u) => {
				const celdas = u.es_admin
					? `<td colspan="${empresas.length}" class="kf-matriz-todas">${escapar_usuarios(
							__("Todas")
						)}</td>`
					: empresas
							.map((e) => {
								const marcada = u.empresas.includes(e.name) ? "checked" : "";
								return `
									<td class="kf-matriz-celda">
										<input
											type="checkbox"
											class="kf-matriz-check"
											data-accion="matriz-empresa"
											data-usuario="${escapar_usuarios(u.name)}"
											data-empresa="${escapar_usuarios(e.name)}"
											${marcada}
										>
									</td>
								`;
							})
							.join("");

				return `
					<tr>
						<td>
							<strong>${escapar_usuarios(u.full_name)}</strong>
							<div class="text-muted small">${escapar_usuarios(u.perfil || __("Sin perfil"))}</div>
						</td>
						${celdas}
					</tr>
				`;
			})
			.join("");

		return `
			<table class="table table-bordered table-sm kf-matriz-tabla mb-0">
				<thead>
					<tr>
						<th>${escapar_usuarios(__("Usuario"))}</th>
						${encabezados}
					</tr>
				</thead>
				<tbody>${filas}</tbody>
			</table>
		`;
	}

	enlazar_eventos() {
		this.$contenedor
			.off("click.kf_usuarios")
			.on("click.kf_usuarios", '[data-accion="cambiar-perfil"]', (ev) => {
				const usuario = $(ev.currentTarget).attr("data-usuario");
				const registro = this._buscar_usuario(usuario);
				if (registro) {
					this.abrir_dialogo_cambiar_perfil(registro);
				}
			})
			.on("click.kf_usuarios", '[data-accion="enlace"]', (ev) => {
				const usuario = $(ev.currentTarget).attr("data-usuario");
				if (usuario) {
					this.regenerar_enlace(usuario);
				}
			})
			.on("click.kf_usuarios", '[data-accion="desactivar"]', (ev) => {
				const usuario = $(ev.currentTarget).attr("data-usuario");
				if (usuario) {
					this.confirmar_cambio_estado(usuario, 0);
				}
			})
			.on("click.kf_usuarios", '[data-accion="reactivar"]', (ev) => {
				const usuario = $(ev.currentTarget).attr("data-usuario");
				if (usuario) {
					this.confirmar_cambio_estado(usuario, 1);
				}
			});

		this.$contenedor
			.off("change.kf_usuarios_matriz")
			.on("change.kf_usuarios_matriz", '[data-accion="matriz-empresa"]', (ev) => {
				const $check = $(ev.currentTarget);
				const usuario = $check.attr("data-usuario");
				const empresa = $check.attr("data-empresa");
				const asignar = $check.is(":checked") ? 1 : 0;

				$check.prop("disabled", true);
				frappe.call({
					method: "kontaflow_sv.api.asignar_empresa_usuario",
					type: "POST",
					args: {
						usuario,
						company: empresa,
						asignar,
					},
					callback: () => {
						this.cargar();
					},
					error: () => {
						$check.prop("checked", !asignar);
						$check.prop("disabled", false);
					},
				});
			});
	}

	_opciones_empresas_dialogo(seleccionadas) {
		const conjunto = new Set(seleccionadas || []);
		return (this.datos?.empresas || []).map((e) => ({
			label: e.name,
			value: e.name,
			checked: conjunto.has(e.name),
		}));
	}

	abrir_dialogo_nuevo() {
		const perfiles = this.datos?.perfiles || [
			PERFIL_ADMIN_DESPACHO,
			"Contador",
			"Auxiliar",
		];

		const dialogo = new frappe.ui.Dialog({
			title: __("Nuevo usuario del despacho"),
			fields: [
				{
					fieldname: "first_name",
					fieldtype: "Data",
					label: __("Nombre"),
					reqd: 1,
				},
				{
					fieldname: "last_name",
					fieldtype: "Data",
					label: __("Apellido"),
					reqd: 1,
				},
				{
					fieldname: "email",
					fieldtype: "Data",
					options: "Email",
					label: __("Correo electrónico"),
					reqd: 1,
				},
				{
					fieldname: "perfil",
					fieldtype: "Select",
					label: __("Perfil"),
					options: perfiles.join("\n"),
					default: "Contador",
					reqd: 1,
				},
				{
					fieldname: "empresas",
					fieldtype: "MultiCheck",
					label: __("Empresas"),
					options: this._opciones_empresas_dialogo([]),
					depends_on: `eval:doc.perfil !== "${PERFIL_ADMIN_DESPACHO}"`,
				},
			],
			primary_action_label: __("Guardar usuario"),
			primary_action: (valores) => {
				const es_admin = valores.perfil === PERFIL_ADMIN_DESPACHO;
				const empresas = es_admin ? [] : valores.empresas || [];
				if (!es_admin && !empresas.length) {
					frappe.msgprint(__("Asigne al menos una empresa."));
					return;
				}
				frappe.call({
					method: "kontaflow_sv.api.crear_usuario_despacho",
					type: "POST",
					args: {
						first_name: valores.first_name,
						last_name: valores.last_name,
						email: valores.email,
						perfil: valores.perfil,
						empresas,
					},
					freeze: true,
					freeze_message: __("Registrando usuario..."),
					callback: (r) => {
						dialogo.hide();
						const res = r?.message || {};
						this.cargar();
						if (res.enlace_contrasena) {
							mostrar_dialogo_enlace_contrasena(
								res.usuario || valores.email,
								res.enlace_contrasena,
								Boolean(res.correo_enviado)
							);
						}
					},
				});
			},
		});
		dialogo.show();
	}

	abrir_dialogo_cambiar_perfil(usuario) {
		const perfiles = this.datos?.perfiles || [
			PERFIL_ADMIN_DESPACHO,
			"Contador",
			"Auxiliar",
		];

		const dialogo = new frappe.ui.Dialog({
			title: __("Cambiar perfil de {0}", [usuario.full_name]),
			fields: [
				{
					fieldname: "perfil",
					fieldtype: "Select",
					label: __("Perfil"),
					options: perfiles.join("\n"),
					default: usuario.perfil || "Contador",
					reqd: 1,
				},
				{
					fieldname: "empresas",
					fieldtype: "MultiCheck",
					label: __("Empresas"),
					options: this._opciones_empresas_dialogo(usuario.empresas),
					depends_on: `eval:doc.perfil !== "${PERFIL_ADMIN_DESPACHO}"`,
				},
			],
			primary_action_label: __("Guardar cambios"),
			primary_action: (valores) => {
				const es_admin = valores.perfil === PERFIL_ADMIN_DESPACHO;
				const empresas = es_admin ? [] : valores.empresas || [];
				if (!es_admin && !empresas.length) {
					frappe.msgprint(__("Asigne al menos una empresa."));
					return;
				}
				frappe.call({
					method: "kontaflow_sv.api.cambiar_perfil_usuario",
					type: "POST",
					args: {
						usuario: usuario.name,
						perfil: valores.perfil,
						empresas,
					},
					freeze: true,
					freeze_message: __("Actualizando el perfil..."),
					callback: () => {
						dialogo.hide();
						frappe.show_alert({
							message: __("Se actualizó el perfil del usuario."),
							indicator: "green",
						});
						this.cargar();
					},
				});
			},
		});
		dialogo.show();
	}

	regenerar_enlace(usuario) {
		frappe.call({
			method: "kontaflow_sv.api.generar_enlace_contrasena_usuario",
			type: "POST",
			args: { usuario },
			freeze: true,
			freeze_message: __("Generando enlace de contraseña..."),
			callback: (r) => {
				const res = r?.message || {};
				if (res.enlace_contrasena) {
					mostrar_dialogo_enlace_contrasena(usuario, res.enlace_contrasena, false);
				}
			},
		});
	}

	confirmar_cambio_estado(usuario, enabled) {
		const mensaje = enabled
			? __("¿Desea reactivar al usuario «{0}»?", [usuario])
			: __("¿Desea desactivar al usuario «{0}»? No podrá iniciar sesión hasta que lo reactive.", [
					usuario,
				]);
		frappe.confirm(mensaje, () => {
			frappe.call({
				method: "kontaflow_sv.api.cambiar_estado_usuario",
				type: "POST",
				args: { usuario, enabled },
				freeze: true,
				freeze_message: __("Actualizando el estado del usuario..."),
				callback: () => {
					frappe.show_alert({
						message: enabled ? __("Usuario reactivado.") : __("Usuario desactivado."),
						indicator: "green",
					});
					this.cargar();
				},
			});
		});
	}
};
