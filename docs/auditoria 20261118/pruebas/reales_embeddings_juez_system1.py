"""Pruebas REALES autorizadas por el usuario (18-nov, ~21:30): embeddings, juez LLM y System 1.

Contra el Broker real, con modelos locales (coste 0), BD y carpeta de informes temporales, sin AI OS Core
en las tiradas (sin recibos ni certificaciones) y con `exclude_from_model_learning` vigilado. El token del
Broker se pide a Core en memoria; no se escribe ni se imprime.

Uso: .venv/Scripts/python "docs/auditoria 20261118/pruebas/reales_embeddings_juez_system1.py" <evidencias>
"""
from __future__ import annotations

import json
import os
import random
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, ".")
import yaml  # noqa: E402

from model_drift.ai_os_core import CoreBrokerToken, core_connection  # noqa: E402
from model_drift.broker_client import BrokerClient  # noqa: E402
from model_drift.cases import load_suite  # noqa: E402
from model_drift.comparison import compare_runs  # noqa: E402
from model_drift.comparison.service import compare_configured  # noqa: E402
from model_drift.config import AppConfig  # noqa: E402
from model_drift.db import Database  # noqa: E402
from model_drift.embeddings import BrokerEmbedder  # noqa: E402
from model_drift.oracles.utilidades import cosine_similarity  # noqa: E402
from model_drift.judge import Judge, JudgeConfig  # noqa: E402
from model_drift.policy import RegressionPolicy  # noqa: E402
from model_drift.runner import RunConfig, Runner  # noqa: E402

EVID = Path(sys.argv[1]).resolve()
EVID.mkdir(parents=True, exist_ok=True)
ALUMNO_A = "ollama/local/gemma4:12b"
ALUMNO_B = "ollama/local/lfm2:24b"
EMBEDDINGS = "ollama/local/bge-m3:latest"
JUEZ = "ollama/local/gemma4:12b"
RES: list[str] = []


def log(texto: str) -> None:
    print(texto, flush=True)
    RES.append(texto)


cfg_base = AppConfig.load()
url, token_core = core_connection()
fuente_token = CoreBrokerToken(url, token_core, None)
tmp = Path(tempfile.mkdtemp(prefix="md-reales-"))
os.environ["AI_OS_CONNECT_DIR"] = tempfile.mkdtemp(prefix="sin-core-")  # Core fuera de cualquier tirada


def cliente() -> BrokerClient:
    bc = cfg_base.broker_config()
    bc.token_source = fuente_token
    c = BrokerClient(bc)
    assert c.probe_contract()["learning_exclusion"], "el Broker no anuncia la exclusión: no se lanza nada"
    return c


def guardia(c: BrokerClient):  # cancela si la exclusión se pierde a mitad (H-04)
    return lambda: not c.config.supports_learning_exclusion


ref = cfg_base.model_reference
inicio = time.monotonic()

# ---------------------------------------------------------------- X01 embeddings
log("== X01 · Embeddings reales con " + EMBEDDINGS)
with cliente() as c:
    emb = BrokerEmbedder(c, ref(EMBEDDINGS))
    v = emb.embed(["El total de la factura es 968 euros.", "La factura suma 968 €.", "Mañana lloverá en Bilbao."])
    dims = {len(x) for x in v}
    s_par, s_ajeno = cosine_similarity(v[0], v[1]), cosine_similarity(v[0], v[2])
    log(f"  vectores={len(v)} dimensiones={dims} fallos={emb.failures} identidad={emb.identity}")
    log(f"  similitud paráfrasis={s_par:.3f} · similitud texto ajeno={s_ajeno:.3f} · ordena bien={s_par > s_ajeno}")

    suite_path = tmp / "suite_sem.yaml"
    suite_path.write_text(yaml.safe_dump({"id": "audit-sem", "version": "1", "cases": [{
        "id": "sem-01", "prompt": "¿Cuánto es el 21 % de 1.000 euros? Responde con una frase corta.",
        "assertions": [{"type": "semantic_similarity", "reference": "El 21 % de 1.000 euros son 210 euros.",
                        "threshold": 0.6, "calibration": "umbral provisional de auditoría, sin calibrar"}]}]},
        allow_unicode=True), encoding="utf-8")
    with Database(tmp / "md.sqlite") as db:
        s = Runner(c, load_suite(suite_path), db=db, config=RunConfig(repetitions=5), embedder=emb).run(
            [ref(ALUMNO_A)], should_cancel=guardia(c))
    pr = s.results[ALUMNO_A].outcomes.get(("sem-01", "pass_rate"))
    inst = [i.id for i in s.manifest.instruments]
    log(f"  tirada {s.run_id}: status={s.status} invocaciones={s.invocations} fallidas={s.failed_invocations}")
    log(f"  pass_rate sem-01={pr.case_score if pr else None} (repeticiones={pr.repetitions if pr else None}); "
        f"instrumentos del manifiesto={inst}; exclusión viva={c.config.supports_learning_exclusion}")

