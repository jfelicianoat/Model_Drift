"""Regresión de la auditoría del 18-nov-2026 (docs/auditoria 20261118).

Cada prueba nació en la auditoría afirmando el comportamiento ESPERADO y fallando
contra Model_Drift 0.4.7; aquí quedan para que los defectos no vuelvan. Cuando el
propietario decidió una regla distinta de la que esperaba la auditoría (Core
implícito con interruptor, H-21), la prueba refleja la regla decidida.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from model_drift.broker_contracts import ModelReference
from model_drift.cases import load_suite
from model_drift.cli import _load_run
from model_drift.cli import main as cli_main
from model_drift.comparison import compare_runs
from model_drift.config import AppConfig
from model_drift.db import Database
from model_drift.domain import ChangeDirection, ChangeStatus, RunVerdict
from model_drift.metamorphic import generate_variants, load_relations
from model_drift.policy import RegressionPolicy
from model_drift.runner import RunConfig, Runner
from tests.broker_fake import FakeBroker

VIEJO = ModelReference(provider="ollama", deployment="local", model="viejo:1b")
NUEVO = ModelReference(provider="ollama", deployment="local", model="nuevo:1b")

POLITICA = {
    "blocking": {"pass_rate": {"max_drop_pp": 0, "minimum_practical_effect_pp": 2, "max_regressed_cases": 0}},
}


def _suite(tmp: Path, casos: list[dict[str, Any]], nombre: str = "suite.yaml") -> Path:
    ruta = tmp / nombre
    ruta.write_text(
        yaml.safe_dump({"id": "audit", "version": "1", "cases": casos}, allow_unicode=True),
        encoding="utf-8",
    )
    return ruta


def _broker() -> FakeBroker:
    broker = FakeBroker()
    broker.add_model(VIEJO.key)
    broker.add_model(NUEVO.key)
    return broker


def _tirada(broker: FakeBroker, suite_path: Path, db: Database, modelo: ModelReference, *,
            reps: int = 5, relaciones: dict | None = None, **cfg: Any):
    cliente = broker.client()
    runner = Runner(cliente, load_suite(suite_path), db=db, config=RunConfig(repetitions=reps, **cfg),
                    relations=relaciones or {})
    return runner.run([modelo])


# ---------------------------------------------------------------------------
# AUD-T01 · Un 422 cualquiera apaga la exclusión del aprendizaje
# ---------------------------------------------------------------------------


class _Broker422(FakeBroker):
    """Rechaza UNA vez un prompt concreto con un 422 que no tiene nada que ver
    con `exclude_from_model_learning` (p. ej. prompt demasiado largo)."""

    prompt_malo: str = "PROMPT-ENORME"

    def _create_task(self, request: httpx.Request) -> httpx.Response:
        cuerpo = json.loads(request.content.decode("utf-8"))
        if cuerpo["content"]["prompt"] == self.prompt_malo:
            self.requests.append(cuerpo)
            return httpx.Response(
                422, json={"detail": {"code": "CONTRACT_VALIDATION_FAILED",
                                      "message": "content.prompt: exceeds context window"}})
        return super()._create_task(request)


def test_t01_un_422_ajeno_no_debe_apagar_la_exclusion_del_aprendizaje() -> None:
    """Esperado (README «Medir sin degradar lo que se mide», cli.py docstring):
    contra un Broker que SÍ admite `exclude_from_model_learning`, la tirada no
    debe enviar tráfico sin esa marca. Un 422 por otro motivo no prueba que el
    Broker no admita la bandera."""
    broker = _Broker422()
    broker.add_model(VIEJO.key)
    broker.respond_fixed(VIEJO.key, "ok")
    cliente = broker.client()
    cliente.probe_contract()
    assert cliente.config.supports_learning_exclusion is True  # el Broker lo anuncia

    cliente.invoke(prompt=_Broker422.prompt_malo, target=VIEJO)
    cliente.invoke(prompt="otro caso normal", target=VIEJO)

    ultima = broker.requests[-1]
    assert ultima.get("exclude_from_model_learning") is True, (
        "tras un 422 ajeno, las invocaciones siguientes salen SIN exclude_from_model_learning: "
        f"supports_learning_exclusion={cliente.config.supports_learning_exclusion}, "
        f"garantías perdidas={cliente.missing_guarantees}"
    )


# ---------------------------------------------------------------------------
# AUD-T02/T03 · Variantes metamórficas fuera de la contabilidad
# ---------------------------------------------------------------------------


def _suite_metamorfica(tmp: Path) -> tuple[Path, dict]:
    rel_path = tmp / "rel.yaml"
    rel_path.write_text(yaml.safe_dump([{
        "id": "mr-distractor", "version": "1",
        "transformation": {"kind": "contexto_irrelevante", "variants": 2},
        "relation": "invariancia", "comparator": {"kind": "normalizado"},
        "success_criterion": "al menos 2 de 2",
    }]), encoding="utf-8")
    suite = _suite(tmp, [{"id": "mr-01", "prompt": "Total de 800 + 21 %?",
                          "metamorphic_relations": ["mr-distractor"]}])
    return suite, load_relations(rel_path)


def test_t02_las_variantes_metamorficas_cuentan_como_invocaciones_y_se_guardan(tmp_path: Path) -> None:
    """Esperado (runner/filas.py: «La salida CRUDA se guarda siempre»;
    RunConfig.budget_usd; RunOutput.invocations): toda llamada al Broker de la
    tirada cuenta, se guarda y consume presupuesto."""
    suite, relaciones = _suite_metamorfica(tmp_path)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, "968")
    with Database(tmp_path / "a.sqlite") as db:
        salida = _tirada(broker, suite, db, VIEJO, reps=5, relaciones=relaciones)
        filas = db.query("SELECT COUNT(*) AS n FROM invocation WHERE run_id = ?", (salida.run_id,))[0]["n"]
    enviadas = len(broker.requests)
    assert salida.invocations == enviadas and filas == enviadas, (
        f"peticiones al Broker={enviadas}, RunOutput.invocations={salida.invocations}, "
        f"filas en invocation={filas}"
    )


def test_t03_una_variante_que_falla_no_es_un_incumplimiento_de_la_relacion(tmp_path: Path) -> None:
    """Esperado (domain.ChangeStatus.fallo_nuevo: «Es un fallo de EJECUCIÓN, no
    de calidad»): si la variante no obtuvo respuesta del Broker, la relación no
    se puede evaluar; no debe contarse como que el modelo la incumplió."""
    suite, relaciones = _suite_metamorfica(tmp_path)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, "968")
    caso = load_suite(suite).cases[0]
    from model_drift.fixtures import FixtureResolver

    for _vid, prompt in generate_variants(relaciones["mr-distractor"], caso.user_prompt, FixtureResolver(tmp_path)):
        broker.fail_prompts[prompt] = "PROVIDER_TIMEOUT"
    with Database(tmp_path / "a.sqlite") as db:
        salida = _tirada(broker, suite, db, VIEJO, reps=5, relaciones=relaciones)
    mr = salida.results[VIEJO.key].outcomes.get(("mr-01", "mr:mr-distractor"))
    assert mr is None or mr.is_not_applicable or mr.failed_repetitions > 0, (
        f"las variantes fallaron por PROVIDER_TIMEOUT y la relación quedó como incumplida: "
        f"case_score={mr.case_score if mr else None}, failed_repetitions={mr.failed_repetitions if mr else None}"
    )


def test_t04_una_relacion_metamorfica_puede_llegar_a_dar_direccion(tmp_path: Path) -> None:
    """Esperado (README «Qué mide», familia D; evidencia.py: relación metamórfica
    es evidencia de nivel 2): si el modelo nuevo rompe la invariancia en el
    100 % de las ejecuciones, el caso debe poder salir como regresión."""
    suite, relaciones = _suite_metamorfica(tmp_path)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, "968")  # mismo texto en todas: cumple invariancia
    # El nuevo contesta distinto según el prompt: rompe la invariancia siempre.
    broker.respond(NUEVO.key, lambda prompt, modelo, vistas: f"respuesta {len(prompt)}")
    with Database(tmp_path / "a.sqlite") as db:
        base = _tirada(broker, suite, db, VIEJO, reps=10, relaciones=relaciones)
        cand = _tirada(broker, suite, db, NUEVO, reps=10, relaciones=relaciones)
    informe = compare_runs(base.results[VIEJO.key], cand.results[NUEVO.key], suite=load_suite(suite))
    mr = next(o for o in informe.outcomes if o.metric == "mr:mr-distractor")
    assert mr.change_direction is ChangeDirection.regresion, (
        f"base={mr.baseline_score} cand={mr.candidate_score} -> {mr.change_status.value}/"
        f"{mr.change_direction.value}; notas={mr.notes}"
    )


# ---------------------------------------------------------------------------
# AUD-T05/T06 · Repeticiones fallidas y métricas
# ---------------------------------------------------------------------------


class _BrokerIntermitente(FakeBroker):
    """El modelo NUEVO falla (timeout del proveedor) en 4 de cada 5 llamadas."""

    def _create_task(self, request: httpx.Request) -> httpx.Response:
        cuerpo = json.loads(request.content.decode("utf-8"))
        objetivo = cuerpo["model_requirements"]["target_model"]["model"]
        if objetivo == NUEVO.model:
            self._n = getattr(self, "_n", 0) + 1
            if self._n % 5 != 0:
                self.fail_prompts[cuerpo["content"]["prompt"]] = "PROVIDER_TIMEOUT"
            else:
                self.fail_prompts.pop(cuerpo["content"]["prompt"], None)
        return super()._create_task(request)


def _suite_json(tmp: Path) -> Path:
    return _suite(tmp, [{"id": f"json-{i}", "prompt": f"Devuelve el total {i} en JSON.",
                         "assertions": [{"type": "json_valid"}]} for i in range(6)])


def test_t05_fallar_4_de_cada_5_veces_no_puede_salir_como_sin_regresion(tmp_path: Path) -> None:
    """Esperado (domain.ChangeStatus.fallo_nuevo: la ejecución «dejó de producir
    salida evaluable» es un estado propio que el informe debe hacer visible): un
    modelo que deja de responder en el 80 % de las repeticiones no puede salir
    con veredicto `pass`. Política: la constante POLITICA (pass_rate bloqueante,
    igual que el bloque `blocking` de politica-ejemplo.yaml)."""
    suite = _suite_json(tmp_path)
    broker = _BrokerIntermitente()
    broker.add_model(VIEJO.key)
    broker.add_model(NUEVO.key)
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    broker.respond_fixed(NUEVO.key, '{"total": 1}')
    with Database(tmp_path / "a.sqlite") as db:
        base = _tirada(broker, suite, db, VIEJO, reps=5)
        cand = _tirada(broker, suite, db, NUEVO, reps=5)
    informe = compare_runs(base.results[VIEJO.key], cand.results[NUEVO.key], suite=load_suite(suite),
                           policy=RegressionPolicy.from_mapping(POLITICA))
    pass_rate = [o for o in informe.outcomes if o.metric == "pass_rate"]
    resumen = {(o.case_id, o.change_status.value, o.candidate_score) for o in pass_rate}
    # Autoevaluación previa al arbitraje: la primera versión aceptaba «hay un
    # fallo_nuevo» como alarma suficiente y pasaba aunque el veredicto fuera `pass`.
    assert informe.verdict.verdict is not RunVerdict.pass_, (
        f"tirada candidata: {cand.failed_invocations}/{cand.invocations} invocaciones sin salida; "
        f"veredicto={informe.verdict.verdict.value}; pass_rate={sorted(resumen)}"
    )


def test_t06_las_repeticiones_fallidas_no_entran_en_latencia_ni_tokens(tmp_path: Path) -> None:
    """Esperado (domain.CaseOutcome.failed_repetitions: «Repeticiones que no
    produjeron salida evaluable»; produced_output: «Un fallo de ejecución no es
    una respuesta mala»): la latencia/tokens de una llamada que falló no
    describen al modelo. Mezclarlas fabrica «mejoras» de tokens y coste."""
    suite = _suite_json(tmp_path)
    broker = _BrokerIntermitente()
    broker.add_model(VIEJO.key)
    broker.add_model(NUEVO.key)
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    broker.respond_fixed(NUEVO.key, '{"total": 1}')
    with Database(tmp_path / "a.sqlite") as db:
        base = _tirada(broker, suite, db, VIEJO, reps=5)
        cand = _tirada(broker, suite, db, NUEVO, reps=5)
    informe = compare_runs(base.results[VIEJO.key], cand.results[NUEVO.key], suite=load_suite(suite))
    tokens = [o for o in informe.outcomes if o.metric == "output_tokens"]
    mejoras = [o.case_id for o in tokens if o.change_direction is ChangeDirection.mejora]
    valores = cand.results[NUEVO.key].outcomes[("json-0", "output_tokens")].values
    assert 0.0 not in valores and not mejoras, (
        f"tokens por repetición del candidato (json-0)={valores}; casos con 'mejora' de tokens={mejoras}"
    )


# ---------------------------------------------------------------------------
# AUD-T07 · output_match hereda la dirección de las aserciones
# ---------------------------------------------------------------------------


def test_t07_output_match_nunca_da_direccion(tmp_path: Path) -> None:
    """Esperado (domain.METRIC_OUTPUT_MATCH: «Que ese cambio sea a mejor o a peor
    no lo decide esta métrica —no aporta evidencia evaluativa—»): aunque el
    caso tenga aserciones, la coincidencia con la salida histórica no puede
    salir como regresión."""
    suite = _suite(tmp_path, [{
        "id": "cap-01", "provenance": "capturado", "prompt": "Total en JSON",
        "baseline_output": '{"total": 1}',
        "assertions": [{"type": "json_valid"}],
    }])
    broker = _broker()
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    broker.respond_fixed(NUEVO.key, '{"total": 1.0}')  # sigue siendo JSON válido: no empeora
    with Database(tmp_path / "a.sqlite") as db:
        base = _tirada(broker, suite, db, VIEJO, reps=10)
        cand = _tirada(broker, suite, db, NUEVO, reps=10)
    informe = compare_runs(base.results[VIEJO.key], cand.results[NUEVO.key], suite=load_suite(suite))
    om = next(o for o in informe.outcomes if o.metric == "output_match")
    assert om.change_direction is ChangeDirection.sin_direccion, (
        f"output_match {om.baseline_score}->{om.candidate_score}: {om.change_status.value}/"
        f"{om.change_direction.value} con evidencia {om.evidence_kind}"
    )


# ---------------------------------------------------------------------------
# AUD-T08 · `comparar` sin --suite nunca bloquea
# ---------------------------------------------------------------------------


def test_t08_comparar_sin_suite_no_debe_aprobar_una_caida_total(tmp_path: Path, monkeypatch, capsys) -> None:
    """Esperado (README: `comparar` devuelve 3 si la política bloquea, «así que
    puede cortar una entrega desde CI»): una caída de pass_rate del 100 % al 0 %
    con política bloqueante no puede salir con código 0. El manifiesto guarda
    `suite_path`, así que la CLI podría cargar la suite o, al menos, negarse."""
    suite = _suite_json(tmp_path)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    broker.respond_fixed(NUEVO.key, "no es json")
    db_path = tmp_path / "a.sqlite"
    with Database(db_path) as db:
        base = _tirada(broker, suite, db, VIEJO, reps=5)
        cand = _tirada(broker, suite, db, NUEVO, reps=5)
    pol = tmp_path / "pol.yaml"
    pol.write_text(yaml.safe_dump(POLITICA), encoding="utf-8")
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(yaml.safe_dump({"database": str(db_path)}), encoding="utf-8")
    monkeypatch.delenv("MODEL_DRIFT_CORE_URL", raising=False)

    con_suite = cli_main(["--config", str(cfg), "comparar", base.run_id, cand.run_id,
                          "--suite", str(suite), "--politica", str(pol)])
    sin_suite = cli_main(["--config", str(cfg), "comparar", base.run_id, cand.run_id, "--politica", str(pol)])
    capsys.readouterr()
    assert con_suite == 3, f"con --suite el código fue {con_suite}"
    assert sin_suite != 0, f"sin --suite el código fue {sin_suite}: la caída 100 %->0 % sale aprobada"


# ---------------------------------------------------------------------------
# AUD-T09 · Una tirada que revienta a medias no guarda nada
# ---------------------------------------------------------------------------


class _BrokerQueSeCae(FakeBroker):
    """Tras N tareas, el Broker devuelve JSON que no es un TaskState (p. ej.
    un proxy intermedio con una página de error 200)."""

    limite: int = 7

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path.startswith("/api/v1/tasks/") and self._counter > self.limite:
            return httpx.Response(200, json={"error": "upstream"})
        return super().handler(request)


def test_t09_lo_medido_antes_de_un_error_inesperado_se_conserva(tmp_path: Path) -> None:
    """Esperado (README: «cancelarla sin perder lo ya medido»; runner.run:
    «hay que poder pararla sin matar el proceso y perder lo ya medido»): si la
    tirada se interrumpe por un error no previsto, lo ya medido debe quedar en
    la base (o, como mínimo, la tirada debe quedar registrada como fallida)."""
    suite = _suite_json(tmp_path)
    broker = _BrokerQueSeCae()
    broker.add_model(VIEJO.key)
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    with Database(tmp_path / "a.sqlite") as db:
        with pytest.raises(Exception) as info:
            _tirada(broker, suite, db, VIEJO, reps=5)
        tiradas = db.query("SELECT COUNT(*) AS n FROM run")[0]["n"]
        invocaciones = db.query("SELECT COUNT(*) AS n FROM invocation")[0]["n"]
    with Database(tmp_path / "a.sqlite") as db:
        estado = db.query("SELECT status FROM run")[0]["status"]
    assert estado == "interrupted"
    assert tiradas == 1 and invocaciones > 0, (
        f"excepción {type(info.value).__name__} tras {broker._counter} tareas enviadas: "
        f"tiradas guardadas={tiradas}, invocaciones guardadas={invocaciones}"
    )


# ---------------------------------------------------------------------------
# AUD-T10 · Parámetros de generación distintos pasan por comparables
# ---------------------------------------------------------------------------


def test_t10_temperaturas_distintas_no_son_comparables(tmp_path: Path) -> None:
    """Esperado (README §4: «Lo que sí tiene que coincidir es el instrumento:
    runtime, su versión, parámetros pedidos y aplicados»): una base a
    temperatura 0 y una candidata a 0.9 del MISMO modelo no son comparables."""
    suite = _suite_json(tmp_path)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    with Database(tmp_path / "a.sqlite") as db:
        base = _tirada(broker, suite, db, VIEJO, reps=5, temperature=0.0)
        cand = _tirada(broker, suite, db, VIEJO, reps=5, temperature=0.9, seed=None)
    informe = compare_runs(base.results[VIEJO.key], cand.results[VIEJO.key], suite=load_suite(suite))
    assert not informe.comparability.comparable, (
        f"requested_params base={base.manifest.requested_params} cand={cand.manifest.requested_params}; "
        f"comparable={informe.comparability.comparable}"
    )


# ---------------------------------------------------------------------------
# AUD-T11 · Conversación multi-turno y documentos de contexto
# ---------------------------------------------------------------------------


def test_t11_el_caso_multiturno_llega_entero_al_modelo(tmp_path: Path) -> None:
    """Esperado (cases.py: «Un caso no es un prompt… Tiene que poder representar
    conversación, contexto…»): los turnos previos y `context.documents` deben
    llegar al modelo, o la suite debe rechazar el caso al cargar."""
    suite = _suite(tmp_path, [{
        "id": "multi-01",
        "messages": [
            {"role": "user", "content": "Mi cliente se llama ACME-7731."},
            {"role": "assistant", "content": "Anotado."},
            {"role": "user", "content": "¿Cómo se llama mi cliente?"},
        ],
        "context": {"documents": ["DOC-SECRETO-4242"]},
        "assertions": [{"type": "regex", "pattern": "ACME-7731"}],
    }])
    broker = _broker()
    broker.respond_fixed(VIEJO.key, "ACME-7731")
    with Database(tmp_path / "a.sqlite") as db:
        _tirada(broker, suite, db, VIEJO, reps=1)
    enviado = broker.requests[0]["content"]["prompt"]
    assert "ACME-7731" in enviado and "DOC-SECRETO-4242" in enviado, f"prompt enviado al Broker: {enviado!r}"


# ---------------------------------------------------------------------------
# AUD-T12 · Valores por defecto
# ---------------------------------------------------------------------------


def test_t12_sin_yaml_las_repeticiones_por_defecto_permiten_concluir(tmp_path: Path, monkeypatch) -> None:
    """Esperado (model_drift.yaml y GUI: «Menos de 5 repeticiones no permite
    concluir nada»): sin fichero de configuración, el valor por defecto no
    debería condenar todos los casos a `indeterminado`."""
    monkeypatch.chdir(tmp_path)
    assert AppConfig.load().repetitions >= 5, f"AppConfig().repetitions={AppConfig.load().repetitions}"


def test_t13_referencia_de_modelo_con_barra_en_el_nombre(tmp_path: Path) -> None:
    """Esperado (catálogo del Broker: el campo `model` de un despliegue cloud/api
    puede contener «/», p. ej. `meta-llama/llama-3.1-8b-instruct` en
    OpenRouter/NVIDIA): `--modelo proveedor/despliegue/modelo` debe aceptarlo.
    Se comprueba también si en la BD real hay alguno así (solo lectura)."""
    ref = None
    error = None
    try:
        ref = AppConfig().model_reference("nvidia/api/meta/llama-3.1-8b-instruct")
    except ValueError as exc:
        error = str(exc)
    assert ref is not None and ref.model == "meta/llama-3.1-8b-instruct", error


# ---------------------------------------------------------------------------
# AUD-T14 · Comparar con una tirada interrumpida
# ---------------------------------------------------------------------------


def test_t14_una_tirada_cancelada_a_medias_avisa_al_compararla(tmp_path: Path) -> None:
    """Esperado (policy.max_indeterminate_ratio: «un veredicto calculado sobre
    media suite no es un veredicto»): comparar contra una tirada cancelada que
    solo midió 1 de 6 casos no puede dar `pass` sin decir que faltan casos."""
    suite = _suite_json(tmp_path)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    broker.respond_fixed(NUEVO.key, '{"total": 1}')
    with Database(tmp_path / "a.sqlite") as db:
        base = _tirada(broker, suite, db, VIEJO, reps=5)
        cliente = broker.client()
        runner = Runner(cliente, load_suite(suite), db=db, config=RunConfig(repetitions=5))
        llamadas = {"n": 0}

        def cancelar() -> bool:
            llamadas["n"] += 1
            return llamadas["n"] > 7  # cancela en el segundo caso
        cand = runner.run([NUEVO], should_cancel=cancelar)
        _, res_cand = _load_run(db, cand.run_id)
    informe = compare_runs(base.results[VIEJO.key], res_cand[NUEVO.key], suite=load_suite(suite),
                           policy=RegressionPolicy.from_mapping(POLITICA))
    casos_cand = {c for c, m in res_cand[NUEVO.key].outcomes if m == "pass_rate"}
    assert informe.verdict.verdict is not RunVerdict.pass_ or informe.notes, (
        f"candidata {cand.status} con casos medidos={sorted(casos_cand)}; "
        f"veredicto={informe.verdict.verdict.value}; n_indeterminate={informe.n_indeterminate}/{informe.n_cases}"
    )


def test_t15_un_caso_que_deja_de_responder_del_todo_no_es_una_mejora(tmp_path: Path) -> None:
    """Esperado (domain.ChangeStatus.fallo_nuevo; README «Cambio no es
    regresión»): si el candidato no responde NUNCA en un caso, ese caso es
    `fallo_nuevo` en su métrica de acierto y ninguna métrica suya puede salir
    como `mejora`; el veredicto no puede ser `pass`."""
    suite = _suite_json(tmp_path)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    broker.respond_fixed(NUEVO.key, '{"total": 1}')
    with Database(tmp_path / "a.sqlite") as db:
        base = _tirada(broker, suite, db, VIEJO, reps=5)
        broker.fail_prompts["Devuelve el total 0 en JSON."] = "PROVIDER_TIMEOUT"
        cand = _tirada(broker, suite, db, NUEVO, reps=5)
    informe = compare_runs(base.results[VIEJO.key], cand.results[NUEVO.key], suite=load_suite(suite),
                           policy=RegressionPolicy.from_mapping(POLITICA))
    caso = {o.metric: (o.change_status.value, o.change_direction.value) for o in informe.outcomes
            if o.case_id == "json-0"}
    assert caso.get("pass_rate", ("",))[0] == "fallo_nuevo" and all(
        d != "mejora" for _, d in caso.values()) and informe.verdict.verdict is not RunVerdict.pass_, (
        f"json-0 por métrica={caso}; veredicto={informe.verdict.verdict.value}"
    )


def test_t16_los_casos_no_aplicables_no_vuelven_inconcluyente_la_comparacion(tmp_path: Path) -> None:
    """Mejora C-9 adoptada (runner/__init__.py regla 1: «Capacidad ausente = not_applicable…
    Contar ausencia de capacidad como fallo convertiría el ranking en una
    mentira»; policy.max_indeterminate_ratio habla de casos SIN conclusión):
    dos modelos idénticos sobre 4 casos medibles + 2 que exigen una capacidad
    no comprobada deben dar `pass`, no `indeterminado`."""
    casos = [{"id": f"json-{i}", "prompt": f"Total {i} en JSON", "assertions": [{"type": "json_valid"}]}
             for i in range(4)]
    casos += [{"id": f"tools-{i}", "prompt": f"Saldo {i}", "required_capabilities": ["function_calling"],
               "assertions": [{"type": "tool_call", "name": "saldo"}]} for i in range(2)]
    suite = _suite(tmp_path, casos)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    broker.respond_fixed(NUEVO.key, '{"total": 1}')
    with Database(tmp_path / "a.sqlite") as db:
        base = _tirada(broker, suite, db, VIEJO, reps=5)
        cand = _tirada(broker, suite, db, NUEVO, reps=5)
    informe = compare_runs(base.results[VIEJO.key], cand.results[NUEVO.key], suite=load_suite(suite),
                           policy=RegressionPolicy.from_mapping(POLITICA))
    assert informe.verdict.verdict is RunVerdict.pass_, (
        f"veredicto={informe.verdict.verdict.value}; razones={informe.verdict.reasons}; "
        f"no aplicables={informe.n_not_applicable}; indeterminados={informe.n_indeterminate}/{informe.n_cases}"
    )


def test_t17_un_timeout_no_hace_afirmar_que_el_broker_no_envio_la_semilla(tmp_path: Path) -> None:
    """Esperado (R5, README «Nunca se afirma una garantía que no se tiene»): si una
    invocación falla, no hay telemetría y NO CONSTA qué pasó con la semilla.
    `seed_fijada=False` es prudente (arbitraje O-3); lo que no procede es
    afirmar que «el Broker no envió la semilla», que es un hecho no observado."""
    suite = _suite_json(tmp_path)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    broker.fail_prompts["Devuelve el total 0 en JSON."] = "TASK_TIMEOUT"
    with Database(tmp_path / "a.sqlite") as db:
        salida = _tirada(broker, suite, db, VIEJO, reps=5)
    afirmaciones = [g for g in salida.manifest.missing_guarantees if "no envió la semilla" in g]
    assert not afirmaciones, (
        f"seed_fijada={salida.manifest.reproducibility.seed_fijada}; el manifiesto afirma: {afirmaciones}"
    )


def test_t18_presupuesto_agotado_aborta_guarda_y_no_se_pasa(tmp_path: Path) -> None:
    """Esperado (cli: «--presupuesto: tope de coste en USD»; runner: aborted_reason
    «presupuesto agotado»): la tirada queda `aborted` y se guarda. El «exceso ≤ 1
    invocación» NO sale de una fuente: es lo que implica comprobar antes de
    invocar y se registra como observación (arbitraje P-8)."""
    suite = _suite_json(tmp_path)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    with Database(tmp_path / "a.sqlite") as db:
        salida = _tirada(broker, suite, db, VIEJO, reps=5, budget_usd=0.0001)
        guardada = db.query("SELECT status FROM run WHERE run_id = ?", (salida.run_id,))
    coste_unitario = salida.cost_usd / max(1, salida.invocations)
    print(f"T18: status={salida.status} invocaciones={salida.invocations} coste={salida.cost_usd:.6f} "
          f"tope=0.0001 guardada={[dict(r) for r in guardada]}")
    assert salida.status == "aborted" and guardada and guardada[0]["status"] == "aborted"
    assert salida.cost_usd <= 0.0001 + coste_unitario + 1e-12


def test_t19_credencial_rechazada_deja_la_tirada_failed(tmp_path: Path) -> None:
    """Esperado (README «Tiradas que no midieron nada»): con el token rechazado la
    tirada se para en la primera invocación y queda `failed` con AUTH."""
    suite = _suite_json(tmp_path)
    broker = FakeBroker(reject_admin_token=True)
    broker.add_model(VIEJO.key)
    with Database(tmp_path / "a.sqlite") as db:
        salida = _tirada(broker, suite, db, VIEJO, reps=5)
    print(f"T19: status={salida.status} invocaciones={salida.invocations} errores={salida.errors}")
    assert salida.status == "failed" and salida.invocations == 1 and any("AUTH" in k for k in salida.errors)


# ---------------------------------------------------------------------------
# Ronda 3 · áreas que la ronda 2 dejaba pendientes
# ---------------------------------------------------------------------------


def test_t21_asercion_semantica_sin_embeddings_no_desaparece_en_silencio(tmp_path: Path) -> None:
    """Esperado (oracles.aggregate_pass: «Devuelve None si ninguna aserción era
    aplicable… quien llama debe tratarlo como `not_applicable`»): sin modelo de
    embeddings, el caso semántico queda como NO APLICA con motivo; no debe
    desaparecer de pass_rate sin dejar rastro."""
    suite = _suite(tmp_path, [{"id": "sem-01", "prompt": "Resume la factura",
                               "assertions": [{"type": "semantic_similarity", "reference": "Total 968 EUR",
                                               "threshold": 0.8, "calibration": "inventado"}]}])
    broker = _broker()
    broker.respond_fixed(VIEJO.key, "Total 968 EUR")
    with Database(tmp_path / "a.sqlite") as db:
        salida = _tirada(broker, suite, db, VIEJO, reps=5)
    res = salida.results[VIEJO.key].outcomes.get(("sem-01", "pass_rate"))
    assert res is not None and res.is_not_applicable, (
        f"pass_rate de sem-01={res}; métricas registradas="
        f"{sorted(m for c, m in salida.results[VIEJO.key].outcomes if c == 'sem-01')}"
    )


def test_t22_core_no_certifica_un_modelo_que_no_responde_la_mayoria(tmp_path: Path) -> None:
    """Esperado (README §AI OS Core: la certificación es «el veredicto de cada
    modelo sobre la suite», con la que «Core decide qué modelos usan las demás
    apps»): un modelo que da timeout en 5 de 8 casos no puede quedar CERTIFIED."""
    from tests.test_ai_os_core import FakeCore

    casos = [{"id": f"json-{i}", "prompt": f"Total {i} en JSON", "assertions": [{"type": "json_valid"}]}
             for i in range(8)]
    suite = _suite(tmp_path, casos)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    for i in range(5):
        broker.fail_prompts[f"Total {i} en JSON"] = "TASK_TIMEOUT"
    core = FakeCore()
    with Database(tmp_path / "a.sqlite") as db:
        runner = Runner(broker.client(), load_suite(suite), db=db, config=RunConfig(repetitions=5),
                        core=core.client())
        salida = runner.run([VIEJO])
    certs = [body for path, body in core.calls if path == "/api/v1/certifications"]
    assert certs and certs[0]["evaluation_verdict"] != "CERTIFIED", (
        f"{salida.failed_invocations}/{salida.invocations} invocaciones sin salida; certificación={certs}"
    )


def test_t23_core_implicito_se_puede_apagar(tmp_path: Path, monkeypatch) -> None:
    """Regla decidida (H-21): con Core instalado la app lo usa aunque no haya `core_url`
    (nadie pega tokens), pero `core_enabled: false` o MODEL_DRIFT_CORE_DISABLED=1 lo apagan."""
    conexion = tmp_path / "conexion"
    conexion.mkdir()
    (conexion / "model_drift.json").write_text(json.dumps({"core_url": "http://127.0.0.1:9", "token": "x"}),
                                               encoding="utf-8")
    monkeypatch.setenv("AI_OS_CONNECT_DIR", str(conexion))
    monkeypatch.delenv("MODEL_DRIFT_CORE_URL", raising=False)
    monkeypatch.delenv("MODEL_DRIFT_CORE_DISABLED", raising=False)
    assert AppConfig().core_settings() == ("http://127.0.0.1:9", "x")
    assert AppConfig(core_enabled=False).core_client() is None
    monkeypatch.setenv("MODEL_DRIFT_CORE_DISABLED", "1")
    assert AppConfig().core_client() is None



# ---------------------------------------------------------------------------
# Correcciones posteriores a la auditoría
# ---------------------------------------------------------------------------


def _juez_responde(prompt: str, _modelo: str, _vistas: int) -> str:
    a = prompt.split("### Respuesta A", 1)[1].split("### Respuesta B", 1)[0]
    return json.dumps({"veredicto": "A" if "Canberra" in a else "B", "motivo": "capital correcta"})


def _comparar_con_juez(tmp_path: Path, calibrado: bool):  # type: ignore[no-untyped-def]
    from model_drift.comparison.service import compare_configured
    from model_drift.judge import Judge, JudgeConfig

    suite = _suite(tmp_path, [{"id": "cap-01", "provenance": "capturado", "prompt": "Capital de Australia",
                               "baseline_output": "La capital es Canberra."}])
    broker = _broker()
    broker.add_model("ollama/local/juez:1b")
    broker.respond_fixed(VIEJO.key, "La capital es Canberra.")
    broker.respond_fixed(NUEVO.key, "La capital es Sídney.")
    broker.respond("ollama/local/juez:1b", _juez_responde)
    db_path = tmp_path / "a.sqlite"
    config = AppConfig(database=str(db_path), judge_model="ollama/local/juez:1b")
    with Database(db_path) as db:
        base = _tirada(broker, suite, db, VIEJO, reps=5)
        cand = _tirada(broker, suite, db, NUEVO, reps=5)
        if calibrado:
            identidad = Judge(broker.client(), JudgeConfig(model=config.model_reference(config.judge_model)))
            db.insert("judge_metrics", {"run_id": "calib-x", "judge_instrument": identidad.instrument().identity,
                                        "calibrated": True})
    informe = compare_configured(base.results[VIEJO.key], cand.results[NUEVO.key], config=config,
                                 suite=load_suite(suite), client_factory=broker.client)
    with Database(db_path) as db:
        juicios = db.query("SELECT verdict FROM judgement")
    return next(o for o in informe.outcomes if o.metric == "output_match"), juicios


def test_h22_el_juez_calibrado_da_direccion_al_cambio(tmp_path: Path) -> None:
    om, juicios = _comparar_con_juez(tmp_path, calibrado=True)
    assert [j["verdict"] for j in juicios] == ["A_mejor"], "el juicio queda guardado"
    assert om.change_direction is ChangeDirection.regresion
    assert om.evidence_kind is not None and om.evidence_kind.value == "juez_calibrado"


def test_h22_el_juez_sin_calibrar_opina_pero_no_da_direccion(tmp_path: Path) -> None:
    om, juicios = _comparar_con_juez(tmp_path, calibrado=False)
    assert len(juicios) == 1
    assert om.change_direction is ChangeDirection.sin_direccion
    assert any("juez sin calibrar" in nota for nota in om.notes)


class _BrokerLento(FakeBroker):
    """La tarea nunca termina: solo la cancelación la saca del sondeo."""

    def handler(self, request: httpx.Request) -> httpx.Response:
        ruta = request.url.path
        if request.method == "DELETE":
            self.requests.append({"DELETE": ruta})
            return httpx.Response(200, json={"status": "cancelled"})
        if request.method == "GET" and ruta.startswith("/api/v1/tasks/") and ruta.count("/") == 4:
            return httpx.Response(200, json={"task_id": ruta.rsplit("/", 1)[1], "kind": "inference",
                                             "status": "running", "progress": {"phase": "running"}})
        return super().handler(request)


def test_h17_cancelar_no_espera_a_que_termine_la_invocacion() -> None:
    broker = _BrokerLento()
    broker.add_model(VIEJO.key)
    broker.respond_fixed(VIEJO.key, "ok")
    pedido = {"n": 0}

    def cancelar() -> bool:
        pedido["n"] += 1
        return pedido["n"] > 2

    salida = broker.client().invoke(prompt="hola", target=VIEJO, should_cancel=cancelar)
    assert not salida.ok and salida.error_code == "CANCELLED"
    assert any("DELETE" in r for r in broker.requests), "la tarea se cancela también en el Broker"


def test_b6_el_conjunto_de_metricas_invalido_dice_que_sobra(tmp_path: Path, monkeypatch) -> None:
    from model_drift.external_treatments import ExternalTreatmentError, load_external_treatments
    from tests import test_external_treatments as externos

    monkeypatch.setitem(externos.METRICS, "k", 0.5)
    plan = externos._plan(tmp_path)
    with pytest.raises(ExternalTreatmentError, match="sobran: k"):
        load_external_treatments(plan)


def test_h26_comparar_rechaza_una_tirada_en_curso(tmp_path: Path) -> None:
    with Database(tmp_path / "a.sqlite") as db:
        db.insert("run", {"run_id": "run-x", "created_at": "2099-01-01T00:00:00+00:00", "suite_id": "s",
                          "suite_hash": "h", "label": "", "manifest_json": "{}", "status": "running"})
        with pytest.raises(ValueError, match="sigue en curso"):
            _load_run(db, "run-x")


def test_h03_una_tirada_abandonada_se_marca_interrumpida(tmp_path: Path) -> None:
    with Database(tmp_path / "a.sqlite") as db:
        db.insert("run", {"run_id": "run-vieja", "created_at": "2000-01-01T00:00:00+00:00", "suite_id": "s",
                          "suite_hash": "h", "label": "", "manifest_json": "{}", "status": "running"})
        assert db.mark_stale_runs() == 1
        assert db.query_one("SELECT status FROM run")["status"] == "interrupted"


def test_h03_lo_medido_se_guarda_mientras_la_tirada_avanza(tmp_path: Path) -> None:
    """Cada invocación se escribe al volver: a mitad de tirada ya está en la base."""
    suite = _suite_json(tmp_path)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    vistas: list[int] = []
    with Database(tmp_path / "a.sqlite") as db:
        runner = Runner(broker.client(), load_suite(suite), db=db, config=RunConfig(repetitions=5))
        runner.run([VIEJO], on_progress=lambda _p: vistas.append(
            db.query("SELECT COUNT(*) AS n FROM invocation")[0]["n"]))
    assert vistas[0] == 1 and vistas[-1] == 30


def test_e1_una_tirada_cancelada_se_reanuda_sin_repetir_lo_medido(tmp_path: Path) -> None:
    suite = _suite_json(tmp_path)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    with Database(tmp_path / "a.sqlite") as db:
        llamadas = {"n": 0}

        def cancelar() -> bool:
            llamadas["n"] += 1
            return llamadas["n"] > 12  # se corta en el tercer caso

        primera = Runner(broker.client(), load_suite(suite), db=db, config=RunConfig(repetitions=5)).run(
            [VIEJO], should_cancel=cancelar)
        assert primera.status == "aborted"
        enviadas_antes = len(broker.requests)
        segunda = Runner(broker.client(), load_suite(suite), db=db, config=RunConfig(repetitions=5)).run(
            [VIEJO], resume_run_id=primera.run_id)
        casos = db.query("SELECT COUNT(DISTINCT case_id) AS n FROM case_result WHERE run_id = ?", (primera.run_id,))
        invocaciones = db.query("SELECT COUNT(*) AS n FROM invocation WHERE run_id = ?", (primera.run_id,))
    assert segunda.run_id == primera.run_id and segunda.status == "completed"
    assert casos[0]["n"] == 6 and invocaciones[0]["n"] == 30
    # Los dos casos completos no se repiten; el que quedó a medias se mide entero otra vez.
    assert len(broker.requests) - enviadas_antes == 20


def test_e1_no_se_reanuda_si_cambian_los_parametros(tmp_path: Path) -> None:
    suite = _suite_json(tmp_path)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    with Database(tmp_path / "a.sqlite") as db:
        primera = Runner(broker.client(), load_suite(suite), db=db, config=RunConfig(repetitions=5)).run(
            [VIEJO], should_cancel=lambda: True)
        with pytest.raises(ValueError, match="repeticiones o parámetros"):
            Runner(broker.client(), load_suite(suite), db=db, config=RunConfig(repetitions=6)).run(
                [VIEJO], resume_run_id=primera.run_id)


def test_h18_el_resumen_dice_que_casos_dejaron_de_responder_y_por_que_hay_indeterminados(tmp_path: Path) -> None:
    from model_drift.report import render_text_summary

    casos = [{"id": f"json-{i}", "prompt": f"Total {i} en JSON", "assertions": [{"type": "json_valid"}]}
             for i in range(4)]
    casos.append({"id": "tools-0", "prompt": "Saldo", "required_capabilities": ["function_calling"],
                  "assertions": [{"type": "tool_call", "name": "saldo"}]})
    suite = _suite(tmp_path, casos)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    # json-1 deja de ser JSON solo a veces: cambia, pero con 2 repeticiones no se puede decidir.
    broker.respond(NUEVO.key, lambda prompt, _m, vistas: "prosa" if "Total 1" in prompt and vistas == 5
                   else '{"total": 1}')
    with Database(tmp_path / "a.sqlite") as db:
        base = _tirada(broker, suite, db, VIEJO, reps=5)
        broker.fail_prompts["Total 0 en JSON"] = "TASK_TIMEOUT"
        cand = _tirada(broker, suite, db, NUEVO, reps=2)
    texto = render_text_summary(compare_runs(base.results[VIEJO.key], cand.results[NUEVO.key],
                                             suite=load_suite(suite), policy=RegressionPolicy.from_mapping(POLITICA)))
    assert "DEJARON DE RESPONDER" in texto and "json-0" in texto
    assert "Casos indeterminados y por qué" in texto
    assert "no cuentan como indeterminados" in texto and "tools-0" in texto
    assert "Bloqueado" in texto


def test_h01_la_relacion_de_un_caso_que_no_responde_es_fallo_nuevo(tmp_path: Path) -> None:
    suite, relaciones = _suite_metamorfica(tmp_path)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, "968")
    broker.respond_fixed(NUEVO.key, "968")
    with Database(tmp_path / "a.sqlite") as db:
        base = _tirada(broker, suite, db, VIEJO, reps=5, relaciones=relaciones)
        broker.fail_prompts["Total de 800 + 21 %?"] = "TASK_TIMEOUT"
        cand = _tirada(broker, suite, db, NUEVO, reps=5, relaciones=relaciones)
    informe = compare_runs(base.results[VIEJO.key], cand.results[NUEVO.key], suite=load_suite(suite))
    mr = next(o for o in informe.outcomes if o.metric == "mr:mr-distractor")
    assert mr.change_status is ChangeStatus.fallo_nuevo
    assert informe.n_indeterminate == 0 and informe.verdict.verdict is RunVerdict.blocked


# ---------------------------------------------------------------------------
# Revisión independiente de las correcciones (19-nov): R-1 … R-8
# ---------------------------------------------------------------------------


class _BrokerQueTarda(FakeBroker):
    """Las tareas quedan «running» mientras `soltar` sea falso: la cancelación llega en la espera."""

    soltar: bool = True

    def handler(self, request: httpx.Request) -> httpx.Response:
        ruta = request.url.path
        if request.method == "DELETE":
            return httpx.Response(200, json={"status": "cancelled"})
        if (not self.soltar and request.method == "GET" and ruta.startswith("/api/v1/tasks/")
                and ruta.count("/") == 4):
            return httpx.Response(200, json={"task_id": ruta.rsplit("/", 1)[1], "kind": "inference",
                                             "status": "running", "progress": {"phase": "running"}})
        return super().handler(request)


def test_r1_cancelar_durante_la_espera_no_es_un_fallo_del_modelo(tmp_path: Path) -> None:
    suite = _suite_json(tmp_path)
    broker = _BrokerQueTarda()
    broker.add_model(VIEJO.key)
    broker.add_model(NUEVO.key)
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    broker.respond_fixed(NUEVO.key, '{"total": 1}')
    with Database(tmp_path / "a.sqlite") as db:
        base = _tirada(broker, suite, db, VIEJO, reps=5)
        llamadas = {"n": 0}

        def cancelar() -> bool:  # tras 7 invocaciones el Broker deja de soltar y se cancela esperando
            llamadas["n"] += 1
            if llamadas["n"] > 7:
                broker.soltar = False
            return llamadas["n"] > 9
        cand = Runner(broker.client(), load_suite(suite), db=db, config=RunConfig(repetitions=5)).run(
            [NUEVO], should_cancel=cancelar)
        _, res = _load_run(db, cand.run_id)
    assert cand.status == "aborted" and cand.failed_invocations == 0, (cand.status, cand.errors)
    informe = compare_runs(base.results[VIEJO.key], res[NUEVO.key], suite=load_suite(suite),
                           policy=RegressionPolicy.from_mapping(POLITICA))
    assert informe.verdict.verdict is not RunVerdict.blocked, informe.verdict.summary()


def test_r2_reanudar_pide_permiso_a_core_y_no_reabre_el_recibo(tmp_path: Path) -> None:
    from tests.test_ai_os_core import FakeCore

    suite = _suite_json(tmp_path)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    core = FakeCore()
    with Database(tmp_path / "a.sqlite") as db:
        primera = Runner(broker.client(), load_suite(suite), db=db, config=RunConfig(repetitions=5),
                         core=core.client()).run([VIEJO], should_cancel=lambda: True)
        antes = len(core.calls)
        Runner(broker.client(), load_suite(suite), db=db, config=RunConfig(repetitions=5),
               core=core.client()).run([VIEJO], resume_run_id=primera.run_id)
    nuevas = core.calls[antes:]
    assert nuevas[0][0] == "/api/v1/policies/evaluate"
    recibos = [cuerpo["status"] for ruta, cuerpo in nuevas if ruta == "/api/v1/operations/receipts"]
    assert recibos == ["succeeded"], recibos


def test_r4_sin_casos_medibles_no_hay_veredicto(tmp_path: Path) -> None:
    suite = _suite(tmp_path, [{"id": f"t{i}", "prompt": f"Saldo {i}", "required_capabilities": ["function_calling"],
                               "assertions": [{"type": "tool_call", "name": "saldo"}]} for i in range(3)])
    broker = _broker()
    with Database(tmp_path / "a.sqlite") as db:
        base = _tirada(broker, suite, db, VIEJO, reps=5)
        cand = _tirada(broker, suite, db, NUEVO, reps=5)
    informe = compare_runs(base.results[VIEJO.key], cand.results[NUEVO.key], suite=load_suite(suite))
    assert informe.verdict.verdict is RunVerdict.indeterminado
    assert any("ningún caso es medible" in r for r in informe.verdict.reasons)


def test_r5_una_tirada_anterior_a_050_se_avisa_y_no_certifica(tmp_path: Path) -> None:
    from model_drift.ai_os_core import CoreClient  # noqa: F401 - documenta el módulo implicado
    from tests.test_ai_os_core import FakeCore

    suite = _suite_json(tmp_path)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, '{"total": 1}')
    with Database(tmp_path / "a.sqlite") as db:
        base = _tirada(broker, suite, db, VIEJO, reps=5)
        cand = _tirada(broker, suite, db, VIEJO, reps=5)
        for instrumento in base.manifest.instruments:
            if instrumento.id == "model_drift":
                instrumento.version = "0.4.7"
        # La tirada «vieja» no tiene execution_success_rate en la base: no debe certificar.
        db.execute("DELETE FROM case_result WHERE run_id = ? AND metric = 'execution_success_rate'", (base.run_id,))
        db.execute("DELETE FROM case_result WHERE run_id = ?", (cand.run_id,))
        core = FakeCore()
        core.client().publish_certifications(db, "audit", load_suite(suite).hash(), [VIEJO.key])
    informe = compare_runs(base.results[VIEJO.key], cand.results[VIEJO.key], suite=load_suite(suite))
    assert any("anterior a Model_Drift 0.5.0" in nota for nota in informe.notes)
    assert not [c for c in core.calls if c[0] == "/api/v1/certifications"]


def test_r7_reanudar_completa_un_caso_a_medias_aunque_tenga_un_no_aplica(tmp_path: Path) -> None:
    suite, relaciones = _suite_metamorfica(tmp_path)
    broker = _broker()
    broker.respond_fixed(VIEJO.key, "968")
    with Database(tmp_path / "a.sqlite") as db:
        llamadas = {"n": 0}

        def cancelar() -> bool:
            llamadas["n"] += 1
            return llamadas["n"] > 4
        primera = Runner(broker.client(), load_suite(suite), db=db, config=RunConfig(repetitions=5),
                         relations={}).run([VIEJO], should_cancel=cancelar)
        # Sin relaciones cargadas el `mr:` queda «no aplica» y el caso está a medias (2 repeticiones).
        segunda = Runner(broker.client(), load_suite(suite), db=db, config=RunConfig(repetitions=5),
                         relations={}).run([VIEJO], resume_run_id=primera.run_id)
        reps = db.query_one("SELECT repetitions FROM case_result WHERE run_id = ? AND metric = ?",
                            (primera.run_id, "execution_success_rate"))["repetitions"]
        notas = segunda.manifest.notes
    assert segunda.status == "completed" and reps == 5
    assert sum("reanudada" in n for n in notas) == 1 and not any("interrumpida" in n for n in notas)
    assert relaciones  # las relaciones existen, pero esta tirada no las cargó


def test_r8_system1_compacta_la_entrada_y_avisa_si_no_aporta(tmp_path: Path) -> None:
    from model_drift.cases import Case
    from model_drift.system1 import _payload
    from model_drift.system1_contracts import SemanticAssessment, System1Config

    caso = Case(id="c", messages=[{"role": "user", "content": "hola"}])
    carga = _payload(caso, "a", "b", SemanticAssessment(case_id="c"), System1Config(enabled=True))
    assert "context" not in carga["input"] and "deterministic_checks" not in carga["input"]
    assert carga["input"]["baseline_output"] == "a"
