"""Comparación de dos tiradas y generación del informe HTML.

El informe sigue siendo un fichero: Tkinter no pinta HTML y fingirlo con
etiquetas sería peor. La ventana lo genera y lo abre en el navegador, que para
*leer* un documento funciona perfectamente.
"""
from __future__ import annotations

import re
import webbrowser
from pathlib import Path
from tkinter import messagebox

from model_drift.cli import _elegir_modelo, _load_run, suite_de_la_tirada
from model_drift.comparison import ComparisonReport
from model_drift.comparison.service import compare_configured
from model_drift.db import Database
from model_drift.domain import ChangeDirection, ChangeStatus
from model_drift.gui.base import VentanaBase
from model_drift.gui.comunes import Mensaje, _num
from model_drift.policy import RegressionPolicy
from model_drift.report import (
    VERDICT_LABELS,
    direction_label,
    orden_de_gravedad,
    render_text_summary,
    status_label,
    write_comparison,
)


class ComparacionMixin(VentanaBase):
    """Elección de las dos tiradas, contraste y volcado del resultado."""

    def comparar(self) -> None:
        if self._ocupado():
            return
        if not self.var_base.get() or not self.var_candidata.get():
            messagebox.showwarning("Model_Drift", "Elige las dos tiradas que quieres comparar.", parent=self)
            return
        elegida_base = self._opciones_comparar.get(self.var_base.get())
        elegida_cand = self._opciones_comparar.get(self.var_candidata.get())
        if elegida_base is None or elegida_cand is None:
            messagebox.showwarning(
                "Model_Drift", "La tirada elegida ya no está en la lista. Pulsa «Refrescar» en «Tiradas».", parent=self
            )
            return
        (base, modelo_base), (candidata, modelo_cand) = elegida_base, elegida_cand
        if elegida_base == elegida_cand:
            messagebox.showwarning(
                "Model_Drift",
                "Has elegido la misma tirada dos veces. Comparar una tirada consigo misma no mide nada.",
                parent=self,
            )
            return

        ruta_politica = self.var_politica_cmp.get().strip()
        broker_url, broker_token = self._credenciales()

        def trabajo() -> Mensaje:
            politica = RegressionPolicy.from_file(ruta_politica) if ruta_politica else RegressionPolicy()
            with Database(self.config_app.database) as db:
                _, resultados_base = _load_run(db, base)
                manifiesto_cand, resultados_cand = _load_run(db, candidata)
            # Misma regla que la CLI: la suite del manifiesto y solo si no ha cambiado.
            suite, aviso_suite = suite_de_la_tirada(manifiesto_cand)
            informe = compare_configured(
                _elegir_modelo(base, resultados_base, modelo_base),
                _elegir_modelo(candidata, resultados_cand, modelo_cand),
                suite=suite,
                policy=politica,
                config=self.config_app,
                client_factory=lambda: self._cliente(broker_url, broker_token),
            )
            return Mensaje(
                "comparacion",
                (informe, (base, modelo_base), (candidata, modelo_cand), aviso_suite),
            )

        # Lo de la comparación anterior se borra ya: si esta falla, no puede
        # quedarse en pantalla como si fuera su resultado.
        self.ultimo_informe = None
        self.ruta_informe = None
        self.boton_informe.configure(state="disabled")
        self.var_veredicto.set("")
        self._escribir(self.resumen, "")
        self.tabla_casos.delete(*self.tabla_casos.get_children())
        self.estado.set("Comparando…")
        self._en_hilo(trabajo)

    def _pintar_comparacion(
        self, dato: tuple[ComparisonReport, tuple[str, str], tuple[str, str], str | None]
    ) -> None:
        informe, base, candidata, aviso_suite = dato
        rotulo_base, rotulo_cand = " · ".join(base), " · ".join(candidata)
        self.ultimo_informe = informe

        veredicto = VERDICT_LABELS.get(informe.verdict.verdict, "—") if informe.verdict else "—"
        self.var_veredicto.set(veredicto)

        texto = f"Base: {rotulo_base}\nCandidata: {rotulo_cand}\n\n" + render_text_summary(informe)
        if aviso_suite:
            texto += (
                f"\n\nAVISO: {aviso_suite}. Sin la suite de la tirada ningún caso tiene evidencia y todo "
                "queda sin dirección. Es falta de información, no ausencia de cambio."
            )
        self._escribir(self.resumen, texto)

        self._pintar_casos(informe)
        self._generar_informe(informe, base, candidata)

    @staticmethod
    def _semantic_priority(informe: ComparisonReport, case_id: str) -> int:
        review = informe.semantic_review
        if review is None or review.config.shadow_mode:
            return 2
        assessment = next((item for item in review.assessments if item.case_id == case_id), None)
        return {"high": 0, "review": 1, "normal": 2}[assessment.priority] if assessment else 2

    def _repintar_casos(self) -> None:
        if self.ultimo_informe is not None:
            self._pintar_casos(self.ultimo_informe)

    def _pintar_casos(self, informe: ComparisonReport) -> None:
        """Vuelca la tabla de casos, lo grave primero (fallos nuevos, regresiones…)."""
        self.tabla_casos.delete(*self.tabla_casos.get_children())
        ordenados = sorted(
            informe.outcomes,
            key=lambda item: (*orden_de_gravedad(item)[:1], self._semantic_priority(informe, item.case_id),
                              *orden_de_gravedad(item)[1:]),
        )
        solo_cambios = self.solo_cambios.get()
        for outcome in ordenados:
            if solo_cambios and outcome.change_status is ChangeStatus.sin_cambio_observable:
                continue
            etiqueta = ""
            if outcome.change_status is ChangeStatus.fallo_nuevo:
                etiqueta = "fallo"
            elif outcome.change_direction is ChangeDirection.regresion:
                etiqueta = "regresion"
            elif outcome.change_direction is ChangeDirection.mejora:
                etiqueta = "mejora"
            elif outcome.change_status is ChangeStatus.indeterminado:
                etiqueta = "indeterminado"
            self.tabla_casos.insert(
                "",
                "end",
                tags=(etiqueta,) if etiqueta else (),
                values=(
                    outcome.case_id,
                    outcome.metric,
                    status_label(outcome),
                    _num(outcome.baseline_score),
                    _num(outcome.candidate_score),
                    direction_label(outcome),
                    outcome.evidence_kind.value if outcome.evidence_kind else "—",
                    f"{outcome.p_value_corrected:.4f}" if outcome.p_value_corrected is not None else "—",
                    ", ".join(outcome.change_taxonomy),
                ),
            )

    def _generar_informe(self, informe: ComparisonReport, base: tuple[str, str], candidata: tuple[str, str]) -> None:
        """Escribe el HTML en disco y habilita el botón que lo abre."""
        (run_base, modelo_base), (run_cand, modelo_cand) = base, candidata
        rotulo_base, rotulo_cand = " · ".join(base), " · ".join(candidata)
        # El modelo va en el nombre: dos tiradas de varios modelos dan una
        # comparación por modelo, y no deben pisarse el informe.
        modelos = "__".join(re.sub(r"[^A-Za-z0-9._-]+", "_", clave) for clave in (modelo_base, modelo_cand))
        destino = Path(self.config_app.reports_dir) / f"{run_base}__vs__{run_cand}__{modelos}.html"
        manifiesto = None
        with Database(self.config_app.database) as db:
            fila = db.query_one("SELECT manifest_json FROM run WHERE run_id = ?", (run_cand,))
        if fila is not None:
            from model_drift.manifest import RunManifest

            manifiesto = RunManifest.model_validate_json(fila["manifest_json"])
        self.ruta_informe = write_comparison(
            informe,
            destino,
            titulo=f"{rotulo_base} → {rotulo_cand}",
            baseline_label=rotulo_base,
            candidate_label=rotulo_cand,
            manifest=manifiesto,
        )
        self.boton_informe.configure(state="normal")
        self.estado.set(f"Informe generado: {self.ruta_informe}")

    def abrir_informe(self) -> None:
        """Abre el informe HTML en el navegador. Sin servidor: `file://` basta."""
        if self.ruta_informe is None or not self.ruta_informe.is_file():
            messagebox.showwarning("Model_Drift", "Todavía no hay ningún informe generado.", parent=self)
            return
        webbrowser.open(self.ruta_informe.resolve().as_uri())
