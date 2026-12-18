// Descarga compartida de los Anexos del F-07 (CSV para el portal y Excel de revisión).

frappe.provide("kontaflow");

kontaflow.descargar_anexo_f07 = async function ({ company, periodo, anexo, formato } = {}) {
	if (!company || !periodo || !anexo) {
		frappe.msgprint(__("Indique la empresa, el período y el anexo para descargar el archivo."));
		return false;
	}

	const mensaje_error = __("No se pudo descargar el anexo del F-07.");
	try {
		const respuesta = await fetch("/api/method/kontaflow_sv.api.exportar_anexo_f07", {
			method: "POST",
			headers: { "X-Frappe-CSRF-Token": frappe.csrf_token },
			body: new URLSearchParams({
				company,
				periodo,
				anexo,
				formato: formato || "csv",
			}),
		});
		if (!respuesta.ok) {
			const error = await respuesta.json().catch(() => ({}));
			const aviso =
				respuesta.status === 403
					? __("No tiene permiso para descargar el anexo del F-07.")
					: mensaje_error;
			kontaflow.mostrar_mensajes_servidor(error, aviso);
			return false;
		}

		const disposicion = respuesta.headers.get("Content-Disposition");
		const nombre = disposicion?.match(/;\s*filename\s*=\s*(?:"([^"]+)"|([^;]+))/i);
		if (!nombre) {
			frappe.msgprint(mensaje_error);
			return false;
		}

		const url = URL.createObjectURL(await respuesta.blob());
		const enlace = document.createElement("a");
		enlace.href = url;
		enlace.download = nombre[1] ?? nombre[2].trim();
		enlace.click();
		setTimeout(() => URL.revokeObjectURL(url), 1000);
		return true;
	} catch {
		frappe.msgprint(mensaje_error);
		return false;
	}
};
