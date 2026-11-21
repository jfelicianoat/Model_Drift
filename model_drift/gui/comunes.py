"""Piezas compartidas por toda la interfaz: mensajes entre hilos y formato.

Están aquí y no en la ventana porque las usan tanto la construcción de las
pestañas como los hilos de trabajo, y un módulo sin dependencias de widgets se
puede importar desde cualquiera de los dos lados sin ciclos.
"""
from __future__ import annotations

import tkinter as tk
from dataclasses import dataclass
from typing import Any

#: Agrupa `cloud` y `api`: los dos salen de la máquina, y para la frontera
#: de datos son lo mismo. El Broker distingue tres despliegues, no dos.
REMOTOS = "remotos (cloud + api)"


@dataclass
class Mensaje:
    """Lo que un hilo de trabajo devuelve a la interfaz."""

    tipo: str
    dato: Any = None


def _tri(valor: bool | None) -> str:
    return "sí" if valor is True else "no" if valor is False else "?"


def _num(valor: float | None) -> str:
    return "—" if valor is None else f"{valor:.4g}"


def escribir_texto(widget: tk.Text, texto: str, *, anexar: bool = False) -> None:
    """Escribe en un `Text` de solo lectura sin dejarlo editable después."""
    widget.configure(state="normal")
    if not anexar:
        widget.delete("1.0", "end")
    widget.insert("end", texto)
    # Un registro se lee por el final; un detalle o un resumen, por la cabecera.
    widget.see("end" if anexar else "1.0")
    widget.configure(state="disabled")


def tabla_con_barras(padre: tk.Misc, columnas: tuple[tuple[str, str, int], ...], **opciones: Any) -> Any:
    """Treeview con barras vertical y horizontal dentro de su propio marco.

    Sin barra horizontal, al estrechar la ventana se perdían columnas clave (Estado,
    Cand.) sin forma de verlas (auditoría 18-nov, H-25). Devuelve `(marco, tabla)`.
    """
    from tkinter import ttk

    marco = ttk.Frame(padre)
    tabla = ttk.Treeview(marco, columns=[columna for columna, _, _ in columnas], show="headings", **opciones)
    for columna, titulo, ancho in columnas:
        tabla.heading(columna, text=titulo)
        tabla.column(columna, width=ancho, minwidth=50, anchor="w", stretch=False)
    vertical = ttk.Scrollbar(marco, orient="vertical", command=tabla.yview)
    horizontal = ttk.Scrollbar(marco, orient="horizontal", command=tabla.xview)
    tabla.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    tabla.grid(row=0, column=0, sticky="nsew")
    vertical.grid(row=0, column=1, sticky="ns")
    horizontal.grid(row=1, column=0, sticky="ew")
    marco.rowconfigure(0, weight=1)
    marco.columnconfigure(0, weight=1)
    return marco, tabla


def etiqueta_ajustable(padre: tk.Misc, **opciones: Any) -> Any:
    """Etiqueta cuyo texto se reparte en líneas según el ancho real, no uno fijo."""
    from tkinter import ttk

    etiqueta = ttk.Label(padre, **opciones)
    etiqueta.bind("<Configure>", lambda evento: etiqueta.configure(wraplength=max(200, evento.width - 8)))
    return etiqueta
