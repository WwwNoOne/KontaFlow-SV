"""Evalúa únicamente las fórmulas que usa la plantilla de LibroCompras."""

import re
from decimal import ROUND_HALF_UP, Decimal

from openpyxl.utils.cell import range_boundaries

_NUMERACION = re.compile(r'IF\((C\d+)="","",COUNTA\((\$C\$8:C\d+)\)\)')
_TOTAL_FILA = re.compile(r'IF\(OR\((C\d+)="",COUNT\((G\d+:N\d+)\)=0\),"",ROUND\(SUM\(\2\),2\)\)')
_TOTAL = re.compile(r"ROUND\(SUM\(([A-Z]+\d+:[A-Z]+\d+)\),2\)")
_ESTADO = re.compile(r'IF\(AND\((.+)\),"([^"]+)","([^"]+)"\)')
_DIFERENCIA = re.compile(r"ABS\(([A-Z]+\d+)-([A-Z]+\d+)\)(<|>=)(\d+\.\d+)")


def _numerico(valor):
	return type(valor) in (int, float, Decimal)


def _valores(hoja, rango):
	min_col, min_row, max_col, max_row = range_boundaries(rango)
	return [
		evaluar(hoja, celda.coordinate)
		for fila in hoja.iter_rows(min_row, max_row, min_col, max_col)
		for celda in fila
	]


def _suma(valores):
	return sum((Decimal(str(valor)) for valor in valores if _numerico(valor)), Decimal(0)).quantize(
		Decimal("0.01"), rounding=ROUND_HALF_UP
	)


def diferencia(hoja, expresion):
	patron = _DIFERENCIA.fullmatch(expresion)
	if not patron:
		raise ValueError(f"Comparación fuera de la plantilla: {expresion}")
	total, control, operador, limite = patron.groups()
	delta = abs(Decimal(str(evaluar(hoja, total))) - Decimal(str(evaluar(hoja, control))))
	return delta < Decimal(limite) if operador == "<" else delta >= Decimal(limite)


def evaluar(hoja, coordenada):
	celda = hoja[coordenada]
	if celda.data_type != "f":
		return celda.value

	expresion = celda.value.removeprefix("=")
	if patron := _NUMERACION.fullmatch(expresion):
		documento, rango = patron.groups()
		if evaluar(hoja, documento) in (None, ""):
			return ""
		return sum(valor is not None for valor in _valores(hoja, rango))
	if patron := _TOTAL_FILA.fullmatch(expresion):
		documento, rango = patron.groups()
		valores = _valores(hoja, rango)
		if evaluar(hoja, documento) in (None, "") or not any(map(_numerico, valores)):
			return ""
		return _suma(valores)
	if patron := _TOTAL.fullmatch(expresion):
		return _suma(_valores(hoja, patron[1]))
	if patron := _ESTADO.fullmatch(expresion):
		comparaciones, cuadra, editado = patron.groups()
		return cuadra if all(diferencia(hoja, expr) for expr in comparaciones.split(",")) else editado
	raise ValueError(f"Fórmula fuera de la plantilla: {celda.value}")
