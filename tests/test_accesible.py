"""Modo de texto accesible (auditoría 18-nov, H-27): el recorrido entero sin ventana."""
from __future__ import annotations

from pathlib import Path

import yaml

from model_drift import cli
from model_drift.accesible import interactivo
from model_drift.config import AppConfig
from model_drift.db import Database
from tests.broker_fake import FakeBroker

MODELO = "ollama/local/qwen3:6b"


def test_el_modo_accesible_lanza_lista_y_detalla_una_tirada(tmp_path: Path, monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    suite = tmp_path / "suite.yaml"
    suite.write_text(yaml.safe_dump({"id": "acc", "cases": [
        {"id": "c1", "prompt": "hola", "assertions": [{"type": "json_valid"}]}]}), encoding="utf-8")
    config = AppConfig(database=str(tmp_path / "md.sqlite"), repetitions=5, relations_dir=str(tmp_path / "no"),
                       accept_learning_contamination=True)

    def fabricar(_config: AppConfig) -> object:
        broker = FakeBroker()
        broker.add_model(MODELO)
        broker.respond_fixed(MODELO, '{"ok": true}')
        return broker.client()

    monkeypatch.setattr(cli, "_client", fabricar)
    guion = iter(["2", str(suite), MODELO, "", "accesible", "s", "3", "4", "1", "1", "qwen", "9", "0"])

    preguntas: list[str] = []

    def preguntar(pregunta: str) -> str:
        preguntas.append(pregunta)
        return next(guion)

    assert interactivo(config, preguntar) == 0
    salida = capsys.readouterr().out
    assert "Menú principal" in salida and "[completed] · accesible" in salida
    assert any("hasta 5 invocaciones" in p for p in preguntas), "la confirmación dice cuánto se va a gastar"
    assert "Estado: completed" in salida and "Invocaciones: 5" in salida
    assert MODELO in salida and "La opción «9» no existe." in salida and "Hasta luego." in salida


def test_el_modo_accesible_no_lanza_sin_confirmar_y_sobrevive_a_errores(tmp_path: Path, capsys) -> None:
    config = AppConfig(database=str(tmp_path / "md.sqlite"))
    guion = iter(["2", "no-existe", MODELO, "tres", "4", "6", "2", "x", MODELO, "", "", "n"])

    def preguntar(_pregunta: str) -> str:
        try:
            return next(guion)
        except StopIteration:
            raise EOFError from None

    assert interactivo(config, preguntar) == 0
    salida = capsys.readouterr().out
    assert "«tres» no es un número entero" in salida
    assert "No hay tiradas que se puedan elegir" in salida  # detalle y reanudar sin tiradas
    assert "Error:" in salida  # la suite no existe: se informa y se vuelve al menú



def test_ctrl_c_durante_una_accion_vuelve_al_menu(tmp_path: Path, monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    import model_drift.accesible as accesible

    def interrumpir(*_a, **_k):  # type: ignore[no-untyped-def]
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "cmd_tiradas", interrumpir)
    guion = iter(["3", "0"])
    assert accesible.interactivo(AppConfig(database=str(tmp_path / "md.sqlite")), lambda _p: next(guion)) == 0
    salida = capsys.readouterr().out
    assert "reanúdala con la opción 6" in salida and salida.count("Menú principal") == 2


def test_reanudar_desde_el_modo_accesible(tmp_path: Path, monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    from model_drift.cases import load_suite
    from model_drift.runner import RunConfig, Runner

    suite = tmp_path / "suite.yaml"
    suite.write_text(yaml.safe_dump({"id": "acc", "cases": [
        {"id": f"c{i}", "prompt": f"hola {i}", "assertions": [{"type": "json_valid"}]} for i in range(3)]}),
        encoding="utf-8")
    config = AppConfig(database=str(tmp_path / "md.sqlite"), relations_dir=str(tmp_path / "no"))
    broker = FakeBroker()
    broker.add_model(MODELO)
    broker.respond_fixed(MODELO, '{"ok": true}')
    monkeypatch.setattr(cli, "_client", lambda _c: broker.client())
    vistas = {"n": 0}

    def cancelar() -> bool:
        vistas["n"] += 1
        return vistas["n"] > 6

    with Database(config.database) as db:
        corte = Runner(broker.client(), load_suite(suite), db=db, config=RunConfig(repetitions=5)).run(
            [config.model_reference(MODELO)], should_cancel=cancelar)
    guion = iter(["6", "1", "s", "0"])
    assert interactivo(config, lambda _p: next(guion)) == 0
    assert f"Tirada {corte.run_id} reanudada · estado completed" in capsys.readouterr().out
