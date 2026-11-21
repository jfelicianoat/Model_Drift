"""La tirada: recorrido de modelos y casos, agregación y persistencia.

`run()` se lee de arriba abajo como el enunciado de lo que hace una tirada:
prepara el manifiesto, recorre los modelos, sella lo que ocurrió y guarda. El
detalle de cada nivel —un modelo, un caso, sus repeticiones— está en su propio
método, porque son tres decisiones distintas.

Regla 2 del motor, aplicada aquí: la unidad es el caso. Las N repeticiones se
agregan en este módulo y lo que sale hacia la comparación es **una** observación
por caso, no N.

Persistencia incremental (auditoría 18-nov, H-03): la fila de la tirada se crea al
empezar con estado `running`, cada invocación se guarda en cuanto vuelve y cada
caso en cuanto se agrega. Si la tirada se corta —ventana cerrada, error del Broker,
corte de luz— lo medido sigue en la base y la tirada queda `interrupted`.
"""
from __future__ import annotations

import sqlite3
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from model_drift.broker_client import InvocationOutcome
from model_drift.broker_contracts import ModelReference, SeedStatus
from model_drift.cases import Case
from model_drift.comparison import RunResults
from model_drift.domain import (
    METRIC_COST,
    METRIC_EXECUTION,
    METRIC_LATENCY,
    METRIC_OUTPUT_MATCH,
    METRIC_PASS,
    METRIC_TOKENS,
    CaseOutcome,
)
from model_drift.manifest import BrokerContractFlags, RunManifest
from model_drift.metamorphic import VariantResult, evaluate_relation, generate_variants
from model_drift.oracles import aggregate_pass, evaluate_assertions, normalize_text
from model_drift.runner.filas import _case_row, _invocation_row
from model_drift.runner.manifiesto import ManifiestoMixin
from model_drift.runner.tipos import RunOutput, RunProgress
from model_drift.statistics import aggregate_binary, aggregate_continuous

#: Métricas que solo existen si la repetición produjo salida evaluable.
_METRICAS_DE_SALIDA = (METRIC_LATENCY, METRIC_COST, METRIC_TOKENS)


@dataclass
class _Acumulado:
    """Lo que la tirada va reuniendo mientras recorre modelos y casos."""

    #: Un booleano por caso con más de una repetición: ¿salió siempre lo mismo?
    deterministas: list[bool] = field(default_factory=list)
    #: `seed_status` de las invocaciones que llegaron al modelo y respondieron.
    estados_semilla: list[SeedStatus] = field(default_factory=list)


@dataclass
class _Medicion:
    """Las N repeticiones de un caso contra un modelo, sin agregar todavía."""

    ejecuciones: list[bool] = field(default_factory=list)
    aciertos: list[bool] = field(default_factory=list)
    coincidencias: list[bool] = field(default_factory=list)
    latencias: list[float] = field(default_factory=list)
    costes: list[float] = field(default_factory=list)
    tokens: list[float] = field(default_factory=list)
    textos: list[str] = field(default_factory=list)
    fallos: int = 0
    #: Por qué ninguna aserción fue aplicable (p. ej. falta el modelo de embeddings).
    motivo_sin_aserciones: str = ""
    #: relación -> resultado por repetición evaluable (True/False) y repeticiones sin evaluar.
    relaciones: dict[str, list[bool]] = field(default_factory=dict)
    relaciones_fallidas: dict[str, int] = field(default_factory=dict)
    relaciones_no_aplicables: dict[str, str] = field(default_factory=dict)


