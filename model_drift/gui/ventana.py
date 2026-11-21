"""La ventana: composición de las pestañas y reparto de mensajes.

Aquí solo queda lo que es de la ventana entera y de nadie más: montar el
`Notebook`, la barra de estado, el bombeo de la cola y el cierre limpio. El
comportamiento de cada zona vive en su módulo (`catalogo`, `ejecucion`,
`tiradas`, `comparacion`) y la maquetación en `pestanas`.

Dos reglas de construcción que valen para cualquier interfaz sobre este motor:

1. **El trabajo pesado nunca ocurre en el hilo de Tk.** Una tirada dura horas.
   Va en un hilo aparte y se comunica por cola; los widgets solo se tocan desde
   `_bombear_cola`. Sin eso la ventana se congela y Windows la marca como «no
   responde», que es lo que hace pensar que la aplicación ha muerto.
2. **Lo que el motor no puede garantizar, la interfaz lo enseña.** Las
   garantías ausentes y la potencia declarada tienen su sitio en pantalla, no
   escondidas en un JSON. Una interfaz que las oculte convierte una medición
   honesta en un número bonito.
"""
from __future__ import annotations

import queue
import tkinter as tk
from pathlib import Path
from tkinter import StringVar, messagebox, ttk

from model_drift.config import AppConfig
from model_drift.gui import pestanas
from model_drift.gui.calibration import CalibrationMixin
from model_drift.gui.comparacion import ComparacionMixin
from model_drift.gui.comunes import Mensaje
from model_drift.gui.ejecucion import EjecucionMixin
from model_drift.runner import RunProgress


