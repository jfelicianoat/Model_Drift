"""Lanzamiento, cancelación y cierre de una tirada.

Todo lo que se lee del formulario se fotografía en el hilo principal antes de
arrancar el hilo de trabajo: a partir de ahí, el hilo no vuelve a mirar ningún
widget. Leer un `StringVar` desde otro hilo cuelga la aplicación.

El lanzamiento va en dos fases (auditoría 18-nov, H-12): primero se pregunta al
Broker qué admite EN SEGUNDO PLANO —antes se hacía en el hilo de Tk y, con el Broker
inalcanzable, la ventana se congelaba ~21 s— y, con la respuesta, el hilo principal
pide las confirmaciones que hagan falta y arranca la tirada.
"""
from __future__ import annotations

from dataclasses import dataclass
from tkinter import messagebox
from typing import Any

from model_drift.broker_contracts import ModelReference
from model_drift.cases import Suite, load_suite
from model_drift.cli import avisos_de_suite, relaciones_para_reanudar
from model_drift.db import Database
from model_drift.embeddings import BrokerEmbedder
from model_drift.gui.catalogo import CatalogoMixin
from model_drift.gui.comunes import Mensaje
from model_drift.gui.tiradas import TiradasMixin
from model_drift.manifest import RunManifest
from model_drift.metamorphic import MetamorphicRelation, load_relations
from model_drift.runner import RunConfig, Runner


@dataclass
class _Lanzamiento:
    """La fotografía del formulario, que viaja entre las dos fases."""

    suite: Suite
    relaciones: dict[str, MetamorphicRelation]
    modelos: list[ModelReference]
    repeticiones: int
    presupuesto: float | None
    etiqueta: str
    base_url: str
    token: str


def invocaciones_previstas(suite: Suite, relaciones: dict[str, MetamorphicRelation], repeticiones: int,
                           modelos: int) -> int:
    """Cota superior de llamadas al Broker: casos × repeticiones × (1 + variantes metamórficas)."""
    total = 0
    for case in suite.cases:
        variantes = sum(
            relaciones[r].transformation.variants for r in case.metamorphic_relations if r in relaciones
        )
        total += repeticiones * (1 + variantes)
    return total * modelos