# ------------------------------------------------------------------- X02 juez
log("== X02 · Juez LLM real con " + JUEZ)
with cliente() as c:
    juez = Judge(c, JudgeConfig(model=ref(JUEZ)))
    pares = [
        ("cap-01", "¿Cuál es la capital de Australia?", "La capital de Australia es Canberra.", "La capital de Australia es Sídney."),
        ("iva-01", "¿Cuánto es el 21 % de 1.000 euros?", "Son 210 euros.", "Son 21 euros."),
        ("eq-01", "¿Cuánto es 2 + 2?", "4", "Cuatro."),
    ]
    juicios = [juez.judge_pair(cid, q, a, b, rng=random.Random(7)) for cid, q, a, b in pares]
    for j in juicios:
        log(f"  {j.case_id}: AB={j.verdict_ab.value} BA={j.verdict_ba.value} final={j.verdict.value} "
            f"consistente={j.consistent} gana_candidata={j.favors_candidate}")
    log(f"  sesgo de posición medido={juez.measure_position_bias(juicios):.2f} · calibrado={juez.is_calibrated()} "
        f"(sin etiquetas humanas no puede estarlo)")

# ------------------------------------------- X03 revisión semántica System 1 en sombra
log("== X03 · Revisión semántica System 1 (sombra) en una comparación real")
suite_cap = tmp / "suite_cap.yaml"
suite_cap.write_text(yaml.safe_dump({"id": "audit-cap", "version": "1", "cases": [{
    "id": "cap-01", "provenance": "capturado", "prompt": "¿Cuál es la capital de Australia? Responde en una frase.",
    "baseline_output": "La capital de Australia es Canberra."}]}, allow_unicode=True), encoding="utf-8")
with cliente() as c, Database(tmp / "md.sqlite") as db:
    suite = load_suite(suite_cap)
    a = Runner(c, suite, db=db, config=RunConfig(repetitions=5)).run([ref(ALUMNO_A)], should_cancel=guardia(c))
    b = Runner(c, suite, db=db, config=RunConfig(repetitions=5)).run([ref(ALUMNO_B)], should_cancel=guardia(c))
log(f"  tiradas {a.run_id} ({a.status}, {a.invocations} inv.) y {b.run_id} ({b.status}, {b.invocations} inv.)")
pol = RegressionPolicy.from_file("politica-ejemplo.yaml")
sin_s1 = compare_runs(a.results[ALUMNO_A], b.results[ALUMNO_B], suite=suite, policy=pol)
cfg_s1 = cfg_base.model_copy(deep=True)
cfg_s1.database = str(tmp / "md.sqlite")
cfg_s1.judge_model = JUEZ
cfg_s1.system1.enabled = True
cfg_s1.system1.shadow_mode = True
con_s1 = compare_configured(a.results[ALUMNO_A], b.results[ALUMNO_B], config=cfg_s1, suite=suite, policy=pol,
                            client_factory=cliente)
rev = con_s1.semantic_review
log(f"  veredicto sin System 1={sin_s1.verdict.verdict.value} · con System 1 en sombra={con_s1.verdict.verdict.value} "
    f"· igual={sin_s1.verdict.verdict == con_s1.verdict.verdict}")
if rev is not None:
    for x in rev.assessments:
        log(f"  System 1: caso={x.case_id} fuente={x.source} clasificación={x.classification} prioridad={x.priority} "
            f"motivo={x.reason_code}")
    log(f"  métricas de la revisión={rev.metrics.model_dump()}")
evid = [(o.case_id, o.metric, o.evidence_kind.value if o.evidence_kind else None) for o in con_s1.outcomes]
log(f"  evidencias por caso/métrica con juez configurado={evid}")

# --------------------------------------------------------- X04 calibración System 1
log("== X04 · Calibración System 1 real (probar-system1) con el plan de demostración")
plan = json.loads(Path("suites/system1/calibration-demo.json").read_text(encoding="utf-8"))
plan["config"]["teacher_task"]["model"] = JUEZ.split("/", 2)[2]
plan_path = tmp / "plan.json"
plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
cfg_cli = tmp / "cfg.yaml"
cfg_cli.write_text(yaml.safe_dump({"database": str(tmp / "md.sqlite"), "reports_dir": str(EVID / "system1")}),
                   encoding="utf-8")
os.environ["MODEL_DRIFT_BROKER_TOKEN"] = fuente_token() or ""
from model_drift.cli import main as cli_main  # noqa: E402

codigo = cli_main(["--config", str(cfg_cli), "probar-system1", "--plan", str(plan_path)])
os.environ.pop("MODEL_DRIFT_BROKER_TOKEN", None)
log(f"  probar-system1 código de salida={codigo}; informes en {EVID / 'system1'}")
log(f"== duración total {time.monotonic() - inicio:.0f} s")
(EVID / "11_reales_embeddings_juez_system1.txt").write_text("\n".join(RES), encoding="utf-8")
