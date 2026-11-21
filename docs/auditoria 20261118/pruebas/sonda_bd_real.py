"""Sonda de SOLO LECTURA sobre una COPIA de state/model_drift.sqlite.

Uso: .venv/Scripts/python "docs/auditoria 20261118/pruebas/sonda_bd_real.py" <copia.sqlite>
Lista las tiradas reales, los casos sin ninguna salida y, para cada par
comparable, si los casos `fallo_nuevo` salen como «mejora» en alguna métrica.
"""
import itertools, json, sys
sys.path.insert(0, ".")
from model_drift.db import Database
from model_drift.cli import _load_run
from model_drift.cases import load_suite
from model_drift.comparison import compare_runs
from model_drift.policy import RegressionPolicy

db = Database(sys.argv[1])
runs = db.query("select run_id, status, suite_id, manifest_json from run order by created_at")
for r in runs:
    m = json.loads(r["manifest_json"])
    fallos = db.query("select model_key, case_id, sum(ok=1 and output_text<>'') okn from invocation "
                      "where run_id=? group by 1,2 having okn=0", (r["run_id"],))
    print(r["run_id"], r["status"], "reps", m.get("repetitions"), "modelos", len(m["models"]),
          "casos sin ninguna salida:", len(fallos))
pol = RegressionPolicy.from_file("politica-ejemplo.yaml")
ok = [r["run_id"] for r in runs if r["status"] != "failed"]
cargados = {rid: _load_run(db, rid)[1] for rid in ok}
for a, b in itertools.permutations(ok, 2):
    for ma, ra in cargados[a].items():
        for mb, rb in cargados[b].items():
            if ra.manifest.suite_hash != rb.manifest.suite_hash:
                continue
            inf = compare_runs(ra, rb, suite=load_suite(ra.manifest.suite_path), policy=pol)
            fn = sorted({o.case_id for o in inf.outcomes if o.change_status.value == "fallo_nuevo"})
            mej = [(o.case_id, o.metric) for o in inf.outcomes
                   if o.change_status.value == "fallo_nuevo" and o.change_direction.value == "mejora"]
            if fn:
                print(f"{a[-6:]}:{ma.split('/')[-1]} -> {b[-6:]}:{mb.split('/')[-1]} "
                      f"veredicto={inf.verdict.verdict.value} casos fallo_nuevo={len(fn)} "
                      f"métricas 'mejora' en esos casos={len(mej)} ej={mej[:3]}")
