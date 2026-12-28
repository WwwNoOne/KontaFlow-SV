app_name = "kontaflow_sv"
app_title = "KontaFlow SV"
app_publisher = "KontaFlow"
app_description = "Contabilidad automatizada para El Salvador con DTE e IA"
app_email = "dev@kontaflow.invalid"
app_license = "mit"

# Send non-GET requests for this app's endpoints as native `application/json`
# bodies instead of form-encoded, per-key JSON-stringified values.
use_json_request_body = True

# Apps
# ------------------

required_apps = ["erpnext"]

# Each item in the list will be shown as an app in the apps page
add_to_apps_screen = [
	{
		"name": "kontaflow_sv",
		"logo": "/assets/kontaflow_sv/images/kontaflow.svg",
		"title": "KontaFlow SV",
		"route": "/desk/panel-despacho",
		"has_permission": "kontaflow_sv.api.tiene_acceso_app",
	}
]

# The dock, the rail down the left of the desk, is a document rather than a hook. Author it in
# Manage Dock on a developer-mode site and press Export to App, and it is written to
# `kontaflow_sv/dock/kontaflow_sv/kontaflow_sv.json` for git to carry. An app that ships none has no
# rail: its sidebar gets a switcher in the header instead.
#
# A companion app, one that extends a host app rather than standing on its own, says so with
# `mount_on` on that same record, and its entries are appended to the host's rail. Mounting keeps
# the companion off the apps screen, so it takes precedence over any add_to_apps_screen above.

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
app_include_css = ["/assets/kontaflow_sv/css/espacio_trabajo.css"]
app_include_js = [
	"/assets/kontaflow_sv/js/mensajes_servidor.js",
	"/assets/kontaflow_sv/js/espacio_trabajo.js",
	"/assets/kontaflow_sv/js/clasificacion_anexos.js",
	"/assets/kontaflow_sv/js/libro_compras.js",
	"/assets/kontaflow_sv/js/libro_ventas.js",
	"/assets/kontaflow_sv/js/anexos_f07.js",
]

# include js, css files in header of web template
# web_include_css = "/assets/kontaflow_sv/css/kontaflow_sv.css"
# web_include_js = "/assets/kontaflow_sv/js/kontaflow_sv.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "kontaflow_sv/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {
	"Company": "public/js/company.js",
	"Supplier": ["public/js/campos_fiscales.js", "public/js/supplier.js"],
	"Customer": "public/js/campos_fiscales.js",
}
doctype_list_js = {
	"KontaFlow DTE Compra": "public/js/kontaflow_dte_compra_list.js",
	"KontaFlow DTE Venta": "public/js/kontaflow_dte_venta_list.js",
}
# doctype_kanban_js = {"doctype" : "public/js/doctype_kanban.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "kontaflow_sv/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Setup Wizard
# ------------

