"""Control negativo MÍNIMO contra el Broker real (auditoría 18-nov).

Dos tiradas idénticas de un modelo local (coste 0) sobre 2 casos × 5 repeticiones,
con `exclude_from_model_learning` y una salvaguarda: si el cliente pierde la
exclusión a mitad (H-04), se cancela antes de la siguiente invocación. Sin AI OS
Core en la tirada (no hay recibos ni certificaciones) y con BD temporal. El token
del Broker se pide a Core en memoria; no se escribe ni se imprime.
"""
import os, sys, tempfile, json
from pathlib import Path
sys.path.insert(0, ".")
import yaml
from model_drift.ai_os_core import CoreBrokerToken, core_connection
from model_drift.broker_client import BrokerClient
from model_drift.cases import load_suite
from model_drift.comparison import compare_runs
from model_drift.config import AppConfig
from model_drift.db import Database
from model_drift.policy import RegressionPolicy
from model_drift.runner import RunConfig, Runner

MODELO = sys.argv[1] if len(sys.argv) > 1 else "ollama/local/gemma4:12b"
tmp = Path(tempfile.mkdtemp(prefix="md-real-"))
IDS = {"brevedad-01", "abstencion-01"}  # sin required_capabilities: el catálogo real no marca json_mode
casos = [c for f in ("formato.yaml", "metamorficos.yaml")
         for c in yaml.safe_load(Path("suites/ejemplo/casos", f).read_text(encoding="utf-8")) if c["id"] in IDS]
(tmp / "suite.yaml").write_text(yaml.safe_dump({"id": "audit-real", "version": "1", "cases": casos},
                                               allow_unicode=True), encoding="utf-8")
suite = load_suite(tmp / "suite.yaml")
cfg = AppConfig.load()
url, token = core_connection()
bc = cfg.broker_config()
bc.token_source = CoreBrokerToken(url, token, None)
ref = cfg.model_reference(MODELO)
salidas = []
with Database(tmp / "md.sqlite") as db:
    for etiqueta in ("A", "B"):
        with BrokerClient(bc) as cliente:
            cap = cliente.probe_contract()
            assert cap["learning_exclusion"], "el Broker no anuncia la exclusión: no se lanza"
            runner = Runner(cliente, suite, db=db, config=RunConfig(repetitions=5, temperature=0.0, seed=1234,
                                                                    timeout_seconds=300, label=etiqueta))
            s = runner.run([ref], should_cancel=lambda c=cliente: not c.config.supports_learning_exclusion)
            print(f"tirada {etiqueta}: {s.run_id} status={s.status} invocaciones={s.invocations} "
                  f"fallidas={s.failed_invocations} coste={s.cost_usd} exclusión_viva={cliente.config.supports_learning_exclusion}")
            print("  reproducibilidad:", s.manifest.reproducibility.declare())
            print("  garantías ausentes:", s.manifest.missing_guarantees)
            salidas.append(s)
inf = compare_runs(salidas[0].results[ref.key], salidas[1].results[ref.key], suite=suite,
                   policy=RegressionPolicy.from_file("politica-ejemplo.yaml"))
print("comparable:", inf.comparability.comparable, "| veredicto:", inf.verdict.verdict.value, "|", inf.verdict.summary())
for o in inf.outcomes:
    print(f"  {o.case_id} {o.metric}: {o.change_status.value}/{o.change_direction.value} base={o.baseline_score} cand={o.candidate_score}")
