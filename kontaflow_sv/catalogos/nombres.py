CATALOGOS_SOPORTADOS: tuple[str, ...] = (
	"CAT-002",
	"CAT-008",
	"CAT-012",
	"CAT-013",
	"CAT-014",
	"CAT-015",
	"CAT-019",
	"CAT-022",
)

_CATALOGOS_POR_DEPARTAMENTO: frozenset[str] = frozenset({"CAT-008", "CAT-013"})


def nombre_registro_catalogo(catalogo: str, codigo: str, departamento: str | None = None) -> str:
	"""Construye el nombre estable de un registro de ``KontaFlow Catalogo Hacienda``."""
	catalogo_limpio = (catalogo or "").strip()
	codigo_limpio = (codigo or "").strip()
	departamento_limpio = (departamento or "").strip()
	if not catalogo_limpio or not codigo_limpio:
		raise ValueError("El catálogo y el código son obligatorios para construir el nombre.")
	if catalogo_limpio in _CATALOGOS_POR_DEPARTAMENTO and departamento_limpio:
		return f"{catalogo_limpio}-{departamento_limpio}-{codigo_limpio}"
	return f"{catalogo_limpio}-{codigo_limpio}"