# open a fresh site's setup in this app's own UI instead of the desk wizard.
# must be a non-desk route (not under /desk or /app); to customize setup within
# desk, use setup_wizard_stages / setup_wizard_complete instead.
# setup_wizard_url = "/kontaflow_sv/setup"

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "kontaflow_sv.utils.jinja_methods",
# 	"filters": "kontaflow_sv.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "kontaflow_sv.install.before_install"
after_install = [
	"kontaflow_sv.catalogos.sincronizar.sincronizar_catalogos",
	"kontaflow_sv.configuracion.campos_fiscales.instalar_campos_fiscales",
	"kontaflow_sv.proveedores.servicio.instalar_campos_proveedor",
	"kontaflow_sv.clientes.servicio.instalar_campos_cliente",
	"kontaflow_sv.factura_compra.servicio.instalar_campos_factura_compra",
	"kontaflow_sv.factura_venta.servicio.instalar_campos_factura_venta",
	"kontaflow_sv.configuracion.cuentas_enlace.instalar_cuentas_enlace_campos",
	"kontaflow_sv.configuracion.inventario.instalar_campos_inventario",
	"kontaflow_sv.configuracion.impuestos_sv.instalar_campos_plantillas_impuesto",
	"kontaflow_sv.configuracion.alta_empresa.instalar_campos_alta_empresa",
	"kontaflow_sv.clasificacion.servicio.instalar_campos_clasificacion",
	"kontaflow_sv.anexos_f07.servicio.instalar_campos_anexos_f07",
	"kontaflow_sv.configuracion.idioma_es_sv.instalar_idioma_es_sv",
	"kontaflow_sv.usuarios.instalacion.instalar_perfiles_y_roles",
	"kontaflow_sv.usuarios.espacio.instalar_campos_color_empresa",
]
after_migrate = [
	"kontaflow_sv.catalogos.sincronizar.sincronizar_catalogos",
	"kontaflow_sv.configuracion.campos_fiscales.instalar_campos_fiscales",
	"kontaflow_sv.proveedores.servicio.instalar_campos_proveedor",
	"kontaflow_sv.clientes.servicio.instalar_campos_cliente",
	"kontaflow_sv.factura_compra.servicio.instalar_campos_factura_compra",
	"kontaflow_sv.factura_venta.servicio.instalar_campos_factura_venta",
	"kontaflow_sv.configuracion.cuentas_enlace.instalar_cuentas_enlace_campos",
	"kontaflow_sv.configuracion.inventario.instalar_campos_inventario",
	"kontaflow_sv.configuracion.impuestos_sv.instalar_campos_plantillas_impuesto",
	"kontaflow_sv.configuracion.alta_empresa.instalar_campos_alta_empresa",
	"kontaflow_sv.clasificacion.servicio.instalar_campos_clasificacion",
	"kontaflow_sv.anexos_f07.servicio.instalar_campos_anexos_f07",
	"kontaflow_sv.configuracion.idioma_es_sv.instalar_idioma_es_sv",
	"kontaflow_sv.usuarios.instalacion.instalar_perfiles_y_roles",
	"kontaflow_sv.usuarios.espacio.instalar_campos_color_empresa",
]

# Uninstallation
# ------------

# before_uninstall = "kontaflow_sv.uninstall.before_uninstall"
# after_uninstall = "kontaflow_sv.uninstall.after_uninstall"

# Disable / Enable
# ----------------
# Called when this app is logically disabled or re-enabled on a site,
# without uninstalling it. Use this to hide/restore fields this app adds
# to other apps' doctypes.

# before_disable = "kontaflow_sv.uninstall.before_disable"
# after_disable = "kontaflow_sv.uninstall.after_disable"
# before_enable = "kontaflow_sv.install.before_enable"
# after_enable = "kontaflow_sv.install.after_enable"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "kontaflow_sv.utils.before_app_install"
# after_app_install = "kontaflow_sv.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "kontaflow_sv.utils.before_app_uninstall"
# after_app_uninstall = "kontaflow_sv.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "kontaflow_sv.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "kontaflow_sv.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "kontaflow_sv.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["kontaflow_sv.search.awesomebar_results"]

# Permissions
# -----------
# Permissions evaluated in scripted ways

boot_session = "kontaflow_sv.usuarios.espacio.boot_session"

permission_query_conditions = {
	"KontaFlow DTE Compra": "kontaflow_sv.usuarios.espacio.permission_query_conditions",
	"KontaFlow DTE Venta": "kontaflow_sv.usuarios.espacio.permission_query_conditions",
	"KontaFlow Periodo": "kontaflow_sv.usuarios.espacio.permission_query_conditions",
	"KontaFlow Descarga Anexo": "kontaflow_sv.usuarios.espacio.permission_query_conditions",
	"KontaFlow F07 Presentado": "kontaflow_sv.usuarios.espacio.permission_query_conditions",
}