class Runner(ManifiestoMixin):
    """Ejecuta una suite contra un conjunto de modelos."""

    # -------------------------------------------------------------------- run

    def run(
        self,
        models: list[ModelReference],
        *,
        on_progress: Callable[[RunProgress], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
        resume_run_id: str | None = None,
    ) -> RunOutput:
        """Ejecuta la tirada completa (o reanuda una interrumpida con `resume_run_id`).

        `should_cancel` se consulta antes de cada invocación y mientras se espera a
        la tarea en el Broker. Al cancelar se conserva todo lo hecho hasta ese punto
        y el manifiesto lo declara. Si salta un error no previsto, lo medido también
        queda guardado y la tirada se marca `interrupted` antes de propagar el error.
        """
        if resume_run_id is not None:
            return self._reanudar(resume_run_id, models, on_progress=on_progress, should_cancel=should_cancel)
        run_id = f"run-{datetime.now(UTC):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"
        self._should_cancel = should_cancel
        self._hechos = set()
        if self.core is not None:
            # Antes de tocar el Broker: sin ALLOW de Core la tirada no existe
            self.client.priority = self.core.authorize_run(run_id, [modelo.key for modelo in models])
        # Antes de nada, qué admite este Broker: así el manifiesto nace diciendo
        # la verdad en vez de corregirse al final con el primer 422.
        self.client.probe_contract()
        self._exclusion_inicial = self.client.config.supports_learning_exclusion
        manifiesto = self._build_manifest(run_id, models)
        self._sellar_contrato_broker(manifiesto)
        salida = RunOutput(run_id=run_id, manifest=manifiesto)
        self._abrir_tirada(salida)
        return self._recorrer(salida, models, on_progress=on_progress)

    def _recorrer(
        self, salida: RunOutput, models: list[ModelReference], *,
        on_progress: Callable[[RunProgress], None] | None,
    ) -> RunOutput:
        run_id = salida.run_id
        if self.core is not None and not self._reanudando:
            self._aviso_core(salida, self.core.record_receipt(run_id, "accepted", {"suite_id": self.suite.id}))
        if self.core is not None:
            # Monitor de Core: una tirada es un salto Model_Drift -> Broker (no uno por caso: serían cientos)
            self.core.hop(run_id, "request", f"tirada de la suite {self.suite.id}", {
                "suite_id": self.suite.id, "models": [modelo.key for modelo in models]})
        self._inicio_tirada = time.monotonic()
        acumulado = _Acumulado()
        group = f"model-drift-{run_id}"

        try:
            for modelo in models:
                salida.results[modelo.key] = self._ejecutar_modelo(
                    modelo,
                    run_id=run_id,
                    salida=salida,
                    acumulado=acumulado,
                    group=group,
                    on_progress=on_progress,
                )
                if salida.aborted_reason:
                    break
        except BaseException as error:
            salida.interrupted = True
            salida.aborted_reason = f"error no previsto: {type(error).__name__}: {error}"
            self._cerrar_tirada(salida, acumulado, models)
            raise
        self._cerrar_tirada(salida, acumulado, models)
        return salida

    def _reanudar(
        self, run_id: str, models: list[ModelReference], *,
        on_progress: Callable[[RunProgress], None] | None, should_cancel: Callable[[], bool] | None,
    ) -> RunOutput:
        """Continúa una tirada `interrupted` o `aborted` con el mismo identificador (mejora E-1).

        Solo se miden los casos que no quedaron completos; las invocaciones sueltas de un caso
        a medias se descartan y el caso se repite entero. Se exige la misma suite y los mismos
        instrumentos: si no, no sería la misma tirada.
        """
        if self.db is None:
            raise ValueError("reanudar exige base de datos")
        fila = self.db.query_one("SELECT * FROM run WHERE run_id = ?", (run_id,))
        if fila is None:
            raise ValueError(f"no existe la tirada {run_id!r}")
        if fila["status"] not in {"interrupted", "aborted"}:
            raise ValueError(f"solo se reanudan tiradas interrumpidas o canceladas ({run_id} está {fila['status']})")
        manifiesto = RunManifest.model_validate_json(fila["manifest_json"])
        if manifiesto.suite_hash != self.suite.hash():
            raise ValueError("la suite ha cambiado desde la tirada: no se puede reanudar como la misma medición")
        actuales = {item.id: item.identity for item in self._instruments()}
        previos = {item.id: item.identity for item in manifiesto.instruments}
        if actuales != previos:
            raise ValueError("los instrumentos (relaciones, embeddings o versión) cambiaron: no se puede reanudar")
        if manifiesto.repetitions != self.config.repetitions or (
            {k: v for k, v in self.config.params().items() if v is not None} != manifiesto.requested_params
        ):
            raise ValueError("repeticiones o parámetros distintos de los de la tirada original")
        self._should_cancel = should_cancel
        if self.core is not None:
            # Reanudar vuelve a llamar al Broker: necesita el mismo permiso que lanzar (R-2).
            self.client.priority = self.core.authorize_run(run_id, [modelo.key for modelo in models])
        self._reanudando = True
        self.client.probe_contract()
        self._exclusion_inicial = self.client.config.supports_learning_exclusion
        # Hecho = todas sus repeticiones medidas, o solo «no aplica» (no se invocó nada).
        # Un caso a medias se repite entero (R-7).
        filas: dict[tuple[str, str], list[sqlite3.Row]] = {}
        for r in self.db.query("SELECT * FROM case_result WHERE run_id = ?", (run_id,)):
            filas.setdefault((r["case_id"], r["model_key"]), []).append(r)
        self._hechos = {
            clave for clave, lista in filas.items()
            if all(r["is_not_applicable"] for r in lista)
            or any(r["metric"] == METRIC_EXECUTION and r["repetitions"] >= manifiesto.repetitions for r in lista)
        }
        pendientes = {
            (r["case_id"], r["model_key"]) for tabla in ("invocation", "case_result")
            for r in self.db.query(f"SELECT DISTINCT case_id, model_key FROM {tabla} WHERE run_id = ?", (run_id,))
        } - self._hechos
        with self.db.connection:  # todo o nada: no dejar un caso a medias borrado a medias
            for case_id, model_key in pendientes:
                for tabla in ("invocation", "case_result"):
                    self.db.connection.execute(
                        f"DELETE FROM {tabla} WHERE run_id = ? AND case_id = ? AND model_key = ?",
                        (run_id, case_id, model_key))
        totales = self.db.query_one(
            "SELECT COUNT(*) AS n, COALESCE(SUM(ok = 0 OR output_text = ''), 0) AS fallos, "
            "COALESCE(SUM(cost_usd), 0) AS coste FROM invocation WHERE run_id = ?", (run_id,))
        assert totales is not None
        # Las notas de cierre se vuelven a escribir al terminar: no se duplican (R-7).
        manifiesto.notes = [
            n for n in manifiesto.notes
            if not n.startswith(("tirada interrumpida", "no se hizo ninguna invocación"))
            and "invocaciones sin salida" not in n
        ]
        manifiesto.notes.append(f"reanudada el {datetime.now(UTC):%Y-%m-%d %H:%M} UTC")
        salida = RunOutput(run_id=run_id, manifest=manifiesto, invocations=int(totales["n"]),
                           failed_invocations=int(totales["fallos"]), cost_usd=float(totales["coste"]))
        self.db.execute("UPDATE run SET status = 'running' WHERE run_id = ?", (run_id,))
        return self._recorrer(salida, models, on_progress=on_progress)

    def _cerrar_tirada(self, salida: RunOutput, acumulado: _Acumulado, models: list[ModelReference]) -> None:
        self._cerrar_manifiesto(salida.manifest, salida, acumulado)
        if self.db is not None:
            self.db.execute(
                "UPDATE run SET manifest_json = ?, status = ? WHERE run_id = ?",
                (salida.manifest.to_json(), salida.status, salida.run_id),
            )
        if self.core is not None:
            self._cerrar_en_core(salida, models)

    def _cerrar_en_core(self, salida: RunOutput, models: list[ModelReference]) -> None:
        estado = {"completed": "succeeded", "failed": "failed_terminal", "interrupted": "failed_terminal"}.get(
            salida.status, "cancelled")
        assert self.core is not None
        self.core.hop(
            salida.run_id, "response" if salida.status == "completed" else "error", f"tirada {salida.status}",
            {"status": salida.status, "invocations": salida.invocations,
             "latency_ms": int((time.monotonic() - self._inicio_tirada) * 1000)})
        self._aviso_core(salida, self.core.record_receipt(
            salida.run_id, estado, {"suite_id": self.suite.id, "invocations": salida.invocations}))
        if self.db is not None and salida.status in {"completed", "aborted"}:
            salida.core_notices += self.core.publish_certifications(
                self.db, self.suite.id, self.suite.hash(), [modelo.key for modelo in models])

    @staticmethod
    def _aviso_core(salida: RunOutput, aviso: str | None) -> None:
        if aviso:
            salida.core_notices.append(aviso)

    # ------------------------------------------------------------- persistencia

    def _abrir_tirada(self, salida: RunOutput) -> None:
        if self.db is None:
            return
        self.db.insert(
            "run",
            {
                "run_id": salida.run_id,
                "created_at": salida.manifest.created_at.isoformat(),
                "suite_id": self.suite.id,
                "suite_hash": self.suite.hash(),
                "label": self.config.label,
                "manifest_json": salida.manifest.to_json(),
                "status": "running",
            },
        )

    def _guardar_caso(self, run_id: str, outcome: CaseOutcome) -> None:
        if self.db is not None:
            self.db.insert("case_result", _case_row(run_id, outcome))

    # ----------------------------------------------------------------- niveles

    def _ejecutar_modelo(
        self,
        modelo: ModelReference,
        *,
        run_id: str,
        salida: RunOutput,
        acumulado: _Acumulado,
        group: str,
        on_progress: Callable[[RunProgress], None] | None,
    ) -> RunResults:
        """Recorre la suite entera contra un modelo."""
        resultados = RunResults(run_id=run_id, manifest=salida.manifest, model_key=modelo.key)
        total_casos = len(self.suite.cases)

        for indice_caso, case in enumerate(self.suite.cases):
            if (case.id, modelo.key) in self._hechos:
                continue  # reanudación: este caso ya quedó medido entero
            motivo = self._not_applicable_reason(case, modelo)
            if motivo is not None:
                self._registrar(resultados, run_id, CaseOutcome(
                    case_id=case.id, model_key=modelo.key, metric=METRIC_PASS,
                    is_not_applicable=True, not_applicable_reason=motivo))
                continue

            medicion = self._medir_caso(
                case, modelo, indice_caso=indice_caso, total_casos=total_casos, run_id=run_id,
                salida=salida, acumulado=acumulado, group=group, on_progress=on_progress,
            )
            if salida.aborted_reason and not medicion.ejecuciones:
                break

            # Determinismo: se MIDE comparando las repeticiones, no se supone.
            if len(medicion.textos) > 1:
                acumulado.deterministas.append(len(set(medicion.textos)) == 1)
            if medicion.textos:
                resultados.sample_output[case.id] = medicion.textos[0]

            # Un caso interrumpido a medias se guarda con lo que llegó a medir: sus
            # repeticiones ya están en `invocation` y el resumen lo dice.
            self._registrar_metricas(case, modelo, medicion, run_id, resultados)
            if salida.aborted_reason:
                break

        return resultados

    def _parar(self, salida: RunOutput) -> bool:
        """Antes de cada invocación: cancelación pedida o presupuesto agotado."""
        if salida.aborted_reason:
            return True
        if self._should_cancel is not None and self._should_cancel():
            salida.aborted_reason = "cancelada a petición del usuario"
            return True
        if self.config.budget_usd is not None and salida.cost_usd >= self.config.budget_usd:
            salida.aborted_reason = (
                f"presupuesto agotado ({salida.cost_usd:.4f} USD de {self.config.budget_usd:.4f})"
            )
            return True
        return False

    def _invocar(
        self,
        case: Case,
        modelo: ModelReference,
        *,
        run_id: str,
        repeticion: int,
        salida: RunOutput,
        acumulado: _Acumulado,
        group: str,
        prompt: str | None = None,
        variant_id: str | None = None,
    ) -> InvocationOutcome:
        """Una llamada al Broker con toda su contabilidad: cuenta, coste, fila y guardas.

        Las repeticiones y las variantes metamórficas pasan por aquí por igual: antes las
        variantes no contaban, no se guardaban y no respetaban presupuesto ni cancelación.
        """
        invocacion = self._invoke_case(case, modelo, group, prompt=prompt)
        if invocacion.error_code == "CANCELLED":
            # Cancelada por el usuario mientras se esperaba: no es un fallo del modelo ni
            # se cuenta, y la tirada queda cancelada (revisión 19-nov, R-1).
            salida.aborted_reason = "cancelada a petición del usuario"
            return invocacion
        salida.invocations += 1
        salida.cost_usd += invocacion.cost_usd
        if self.db is not None:
            fila = _invocation_row(run_id, case.id, modelo.key, repeticion, invocacion)
            fila["variant_id"] = variant_id
            self.db.insert("invocation", fila)
        if invocacion.produced_output:
            # Solo las que respondieron dicen algo de la semilla: una tarea fallida no
            # trae telemetría y «no consta» no es «no se envió».
            acumulado.estados_semilla.append(invocacion.seed_status)
        else:
            salida.failed_invocations += 1
            motivo = ": ".join(filter(None, (invocacion.error_code or "SIN_SALIDA", invocacion.error_message)))
            salida.errors[motivo] = salida.errors.get(motivo, 0) + 1
            if invocacion.auth_failed:
                # Con la credencial rechazada fallará todo lo que queda.
                salida.aborted_reason = f"el Broker rechazó la credencial ({motivo}); renueva el token y relanza"
        if (
            self._exclusion_inicial
            and not self.client.config.supports_learning_exclusion
            and not self.config.accept_learning_contamination
        ):
            salida.aborted_reason = (
                "el Broker dejó de aceptar exclude_from_model_learning a mitad de tirada; se para para no "
                "alterar las estadísticas de su router (usa --acepto-contaminar si lo aceptas)"
            )
        return invocacion

    def _medir_caso(
        self,
        case: Case,
        modelo: ModelReference,
        *,
        indice_caso: int,
        total_casos: int,
        run_id: str,
        salida: RunOutput,
        acumulado: _Acumulado,
        group: str,
        on_progress: Callable[[RunProgress], None] | None,
    ) -> _Medicion:
        """Las N repeticiones de un caso (y sus variantes metamórficas). Aquí se para si toca parar."""
        medicion = _Medicion()

        for repeticion in range(self.config.repetitions):
            if self._parar(salida):
                break
            invocacion = self._invocar(
                case, modelo, run_id=run_id, repeticion=repeticion, salida=salida, acumulado=acumulado, group=group
            )
            if on_progress is not None:
                on_progress(RunProgress(
                    model_key=modelo.key, case_id=case.id, case_index=indice_caso, total_cases=total_casos,
                    repetition=repeticion, total_repetitions=self.config.repetitions,
                    invocations=salida.invocations, cost_usd=salida.cost_usd,
                ))
            if invocacion.error_code == "CANCELLED":
                break
            medicion.ejecuciones.append(invocacion.produced_output)
            if not invocacion.produced_output:
                # Un fallo de ejecución no es una respuesta mala: no entra en latencia,
                # coste, tokens ni acierto. Se cuenta en `execution_success_rate`.
                medicion.fallos += 1
                if salida.aborted_reason:
                    break
                continue
            medicion.textos.append(invocacion.text)
            medicion.latencias.append(invocacion.latency_ms)
            medicion.costes.append(invocacion.cost_usd)
            medicion.tokens.append(float(invocacion.tokens_output))

            # Caso capturado: se coteja contra su salida histórica congelada.
            # Detecta CAMBIO, no calidad.
            if case.baseline_output is not None:
                medicion.coincidencias.append(
                    normalize_text(invocacion.text) == normalize_text(case.baseline_output)
                )
            if case.assertions:
                resultados_aserciones = evaluate_assertions(
                    list(case.assertions), self._evaluation_input(case, invocacion), self.services
                )
                acierto, motivo = aggregate_pass(resultados_aserciones)
                if acierto is None:
                    medicion.motivo_sin_aserciones = "; ".join(
                        filter(None, (r.reason for r in resultados_aserciones))) or motivo
                else:
                    medicion.aciertos.append(acierto)

            if case.metamorphic_relations:
                self._medir_relaciones(
                    case, modelo, invocacion.text, medicion,
                    run_id=run_id, repeticion=repeticion, salida=salida, acumulado=acumulado, group=group,
                )
            if salida.aborted_reason:
                break

        return medicion

    def _medir_relaciones(
        self,
        case: Case,
        modelo: ModelReference,
        referencia: str,
        medicion: _Medicion,
        *,
        run_id: str,
        repeticion: int,
        salida: RunOutput,
        acumulado: _Acumulado,
        group: str,
    ) -> None:
        """Las relaciones metamórficas del caso, evaluadas sobre ESTA repetición.

        Una evaluación por repetición: con una sola (como antes) el contraste exacto no
        puede concluir nunca y la familia D no aportaba dirección. Una variante sin
        salida deja la relación sin evaluar en esa repetición; no la incumple.
        """
        for relation_id in case.metamorphic_relations:
            relacion = self.relations.get(relation_id)
            if relacion is None:
                medicion.relaciones_no_aplicables[relation_id] = f"la relación {relation_id!r} no está cargada"
                continue
            variantes: list[VariantResult] = []
            evaluable = True
            for variant_id, prompt in generate_variants(relacion, case.user_prompt, self.resolver):
                if self._parar(salida):
                    evaluable = False
                    break
                respuesta = self._invocar(
                    case, modelo, run_id=run_id, repeticion=repeticion, salida=salida, acumulado=acumulado,
                    group=group, prompt=prompt, variant_id=f"{relation_id}:{variant_id}",
                )
                if respuesta.error_code == "CANCELLED":
                    return
                if not respuesta.produced_output:
                    evaluable = False
                    break
                variantes.append(VariantResult(variant_id=variant_id, prompt=prompt, output=respuesta.text))
            if not evaluable:
                medicion.relaciones_fallidas[relation_id] = medicion.relaciones_fallidas.get(relation_id, 0) + 1
                continue
            resultado = evaluate_relation(relacion, referencia, variantes, embedder=self.embedder)
            if resultado.not_applicable:
                medicion.relaciones_no_aplicables[relation_id] = resultado.reason
                continue
            medicion.relaciones.setdefault(relation_id, []).append(resultado.passed)

    # ------------------------------------------------------------- resultados

    def _registrar(self, resultados: RunResults, run_id: str, outcome: CaseOutcome) -> None:
        resultados.outcomes[(outcome.case_id, outcome.metric)] = outcome
        self._guardar_caso(run_id, outcome)

    def _registrar_metricas(
        self,
        case: Case,
        modelo: ModelReference,
        medicion: _Medicion,
        run_id: str,
        resultados: RunResults,
    ) -> None:
        """Agrega las repeticiones a una observación por caso y métrica."""
        if not medicion.ejecuciones:
            return
        sin_salida = not medicion.textos

        def binaria(metrica: str, valores: list[bool], fallidas: int, *, estable: bool = True) -> None:
            agregado = aggregate_binary(valores)
            self._registrar(resultados, run_id, CaseOutcome(
                case_id=case.id, model_key=modelo.key, metric=metrica,
                case_score=agregado.score, case_stability=agregado.stability if valores else None,
                repetitions=agregado.repetitions, failed_repetitions=fallidas,
                is_unstable=estable and bool(valores) and agregado.stability < self.suite.unstable.min_stability,
                values=list(agregado.values),
            ))

        # Siempre: qué parte de las repeticiones produjo salida evaluable.
        binaria(METRIC_EXECUTION, medicion.ejecuciones, 0, estable=False)

        if case.assertions:
            if medicion.aciertos or sin_salida:
                binaria(METRIC_PASS, medicion.aciertos, medicion.fallos)
            else:
                # Hubo salida, pero ninguna aserción se pudo evaluar: no es un suspenso,
                # es ausencia de medición, y se dice por qué (contrato de `aggregate_pass`).
                self._registrar(resultados, run_id, CaseOutcome(
                    case_id=case.id, model_key=modelo.key, metric=METRIC_PASS, is_not_applicable=True,
                    not_applicable_reason=f"ninguna aserción aplicable: {medicion.motivo_sin_aserciones}"))
        if case.baseline_output is not None:
            binaria(METRIC_OUTPUT_MATCH, medicion.coincidencias, medicion.fallos)

        for metrica, valores in zip(
            _METRICAS_DE_SALIDA, (medicion.latencias, medicion.costes, medicion.tokens), strict=True
        ):
            agregado = aggregate_continuous(valores)
            self._registrar(resultados, run_id, CaseOutcome(
                case_id=case.id, model_key=modelo.key, metric=metrica,
                case_score=agregado.score, case_stability=agregado.stability if valores else None,
                repetitions=agregado.repetitions, failed_repetitions=medicion.fallos,
                # Una latencia variable es un hecho del modelo, no un caso roto.
                is_unstable=False, values=list(agregado.values),
            ))

        for relation_id in case.metamorphic_relations:
            cumplidas = medicion.relaciones.get(relation_id, [])
            # Sin salida principal no hay nada que transformar: la relación tampoco se pudo evaluar.
            fallidas = medicion.relaciones_fallidas.get(relation_id, 0) + (medicion.fallos if sin_salida else 0)
            if cumplidas or fallidas:
                binaria(f"mr:{relation_id}", cumplidas, fallidas)
            elif relation_id in medicion.relaciones_no_aplicables and not sin_salida:
                self._registrar(resultados, run_id, CaseOutcome(
                    case_id=case.id, model_key=modelo.key, metric=f"mr:{relation_id}", is_not_applicable=True,
                    not_applicable_reason=medicion.relaciones_no_aplicables[relation_id]))

    def _sellar_contrato_broker(self, manifiesto: RunManifest) -> None:
        """Copia al manifiesto lo que promete el Broker EN MARCHA, al arrancar."""
        manifiesto.broker_contract = BrokerContractFlags(
            version=self.client.contract_version,
            invocation_contract=self.client.supports_invocation_contract,
            prompt_compression_echo=self.client.supports_prompt_compression_echo,
            canonical_artifacts=self.client.supports_canonical_artifacts,
            auxiliary_invocations=self.client.performs_auxiliary_invocations,
            auxiliary_invocations_optout=self.client.supports_auxiliary_optout,
        )

    # ------------------------------------------------------------ cierre

    def _cerrar_manifiesto(self, manifiesto: RunManifest, salida: RunOutput, acumulado: _Acumulado) -> None:
        """Sella las banderas y anota lo que faltó, incluida la interrupción."""
        self._seal_reproducibility(manifiesto, acumulado.deterministas, acumulado.estados_semilla)
        for garantia in self.client.missing_guarantees:
            manifiesto.declare_missing(garantia)
        manifiesto.fixtures = self.resolver.used_hashes()
        if salida.aborted_reason:
            manifiesto.notes.append(f"tirada interrumpida: {salida.aborted_reason}")
        resumen_fallos = salida.failure_summary()
        if resumen_fallos:
            manifiesto.notes.append(resumen_fallos)