class EjecucionMixin(CatalogoMixin, TiradasMixin):
    """Ciclo de vida de una tirada disparada desde la ventana."""

    def _leer_parametros(self) -> tuple[int, float | None] | None:
        """Repeticiones y presupuesto validados aquí, con mensajes que digan qué corregir."""
        texto = self.var_repeticiones.get().strip()
        try:
            repeticiones = int(texto)
        except ValueError:
            repeticiones = 0
        if repeticiones < 1:
            messagebox.showerror(
                "Model_Drift",
                f"Las repeticiones por caso deben ser un número entero de 1 en adelante (has puesto «{texto}»). "
                "Para poder concluir algo hacen falta al menos 5.",
                parent=self,
            )
            return None
        texto = self.var_presupuesto.get().strip().replace(",", ".")
        if not texto:
            return repeticiones, None
        try:
            presupuesto = float(texto)
        except ValueError:
            presupuesto = -1.0
        if presupuesto < 0:
            messagebox.showerror(
                "Model_Drift",
                f"El presupuesto debe ser una cantidad en USD igual o mayor que 0, p. ej. 0.50 "
                f"(has puesto «{self.var_presupuesto.get().strip()}»). Déjalo vacío para no poner tope.",
                parent=self,
            )
            return None
        return repeticiones, presupuesto

    def lanzar_tirada(self) -> None:
        if self._ocupado():
            return
        try:
            modelos = self._modelos_elegidos()
        except ValueError as error:
            # Antes era una excepción muda en el callback: el botón «no hacía nada».
            messagebox.showerror("Model_Drift", f"No se puede usar el modelo elegido:\n\n{error}", parent=self)
            return
        if not modelos:
            messagebox.showwarning(
                "Model_Drift",
                "Elige al menos un modelo. Si la lista está vacía, consulta primero el catálogo "
                "en la pestaña «Modelos».",
                parent=self,
            )
            return
        parametros = self._leer_parametros()
        if parametros is None:
            return
        repeticiones, presupuesto = parametros
        try:
            suite = load_suite(self.var_suite.get())
            ruta_relaciones = self.var_relaciones.get().strip()
            relaciones = load_relations(ruta_relaciones) if ruta_relaciones else {}
        except Exception as error:  # noqa: BLE001 - errores de entrada del usuario
            messagebox.showerror("Model_Drift", f"No se puede preparar la tirada:\n\n{error}", parent=self)
            return

        if repeticiones < 5 and not messagebox.askyesno(
            "Pocas repeticiones",
            f"Con {repeticiones} repeticiones el contraste exacto no puede alcanzar significación:\n\n"
            "todos los casos saldrán como «indeterminado», por mucho que el modelo cambie.\n\n"
            "¿Lanzar de todas formas?",
            parent=self,
        ):
            return

        base_url, token = self._credenciales()
        lanzamiento = _Lanzamiento(suite, relaciones, modelos, repeticiones, presupuesto,
                                   self.var_etiqueta.get(), base_url, token)
        self.estado.set("Consultando qué admite el Broker…")
        self.var_progreso.set("Consultando el Broker…")

        def sondeo() -> Mensaje:
            with self._cliente(base_url, token) as cliente:
                contrato = cliente.probe_contract()
                return Mensaje("sondeo", (lanzamiento, contrato, cliente.capabilities_read))

        self._en_hilo(sondeo)

    def _continuar_lanzamiento(self, dato: tuple[_Lanzamiento, dict[str, bool], bool]) -> None:
        """Segunda fase, en el hilo principal: confirmaciones y arranque."""
        lanzamiento, contrato, leido = dato
        if self.hilo is not None:
            self.hilo.join(timeout=2)
        self.var_progreso.set("Sin tirada en curso.")
        if not leido and not messagebox.askyesno(
            "El Broker no contesta",
            f"No se pudo leer qué admite el Broker en {lanzamiento.base_url or self.config_app.broker_url}.\n\n"
            "Si está apagado o fuera de la red, cada invocación esperará su plazo y la tirada acabará "
            "sin medir nada.\n\n¿Lanzar igualmente?",
            parent=self,
        ):
            self.estado.set("Tirada no lanzada: el Broker no contestó.")
            return
        avisar = not contrato["learning_exclusion"] and not self.config_app.accept_learning_contamination
        if avisar and not messagebox.askyesno(
            "Esta tirada altera el Broker",
            "El Broker todavía no admite marcar tráfico como excluido del aprendizaje.\n\n"
            "Las invocaciones de esta tirada entrarán en las estadísticas de su router "
            "adaptativo: las que fallen bajarán el score de fiabilidad de los modelos "
            "medidos y pueden acercarlos a la cuarentena.\n\n"
            "¿Lanzar de todas formas?",
            parent=self,
        ):
            return

        suite = lanzamiento.suite
        previstas = invocaciones_previstas(suite, lanzamiento.relaciones, lanzamiento.repeticiones,
                                           len(lanzamiento.modelos))
        self.cancelar.clear()
        self.progreso["value"] = 0
        self.log(f"Tirada sobre {suite.id} v{suite.version} ({suite.short_hash()}) con {len(suite.cases)} casos.")
        self.log(f"Modelos: {', '.join(modelo.key for modelo in lanzamiento.modelos)}")
        self.log(f"Hasta {previstas} invocaciones al Broker (casos × repeticiones × (1 + variantes metamórficas)).")
        embedding_model = self.config_app.embedding_model
        for aviso in avisos_de_suite(suite, embedding_model):
            self.log(f"AVISO: {aviso}")

        def trabajo() -> Mensaje:
            with self._cliente(lanzamiento.base_url, lanzamiento.token) as cliente, \
                    Database(self.config_app.database) as db:
                embedder = (
                    BrokerEmbedder(cliente, self.config_app.model_reference(embedding_model))
                    if embedding_model else None
                )
                runner = Runner(
                    cliente,
                    suite,
                    db=db,
                    config=RunConfig(
                        repetitions=lanzamiento.repeticiones,
                        temperature=self.config_app.temperature,
                        seed=self.config_app.seed,
                        budget_usd=lanzamiento.presupuesto,
                        label=lanzamiento.etiqueta,
                        allow_code_execution=self.config_app.allow_code_execution,
                        timeout_seconds=self.config_app.timeout_seconds,
                        accept_learning_contamination=self.config_app.accept_learning_contamination,
                    ),
                    relations=lanzamiento.relaciones,
                    embedder=embedder,
                    core=self.config_app.core_client(),
                )
                salida = runner.run(
                    lanzamiento.modelos,
                    on_progress=lambda progreso: self.cola.put(Mensaje("progreso", progreso)),
                    should_cancel=self.cancelar.is_set,
                )
            return Mensaje("tirada_terminada", salida)

        self._en_hilo(trabajo)

    def reanudar_tirada(self) -> None:
        """Continúa la tirada seleccionada en «Tiradas» si quedó interrumpida o cancelada (mejora E-1)."""
        if self._ocupado():
            return
        seleccion = self.tabla_tiradas.selection()
        if not seleccion:
            messagebox.showinfo("Model_Drift", "Selecciona en la tabla la tirada que quieres reanudar.", parent=self)
            return
        run_id = seleccion[0]
        with Database(self.config_app.database) as db:
            fila = db.query_one("SELECT status, manifest_json FROM run WHERE run_id = ?", (run_id,))
        if fila is None or fila["status"] not in {"interrupted", "aborted"}:
            messagebox.showinfo(
                "Model_Drift", "Solo se pueden reanudar tiradas interrumpidas o canceladas.", parent=self)
            return
        manifiesto = RunManifest.model_validate_json(fila["manifest_json"])
        try:
            suite = load_suite(manifiesto.suite_path or "")
            relaciones = relaciones_para_reanudar(manifiesto, self.var_relaciones.get().strip())
            texto = self.var_presupuesto.get().strip().replace(",", ".")
            presupuesto = float(texto) if texto else manifiesto.budget_usd
            modelos = [self.config_app.model_reference(modelo.key) for modelo in manifiesto.models]
        except Exception as error:  # noqa: BLE001 - entrada del usuario
            messagebox.showerror("Model_Drift", f"No se puede reanudar:\n\n{error}", parent=self)
            return
        if not messagebox.askyesno(
            "Reanudar tirada",
            f"Se medirán los casos que faltan de {run_id} con los mismos modelos, repeticiones y parámetros.\n\n"
            + (f"Tope de coste: {presupuesto} USD (cámbialo en «Presupuesto» de «Ejecutar tirada»).\n\n"
               if presupuesto is not None else "")
            + "¿Continuar?",
            parent=self,
        ):
            return
        base_url, token = self._credenciales()
        params = manifiesto.requested_params
        self.cancelar.clear()
        self.pestanas.select(1)
        self.log(f"Reanudando {run_id}…")

        def trabajo() -> Mensaje:
            with self._cliente(base_url, token) as cliente, Database(self.config_app.database) as db:
                embedding_model = self.config_app.embedding_model
                runner = Runner(
                    cliente, suite, db=db, relations=relaciones,
                    embedder=(BrokerEmbedder(cliente, self.config_app.model_reference(embedding_model))
                              if embedding_model else None),
                    config=RunConfig(
                        repetitions=manifiesto.repetitions, temperature=params.get("temperature"),
                        top_p=params.get("top_p"), seed=params.get("seed"),
                        max_output_tokens=params.get("max_output_tokens"), budget_usd=presupuesto,
                        allow_code_execution=self.config_app.allow_code_execution,
                        timeout_seconds=self.config_app.timeout_seconds,
                        accept_learning_contamination=self.config_app.accept_learning_contamination,
                    ),
                    core=self.config_app.core_client(),
                )
                salida = runner.run(
                    modelos, resume_run_id=run_id,
                    on_progress=lambda progreso: self.cola.put(Mensaje("progreso", progreso)),
                    should_cancel=self.cancelar.is_set,
                )
            return Mensaje("tirada_terminada", salida)

        self._en_hilo(trabajo)

    def cancelar_tirada(self) -> None:
        self.cancelar.set()
        self.var_progreso.set("Cancelando: se espera a que el Broker suelte la invocación en curso…")
        self.log("Cancelación pedida. Lo medido ya está guardado; la invocación en curso se cancela en el Broker.")

    def _tirada_terminada(self, salida: Any) -> None:
        fallida = salida.status == "failed"
        # La barra llena solo si de verdad se midió algo hasta el final.
        if salida.invocations == 0 or fallida:
            self.progreso["value"] = 0
        elif not salida.aborted_reason:
            self.progreso["value"] = 100
        self.var_progreso.set("Sin tirada en curso.")
        titulo = {"failed": "FALLIDA", "completed": "Terminada", "interrupted": "INTERRUMPIDA"}.get(
            salida.status, "Cancelada")
        self.log(f"{titulo}: {salida.run_id} · {salida.invocations} invocaciones · {salida.cost_usd:.4f} USD")
        resumen_fallos = salida.failure_summary()
        if resumen_fallos:
            self.log(f"  FALLOS: {resumen_fallos}")
        for aviso in salida.core_notices:
            self.log(f"  AVISO: {aviso}")
        if not fallida:
            for linea in salida.manifest.reproducibility.declare():
                self.log(f"  {linea}")
        if salida.manifest.missing_guarantees:
            self.log("  Garantías NO disponibles en esta tirada:")
            for garantia in salida.manifest.missing_guarantees:
                self.log(f"   - {garantia}")
        if salida.aborted_reason:
            self.log(f"  INTERRUMPIDA: {salida.aborted_reason}")
        self.refrescar_tiradas()
        if fallida:
            self.estado.set(f"La tirada {salida.run_id} no midió el modelo")
            messagebox.showwarning(
                "La tirada no midió nada",
                f"{salida.run_id}: {resumen_fallos or 'no se hizo ninguna invocación'}."
                + (f"\n\n{salida.aborted_reason}" if salida.aborted_reason else "")
                + "\n\nNo sirve para comparar. Si el motivo es AUTH, copia el token vigente de la "
                "ventana del Broker en la pestaña «Modelos» y relanza.",
                parent=self,
            )
