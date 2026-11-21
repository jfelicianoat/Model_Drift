"""Invocación de un caso: qué prompt recibe el modelo y qué se le da al oráculo."""
from __future__ import annotations

from model_drift.broker_client import InvocationOutcome
from model_drift.broker_contracts import ModelReference
from model_drift.cases import Case
from model_drift.oracles import EvaluationInput, ToolCall
from model_drift.runner.base import RunnerBase

_ROLES = {"user": "Usuario", "assistant": "Asistente"}


def prompt_del_caso(case: Case, pregunta: str | None = None) -> str:
    """El texto que llega al modelo: documentos, conversación previa y la última pregunta.

    El Broker recibe un único prompt (`single` no reescribe nada), así que lo que el
    caso declara delante del modelo —documentos de contexto y turnos anteriores— se
    escribe aquí. Sin esto un caso multiturno se medía como una pregunta suelta.
    Un caso de un solo mensaje y sin documentos se envía exactamente igual que antes.
    """
    pregunta = case.user_prompt if pregunta is None else pregunta
    partes: list[str] = []
    if case.context.documents:
        documentos = "\n\n".join(f"[{indice}] {texto}" for indice, texto in enumerate(case.context.documents, 1))
        partes.append(f"Documentos de contexto:\n{documentos}")
    turnos = [mensaje for mensaje in case.messages if mensaje.role != "system"]
    previos = turnos[:-1] if turnos and turnos[-1].role == "user" else turnos
    if previos:
        conversacion = "\n".join(f"{_ROLES[mensaje.role]}: {mensaje.content}" for mensaje in previos)
        partes.append(f"Conversación previa:\n{conversacion}")
    if not partes:
        return pregunta
    partes.append(f"Usuario: {pregunta}" if previos else pregunta)
    return "\n\n".join(partes)


class InvocacionMixin(RunnerBase):
    """Cómo se pide una respuesta al Broker y qué se le da al oráculo."""

    def _invoke_case(
        self,
        case: Case,
        model: ModelReference,
        group: str,
        *,
        prompt: str | None = None,
    ) -> InvocationOutcome:
        return self.client.invoke(
            prompt=prompt_del_caso(case, prompt),
            target=model,
            system=case.system_prompt,
            params={**self.config.params(), **case.params.model_dump(exclude_none=True)},
            group=group,
            timeout_seconds=self.config.timeout_seconds,
            should_cancel=self._should_cancel,
        )

    @staticmethod
    def _evaluation_input(case: Case, outcome: InvocationOutcome) -> EvaluationInput:
        return EvaluationInput(
            text=outcome.text,
            tool_calls=[
                ToolCall(name=str(item.get("name", "")), arguments=dict(item.get("arguments") or {}))
                for item in outcome.tool_calls
            ],
            sources=list(case.context.sources),
            produced_output=outcome.produced_output,
        )