has_permission = {
	"KontaFlow DTE Compra": "kontaflow_sv.usuarios.espacio.has_permission",
	"KontaFlow DTE Venta": "kontaflow_sv.usuarios.espacio.has_permission",
	"KontaFlow Periodo": "kontaflow_sv.usuarios.espacio.has_permission",
	"KontaFlow Descarga Anexo": "kontaflow_sv.usuarios.espacio.has_permission",
	"KontaFlow F07 Presentado": "kontaflow_sv.usuarios.espacio.has_permission",
}

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	"Company": {
		"validate": [
			"kontaflow_sv.configuracion.campos_fiscales.validar_campos_fiscales_doc",
			"kontaflow_sv.configuracion.cuentas_enlace.validar_cuentas_enlace_doc",
			"kontaflow_sv.configuracion.inventario.validar_inventario_company_doc",
			"kontaflow_sv.clasificacion.servicio.validar_clasificacion_company_doc",
			"kontaflow_sv.anexos_f07.servicio.validar_renta_company_doc",
		],
		"on_update": "kontaflow_sv.configuracion.cuentas_enlace.asignar_tipos_cuenta_doc",
	},
	"Supplier": {
		"validate": [
			"kontaflow_sv.configuracion.campos_fiscales.validar_campos_fiscales_doc",
			"kontaflow_sv.proveedores.servicio.validar_proveedor_doc",
		],
	},
	"Customer": {
		"validate": [
			"kontaflow_sv.configuracion.campos_fiscales.validar_campos_fiscales_doc",
			"kontaflow_sv.clientes.servicio.validar_cliente_doc",
		],
	},
	"Purchase Invoice": {
		"validate": "kontaflow_sv.factura_compra.servicio.validar_enlace_dte_en_factura",
		"before_submit": "kontaflow_sv.factura_compra.servicio.controlar_factura_antes_de_contabilizar",
		"on_submit": "kontaflow_sv.factura_compra.servicio.sincronizar_dte_al_contabilizar",
		"on_cancel": "kontaflow_sv.factura_compra.servicio.sincronizar_dte_al_cancelar",
		"on_trash": "kontaflow_sv.factura_compra.servicio.sincronizar_dte_al_eliminar",
	},
	"Sales Invoice": {
		"validate": "kontaflow_sv.factura_venta.servicio.validar_enlace_dte_en_factura_venta",
		"before_submit": "kontaflow_sv.factura_venta.servicio.controlar_factura_venta_antes_de_contabilizar",
		"on_submit": "kontaflow_sv.factura_venta.servicio.sincronizar_dte_venta_al_contabilizar",
		"on_cancel": "kontaflow_sv.factura_venta.servicio.sincronizar_dte_venta_al_cancelar",
		"on_trash": "kontaflow_sv.factura_venta.servicio.sincronizar_dte_venta_al_eliminar",
	},
	"File": {
		"before_validate": "kontaflow_sv.periodo.f07_presentado.proteger_archivo_presentado",
		"on_trash": "kontaflow_sv.periodo.servicio.proteger_libro_congelado_al_eliminar",
	},
	"DocShare": {
		"validate": "kontaflow_sv.usuarios.espacio.impedir_compartir_documento_espacio",
	},
}

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"kontaflow_sv.tasks.all"
# 	],
# 	"daily": [
# 		"kontaflow_sv.tasks.daily"
# 	],
# 	"hourly": [
# 		"kontaflow_sv.tasks.hourly"
# 	],
# 	"weekly": [
# 		"kontaflow_sv.tasks.weekly"
# 	],
# 	"monthly": [
# 		"kontaflow_sv.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "kontaflow_sv.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "kontaflow_sv.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "kontaflow_sv.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "kontaflow_sv.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["kontaflow_sv.utils.before_request"]
# after_request = ["kontaflow_sv.utils.after_request"]

# Job Events
# ----------
# before_job = ["kontaflow_sv.utils.before_job"]
# after_job = ["kontaflow_sv.utils.after_job"]

# after_file_upload = ["kontaflow_sv.utils.after_file_upload"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"kontaflow_sv.auth.validate"
# ]

# on_social_login = "kontaflow_sv.auth.on_social_login"

# Automatically update python controller files with type annotations for this app.
export_python_type_annotations = True

# Require all whitelisted methods to have type annotations
require_type_annotated_api_methods = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []

