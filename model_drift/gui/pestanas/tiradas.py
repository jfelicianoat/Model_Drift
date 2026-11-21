"""Pestaña «Tiradas»: listado de lo guardado y detalle del manifiesto."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING

from model_drift.gui.comunes import tabla_con_barras

if TYPE_CHECKING:  # pragma: no cover - solo para el comprobador de tipos
    from model_drift.gui.ventana import ModelDriftGUI

COLUMNAS = (
    # El estado va pronto: es lo que dice si la tirada sirve (failed, interrupted…).
    ("run", "Tirada", 230),
    ("estado", "Estado", 90),
    ("fecha", "Fecha", 140),
    ("modelos", "Modelos", 230),
    ("etiqueta", "Etiqueta", 150),
    ("suite", "Suite", 150),
    ("faltan", "Garantías ausentes", 130),
)


def construir(app: ModelDriftGUI) -> ttk.Frame:
    marco = ttk.Frame(app)

    arriba = ttk.Frame(marco)
    arriba.pack(fill="x", padx=8, pady=4)
    ttk.Button(arriba, text="Refrescar", command=app.refrescar_tiradas).pack(side="left")
    ttk.Button(arriba, text="Reanudar la seleccionada", command=app.reanudar_tirada).pack(side="left", padx=6)
    ttk.Label(arriba, text="Solo tiradas interrumpidas o canceladas: se mide lo que faltaba.",
              foreground="#4b5563").pack(side="left", padx=6)

    caja, app.tabla_tiradas = tabla_con_barras(marco, COLUMNAS, height=12)
    caja.pack(fill="both", expand=True, padx=8, pady=4)
    app.tabla_tiradas.bind("<<TreeviewSelect>>", lambda _: app._mostrar_detalle_tirada())

    ttk.Label(marco, text="Detalle de la tirada seleccionada", style="Titulo.TLabel").pack(
        anchor="w", padx=8, pady=4
    )
    app.detalle_tirada = tk.Text(marco, height=12, wrap="word", state="disabled")
    app.detalle_tirada.pack(fill="both", expand=True, padx=8, pady=4)
    return marco
