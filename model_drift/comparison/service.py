"""Aplicar la configuración de la app y conservar la auditoría de comparación."""
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

from model_drift.broker_client import BrokerClient
from model_drift.cases import Suite
from model_drift.comparison.comparador import compare_runs
from model_drift.comparison.resultados import ComparisonReport, RunResults
from model_drift.config import AppConfig
from model_drift.db import Database
from model_drift.domain import METRIC_OUTPUT_MATCH, ChangeStatus
from model_drift.judge import (
    Judge,
    JudgeConfig,
    direccion_del_juicio,
    guardar_juicio,
    juez_calibrado,
)
from model_drift.policy import RegressionPolicy
from model_drift.runner.invocacion import prompt_del_caso


def compare_configured(
    baseline: RunResults, candidate: RunResults, *, config: AppConfig,
    suite: Suite | None = None, policy: RegressionPolicy | None = None,
    client_factory: Callable[[], BrokerClient] | None = None,
) -> ComparisonReport:
    usa_juez = bool(config.judge_model) and suite is not None
    if not config.system1.enabled and not usa_juez:
        return compare_runs(baseline, candidate, suite=suite, policy=policy)
    factory = client_factory or (lambda: BrokerClient(config.broker_config()))
    with factory() as client:
        judge = (
            Judge(client, JudgeConfig(model=config.model_reference(config.judge_model)))
            if config.judge_model else None
        )
        veredictos: dict[str, str] = {}
        calibrado = False
        if judge is not None and suite is not None:
            veredictos, calibrado = _juzgar_cambios(baseline, candidate, suite, policy, judge, config.database)
        report = compare_runs(baseline, candidate, suite=suite, policy=policy,
                              system1=config.system1, broker=client, judge=judge,
                              judge_calibrated=calibrado, judge_verdicts=veredictos)
    if report.semantic_review is not None:
        with Database(config.database) as db:
            db.insert("comparison_review", {
                "review_id": f"review-{uuid4().hex}",
                "created_at": datetime.now(UTC).isoformat(),
                "baseline_run_id": baseline.run_id,
                "candidate_run_id": candidate.run_id,
                "baseline_model_key": baseline.model_key,
                "candidate_model_key": candidate.model_key,
                "review_json": report.semantic_review.model_dump_json(),
            })
    return report


def _juzgar_cambios(
    baseline: RunResults, candidate: RunResults, suite: Suite, policy: RegressionPolicy | None,
    judge: Judge, database: str,
) -> tuple[dict[str, str], bool]:
    """El juez mira los casos cuya salida cambió de forma significativa (auditoría 18-nov, H-22).

    Juzga los dos órdenes, guarda cada juicio en `judgement` y devuelve la dirección que
    da para la candidata. Esa dirección solo cuenta si el juez está calibrado (última
    fila de `judge_metrics` de este juez y rúbrica); si no, el informe la anota sin más.
    """
    previo = compare_runs(baseline, candidate, suite=suite, policy=policy)
    cambiados = sorted({
        item.case_id for item in previo.outcomes
        if item.metric == METRIC_OUTPUT_MATCH and item.change_status is ChangeStatus.cambio_significativo
    })
    veredictos: dict[str, str] = {}
    with Database(database) as db:
        calibrado = juez_calibrado(db, judge)
        for case_id in cambiados:
            case = suite.case_by_id(case_id)
            texto_base = baseline.sample_output.get(case_id)
            texto_cand = candidate.sample_output.get(case_id)
            if case is None or texto_base is None or texto_cand is None:
                continue
            juicio = judge.judge_pair(case_id, prompt_del_caso(case), texto_base, texto_cand)
            guardar_juicio(db, candidate.run_id, juicio, judge)
            direccion = direccion_del_juicio(juicio)
            if direccion is not None:
                veredictos[case_id] = direccion
    return veredictos, calibrado
