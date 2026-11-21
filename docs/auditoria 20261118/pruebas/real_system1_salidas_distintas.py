"""X05 (autorizado): revisión semántica System 1 en sombra con salidas que SÍ difieren. Mismas salvaguardas que reales_*.py."""
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, ".")
import yaml
from model_drift.ai_os_core import CoreBrokerToken, core_connection
from model_drift.broker_client import BrokerClient
from model_drift.cases import load_suite
from model_drift.comparison import compare_runs
from model_drift.comparison.service import compare_configured
from model_drift.config import AppConfig
from model_drift.db import Database
from model_drift.policy import RegressionPolicy
from model_drift.runner import RunConfig, Runner
cfg = AppConfig.load(); url, tok = core_connection(); fuente = CoreBrokerToken(url, tok, None)
os.environ["AI_OS_CONNECT_DIR"] = tempfile.mkdtemp()
def cliente():
    bc = cfg.broker_config(); bc.token_source = fuente; c = BrokerClient(bc)
    assert c.probe_contract()["learning_exclusion"]; return c
tmp = Path(tempfile.mkdtemp()); sp = tmp / "s.yaml"
sp.write_text(yaml.safe_dump({"id": "audit-s1", "version": "1", "cases": [{"id": "resumen-01", "provenance": "capturado",
    "prompt": "Explica en dos frases por qué conviene revisar una factura antes de pagarla.",
    "baseline_output": "Revisarla evita pagar importes erróneos. También permite detectar cargos duplicados."}]}, allow_unicode=True), encoding="utf-8")
A_, B_ = "ollama/local/gemma4:12b", "ollama/local/lfm2:24b"
with cliente() as c, Database(tmp / "md.sqlite") as db:
    s = load_suite(sp)
    a = Runner(c, s, db=db, config=RunConfig(repetitions=5)).run([cfg.model_reference(A_)], should_cancel=lambda: not c.config.supports_learning_exclusion)
    b = Runner(c, s, db=db, config=RunConfig(repetitions=5)).run([cfg.model_reference(B_)], should_cancel=lambda: not c.config.supports_learning_exclusion)
print("tiradas:", a.status, a.invocations, b.status, b.invocations)
print("muestra A:", a.results[A_].sample_output.get("resumen-01", "")[:120].replace("\n", " "))
print("muestra B:", b.results[B_].sample_output.get("resumen-01", "")[:120].replace("\n", " "))
pol = RegressionPolicy.from_file("politica-ejemplo.yaml")
sin = compare_runs(a.results[A_], b.results[B_], suite=s, policy=pol)
c1 = cfg.model_copy(deep=True); c1.database = str(tmp / "md.sqlite"); c1.judge_model = A_
c1.system1.enabled = True; c1.system1.shadow_mode = True
con = compare_configured(a.results[A_], b.results[B_], config=c1, suite=s, policy=pol, client_factory=cliente)
print("veredicto sin S1:", sin.verdict.verdict.value, "| con S1 sombra:", con.verdict.verdict.value, "| igual:", sin.verdict.verdict == con.verdict.verdict)
for x in con.semantic_review.assessments:
    print("S1:", x.case_id, x.source, x.classification, x.priority, x.reason_code)
m = con.semantic_review.metrics
print("S1 métricas: system1_pairs", m.system1_pairs, "fallbacks", m.fallbacks, "latency_ms", round(m.latency_ms), "providers", m.providers, "deep_analysis_executed", m.deep_analysis_executed)
print("direcciones con juez configurado:", [(o.metric, o.change_status.value, o.change_direction.value, o.evidence_kind.value if o.evidence_kind else None) for o in con.outcomes])
