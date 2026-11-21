import sys, importlib.util, tempfile, yaml
from pathlib import Path
sys.path.insert(0, ".")
spec = importlib.util.spec_from_file_location("aud", "docs/auditoria 20261118/pruebas/test_auditoria_20261118.py")
aud = importlib.util.module_from_spec(spec); spec.loader.exec_module(aud)
from model_drift.cases import load_suite
from model_drift.comparison import compare_runs
from model_drift.db import Database
from model_drift.policy import RegressionPolicy
from model_drift.cli import main as cli_main

def t05():
    tmp = Path(tempfile.mkdtemp()); suite = aud._suite_json(tmp)
    b = aud._BrokerIntermitente(); b.add_model(aud.VIEJO.key); b.add_model(aud.NUEVO.key)
    b.respond_fixed(aud.VIEJO.key, '{"total": 1}'); b.respond_fixed(aud.NUEVO.key, '{"total": 1}')
    with Database(tmp/"a.sqlite") as db:
        base = aud._tirada(b, suite, db, aud.VIEJO); cand = aud._tirada(b, suite, db, aud.NUEVO)
    inf = compare_runs(base.results[aud.VIEJO.key], cand.results[aud.NUEVO.key], suite=load_suite(suite), policy=RegressionPolicy.from_mapping(aud.POLITICA))
    print("T05 veredicto", inf.verdict.verdict.value, inf.verdict.summary())
    for o in inf.outcomes:
        if o.case_id=="json-0": print("  ", o.metric, o.change_status.value, o.change_direction.value, o.baseline_score, o.candidate_score, o.notes[:1])
    co = cand.results[aud.NUEVO.key].outcomes[("json-0","pass_rate")]
    print("  cand pass_rate json-0 reps", co.repetitions, "failed", co.failed_repetitions, "score", co.case_score)

def t05b():
    # candidato falla TODAS las repeticiones de 3 casos de 6
    tmp = Path(tempfile.mkdtemp()); suite = aud._suite_json(tmp)
    b = aud._broker(); b.respond_fixed(aud.VIEJO.key, '{"total": 1}'); b.respond_fixed(aud.NUEVO.key, '{"total": 1}')
    with Database(tmp/"a.sqlite") as db:
        base = aud._tirada(b, suite, db, aud.VIEJO)
        for i in range(3): b.fail_prompts[f"Devuelve el total {i} en JSON."] = "PROVIDER_TIMEOUT"
        cand = aud._tirada(b, suite, db, aud.NUEVO)
    inf = compare_runs(base.results[aud.VIEJO.key], cand.results[aud.NUEVO.key], suite=load_suite(suite), policy=RegressionPolicy.from_mapping(aud.POLITICA))
    print("T05b (3/6 casos fallan 5/5) veredicto", inf.verdict.verdict.value, "|", inf.verdict.summary(), "| status cand", cand.status)
    for o in inf.outcomes:
        if o.case_id=="json-0": print("  ", o.metric, o.change_status.value, o.change_direction.value, o.notes[:1])

def t08():
    tmp = Path(tempfile.mkdtemp()); suite = aud._suite_json(tmp)
    b = aud._broker(); b.respond_fixed(aud.VIEJO.key, '{"total": 1}'); b.respond_fixed(aud.NUEVO.key, "no es json")
    dbp = tmp/"a.sqlite"
    with Database(dbp) as db:
        base = aud._tirada(b, suite, db, aud.VIEJO); cand = aud._tirada(b, suite, db, aud.NUEVO)
    pol = tmp/"pol.yaml"; pol.write_text(yaml.safe_dump(aud.POLITICA)); cfg = tmp/"cfg.yaml"; cfg.write_text(yaml.safe_dump({"database": str(dbp)}))
    print("T08 sin --suite ->", cli_main(["--config", str(cfg), "comparar", base.run_id, cand.run_id, "--politica", str(pol)]))

def t14():
    tmp = Path(tempfile.mkdtemp()); suite = aud._suite_json(tmp)
    b = aud._broker(); b.respond_fixed(aud.VIEJO.key, '{"total": 1}'); b.respond_fixed(aud.NUEVO.key, '{"total": 1}')
    from model_drift.runner import Runner, RunConfig
    from model_drift.cli import _load_run
    with Database(tmp/"a.sqlite") as db:
        base = aud._tirada(b, suite, db, aud.VIEJO)
        n={"n":0}
        def c(): n["n"]+=1; return n["n"]>7
        cand = Runner(b.client(), load_suite(suite), db=db, config=RunConfig(repetitions=5)).run([aud.NUEVO], should_cancel=c)
        _, rc = _load_run(db, cand.run_id)
    inf = compare_runs(base.results[aud.VIEJO.key], rc[aud.NUEVO.key], suite=load_suite(suite), policy=RegressionPolicy.from_mapping(aud.POLITICA))
    print("T14 veredicto", inf.verdict.verdict.value, "|", inf.verdict.summary(), "| indet", inf.n_indeterminate, "/", inf.n_cases, "| notas", inf.notes)

for f in (t05, t05b, t08, t14): f()