class ModelDriftGUI(EjecucionMixin, ComparacionMixin, CalibrationMixin):
    """Ventana principal de Model_Drift."""

    def __init__(self, config: AppConfig | None = None, master: tk.Misc | None = None) -> None:
        super().__init__(config, master)
        self._construir()
        # El identificador se guarda para poder cancelarlo al cerrar: un `after`
        # que se reprograma solo y sobrevive al `destroy` acaba disparándose
        # contra un intérprete Tcl ya muerto.
        self._id_bombeo: str | None = self.after(120, self._bombear_cola)
        self._cerrando = False
        self.protocol("WM_DELETE_WINDOW", self._al_cerrar)
        self._atajos()
        self._aplicar_filtros()  # pinta el aviso de «sin catálogo» dentro de la tabla
        self.refrescar_tiradas()

    # ------------------------------------------------------------- construcción

    def _construir(self) -> None:
        self._estilos()

        # La barra se empaqueta ANTES que el Notebook: Tk recorta lo último que se
        # empaqueta, y a tamaño mínimo desaparecían el estado y el progreso (H-25).
        barra = ttk.Frame(self)
        barra.pack(fill="x", side="bottom")
        self.estado = StringVar(value=self._estado_inicial())
        ttk.Label(barra, textvariable=self.estado, anchor="w").pack(side="left", padx=8, pady=4)
        self.progreso = ttk.Progressbar(barra, mode="determinate", length=220)
        self.progreso.pack(side="right", padx=8, pady=4)

        self.pestanas = ttk.Notebook(self)
        self.pestanas.pack(fill="both", expand=True, padx=6, pady=6)
        self.pestanas.add(pestanas.construir_modelos(self), text="  Modelos  ")
        self.pestanas.add(pestanas.construir_ejecutar(self), text="  Ejecutar tirada  ")
        self.pestanas.add(pestanas.construir_tiradas(self), text="  Tiradas  ")
        self.pestanas.add(pestanas.construir_comparar(self), text="  Comparar  ")
        self.pestanas.add(pestanas.construir_calibration(self), text="  Probar System 1  ")

    def _estado_inicial(self) -> str:
        core = self.config_app.core_settings()
        director = f"AI OS Core activo ({core[0]})" if core else "sin AI OS Core"
        return f"Base de datos: {Path(self.config_app.database).resolve()} · {director}"

    def _atajos(self) -> None:
        """Teclado: Ctrl+Intro lanza o compara según la pestaña, Esc cancela, F5 refresca."""
        def segun_pestana(_: object) -> None:
            indice = self.pestanas.index(self.pestanas.select())
            if indice == 1:
                self.lanzar_tirada()
            elif indice == 3:
                self.comparar()

        def refrescar(_: object) -> None:
            indice = self.pestanas.index(self.pestanas.select())
            if indice == 0:
                self.refrescar_catalogo()
            else:
                self.refrescar_tiradas()

        self.bind("<Control-Return>", segun_pestana)
        self.bind("<Escape>", lambda _: self.cancelar_tirada() if self._trabajando() else None)
        self.bind("<F5>", refrescar)

    def _trabajando(self) -> bool:
        return self.hilo is not None and self.hilo.is_alive()

    def _actualizar_botones(self) -> None:
        """Lanzar y Cancelar siguen al trabajo en curso, en todas las pestañas a la vez."""
        ocupado = self._trabajando()
        self.boton_lanzar.configure(state="disabled" if ocupado else "normal")
        for boton in (self.boton_cancelar, self.cal_boton_cancelar):
            boton.configure(state="normal" if ocupado else "disabled")

    def _estilos(self) -> None:
        estilo = ttk.Style(self)
        if "vista" in estilo.theme_names():
            estilo.theme_use("vista")
        estilo.configure("Aviso.TLabel", foreground="#8a5300")
        estilo.configure("Grave.TLabel", foreground="#b91c1c")
        estilo.configure("Bien.TLabel", foreground="#15803d")
        estilo.configure("Titulo.TLabel", font=("Segoe UI", 11, "bold"))

    # ---------------------------------------------------------------- mensajes

    def _bombear_cola(self) -> None:
        """Único punto donde se tocan los widgets con datos de otro hilo."""
        try:
            while True:
                mensaje = self.cola.get_nowait()
                self._atender(mensaje)
        except queue.Empty:
            pass
        self._actualizar_botones()
        self._id_bombeo = self.after(120, self._bombear_cola)

    def _atender(self, mensaje: Mensaje) -> None:
        if mensaje.tipo == "catalogo":
            self._pintar_catalogo(mensaje.dato)
        elif mensaje.tipo == "progreso":
            progreso: RunProgress = mensaje.dato
            self.progreso["value"] = progreso.fraction * 100
            self.var_progreso.set(f"{progreso.describe()} · {progreso.cost_usd:.4f} USD")
        elif mensaje.tipo == "log":
            self.log(str(mensaje.dato))
        elif mensaje.tipo == "log_cal":
            self._avance_calibracion(str(mensaje.dato))
        elif mensaje.tipo == "sondeo":
            self._continuar_lanzamiento(mensaje.dato)
        elif mensaje.tipo == "tirada_terminada":
            self._tirada_terminada(mensaje.dato)
        elif mensaje.tipo == "comparacion":
            self._pintar_comparacion(mensaje.dato)
        elif mensaje.tipo == "calibration":
            self._pintar_calibracion(mensaje.dato)
        elif mensaje.tipo == "error":
            self._atender_error(mensaje.dato)

    def _atender_error(self, dato: tuple[str, str]) -> None:
        texto, traza = dato
        self.progreso["value"] = 0
        self.var_progreso.set("Sin tirada en curso.")
        # Si era una tirada, lo medido hasta el error ya está guardado como «interrumpida».
        self.refrescar_tiradas()
        self.log(f"ERROR: {texto}")
        self.log(traza.strip().splitlines()[-1] if traza else "")
        # Sin esto la barra se quedaba en «Comparando…» para siempre.
        self.estado.set(f"La última operación falló: {texto.splitlines()[0] if texto else '?'}")
        messagebox.showerror("Model_Drift", texto, parent=self)

    # ------------------------------------------------------------------ cierre

    def _al_cerrar(self) -> None:
        if self._trabajando():
            if self._cerrando:
                return
            if not messagebox.askyesno(
                "Hay trabajo en curso",
                "Hay una operación ejecutándose. Lo medido hasta ahora ya está guardado.\n\n"
                "Si cierras, se cancela y la ventana se cierra en cuanto el Broker suelte la "
                "invocación en curso (como mucho, unos segundos).\n\n¿Cancelar y cerrar?",
                parent=self,
            ):
                return
            self._cerrando = True
            self.cancelar.set()
            self.estado.set("Cerrando: guardando la tirada cancelada…")
            self._esperar_y_cerrar(limite=60)
            return
        self.cerrar()

    def _esperar_y_cerrar(self, limite: int) -> None:
        """Cierra cuando el hilo termina (o tras `limite` medios segundos: lo medido ya está en disco)."""
        if not self._trabajando() or limite <= 0:
            self.cerrar()
            return
        self.after(500, lambda: self._esperar_y_cerrar(limite - 1))

    def cerrar(self) -> None:
        """Cierra la ventana sin dejar temporizadores colgando."""
        if self._id_bombeo is not None:
            try:
                self.after_cancel(self._id_bombeo)
            except Exception:  # noqa: BLE001 - si el intérprete ya no está, no hay nada que cancelar
                pass
            self._id_bombeo = None
        self.destroy()
