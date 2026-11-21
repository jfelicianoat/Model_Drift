"""Modo de texto accesible: `model-drift interactivo` (auditoría 18-nov, H-27).

La ventana usa Tk 8.6, que no publica sus controles a UI Automation: Narrador o NVDA solo
ven paneles sin nombre. Este modo da el mismo recorrido —catálogo, tirada, tiradas,
detalle, comparación y reanudar— en la consola, que los lectores de pantalla leen bien:
menús numerados, una pregunta por línea, sin colores ni tablas dibujadas, y siempre una
confirmación antes de gastar invocaciones.

Las tiradas se eligen por su número en la lista, no tecleando su identificador. Ctrl+C
durante una tirada la para (queda interrumpida y se puede reanudar con la opción 6) y
vuelve al menú; en el propio menú, sale.

No duplica lógica: cada opción construye los mismos argumentos que la línea de comandos
y llama a los mismos `cmd_*`.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable

from model_drift.config import AppConfig

Preguntar = Callable[[str], str]

MENU = (
    "Menú principal. Escribe el número de la opción y pulsa Intro.\n"
    "  1. Ver los modelos del catálogo\n"
    "  2. Lanzar una tirada\n"
    "  3. Ver las tiradas guardadas\n"
    "  4. Ver el detalle de una tirada\n"
    "  5. Comparar dos tiradas\n"
    "  6. Reanudar una tirada interrumpida o cancelada\n"
    "  0. Salir"
)


class _Volver(Exception):
    """Respuesta no válida: se explica y se vuelve al menú."""


def _texto(preguntar: Preguntar, pregunta: str, *, defecto: str = "") -> str:
    sufijo = f" (Intro para «{defecto}»)" if defecto else ""
    respuesta = preguntar(f"{pregunta}{sufijo}: ").strip()
    return respuesta or defecto


def _entero(preguntar: Preguntar, pregunta: str, *, defecto: int) -> int:
    texto = _texto(preguntar, pregunta, defecto=str(defecto))
    if not texto.isdigit() or int(texto) < 1:
        raise _Volver(f"«{texto}» no es un número entero de 1 en adelante.")
    return int(texto)


def _si(preguntar: Preguntar, pregunta: str) -> bool:
    return _texto(preguntar, f"{pregunta} Escribe s para sí o n para no", defecto="n").lower() in {"s", "si", "sí"}


def _ns(**valores: object) -> argparse.Namespace:
    return argparse.Namespace(**valores)


def _tiradas(config: AppConfig, estados: set[str] | None = None) -> list[tuple[str, str]]:
    """(run_id, descripción leíble) de las tiradas guardadas, las más recientes primero."""
    from model_drift.cli import fecha_local
    from model_drift.db import Database

    with Database(config.database) as db:
        db.mark_stale_runs()
        filas = db.runs(limit=25)
    return [
        (fila["run_id"], f"{fecha_local(fila['created_at'])}, {fila['suite_id']}, estado {fila['status']}"
                         + (f", etiqueta {fila['label']}" if fila["label"] else ""))
        for fila in filas if estados is None or fila["status"] in estados
    ]


def _elegir_tirada(preguntar: Preguntar, config: AppConfig, pregunta: str,
                   estados: set[str] | None = None) -> str:
    """Lista numerada y elección por número (revisión final F-2: sin teclear identificadores)."""
    opciones = _tiradas(config, estados)
    if not opciones:
        raise _Volver("No hay tiradas que se puedan elegir para esto.")
    print(pregunta)
    for numero, (_run_id, descripcion) in enumerate(opciones, 1):
        print(f"  {numero}. {descripcion}")
    texto = _texto(preguntar, "Número de la tirada")
    if not texto.isdigit() or not 1 <= int(texto) <= len(opciones):
        raise _Volver(f"«{texto}» no es un número de la lista.")
    return opciones[int(texto) - 1][0]


def _detalle(run_id: str, config: AppConfig) -> int:
    """El detalle de la tirada en líneas de texto, como el panel de la ventana."""
    import json

    from model_drift.db import Database

    with Database(config.database) as db:
        fila = db.query_one("SELECT * FROM run WHERE run_id = ?", (run_id,))
        if fila is None:
            print(f"No existe la tirada {run_id}.")
            return 1
        total = db.query_one(
            "SELECT COUNT(*) AS n, COALESCE(SUM(ok = 1 AND output_text <> ''), 0) AS con_salida "
            "FROM invocation WHERE run_id = ?", (run_id,))
    manifiesto = json.loads(fila["manifest_json"])
    print(f"Tirada {run_id}. Estado: {fila['status']}. Suite: {fila['suite_id']}.")
    print(f"Modelos: {', '.join(m.get('key', '?') for m in manifiesto.get('models', []))}.")
    if total is not None:
        print(f"Invocaciones: {total['n']}, con salida: {total['con_salida']}.")
    for linea in manifiesto.get("missing_guarantees") or []:
        print(f"Garantía no disponible: {linea}")
    for nota in manifiesto.get("notes") or []:
        print(f"Nota: {nota}")
    return 0


def _lanzar(preguntar: Preguntar, config: AppConfig) -> None:
    from model_drift import cli
    from model_drift.cases import load_suite
    from model_drift.gui.ejecucion import invocaciones_previstas
    from model_drift.metamorphic import load_relations

    ruta = _texto(preguntar, "Carpeta de la suite", defecto=f"{config.suites_dir}/ejemplo")
    modelos = [m.strip() for m in _texto(
        preguntar, "Modelos separados por comas, en forma proveedor/despliegue/modelo").split(",") if m.strip()]
    if not modelos:
        raise _Volver("No has indicado ningún modelo.")
    repeticiones = _entero(preguntar, "Repeticiones por caso", defecto=config.repetitions)
    etiqueta = _texto(preguntar, "Etiqueta para reconocer la tirada, o Intro para ninguna")
    suite = load_suite(ruta)
    relaciones = load_relations(config.relations_dir) if config.relations_dir else {}
    previstas = invocaciones_previstas(suite, relaciones, repeticiones, len(modelos))
    if not _si(preguntar, f"La tirada hará hasta {previstas} invocaciones al Broker "
                          f"({len(suite.cases)} casos, {repeticiones} repeticiones, {len(modelos)} modelos, "
                          "más las variantes metamórficas). ¿Continuar?"):
        print("Tirada no lanzada.")
        return
    print("Puedes parar la tirada con Ctrl+C: lo medido se guarda y se puede reanudar.")
    cli.cmd_ejecutar(_ns(suite=ruta, modelo=modelos, repeticiones=repeticiones, presupuesto=None,
                         etiqueta=etiqueta, relaciones=config.relations_dir), config)


def interactivo(config: AppConfig, preguntar: Preguntar = input) -> int:
    """Bucle del modo accesible. `preguntar` se inyecta para probarlo sin teclado."""
    from model_drift import cli

    print("Model_Drift, modo de texto accesible.")
    while True:
        print(MENU)
        try:
            opcion = _texto(preguntar, "Opción")
        except (EOFError, KeyboardInterrupt):
            print("Hasta luego.")
            return 0
        try:
            if opcion == "0":
                print("Hasta luego.")
                return 0
            if opcion == "1":
                texto = _texto(preguntar, "Texto a buscar en el nombre del modelo, o Intro para todos")
                cli.cmd_modelos(_ns(proveedor=None, despliegue=None, buscar=texto or None,
                                    solo_despachables=True), config)
            elif opcion == "2":
                _lanzar(preguntar, config)
            elif opcion == "3":
                cli.cmd_tiradas(_ns(limite=25), config)
            elif opcion == "4":
                _detalle(_elegir_tirada(preguntar, config, "¿Qué tirada quieres ver?"), config)
            elif opcion == "5":
                base = _elegir_tirada(preguntar, config, "Elige la tirada BASE.")
                candidata = _elegir_tirada(preguntar, config, "Elige la tirada CANDIDATA.")
                politica = _texto(preguntar, "Fichero de política", defecto="politica-ejemplo.yaml")
                informe = _texto(preguntar, "Ruta del informe HTML, o Intro para no generarlo")
                cli.cmd_comparar(_ns(base=base, candidata=candidata, suite=None, politica=politica or None,
                                     modelo_base=_texto(preguntar, "Modelo de la base si la tirada tiene varios, "
                                                                  "o Intro") or None,
                                     modelo_candidato=_texto(preguntar, "Modelo de la candidata si tiene varios, "
                                                                        "o Intro") or None,
                                     informe=informe or None, titulo=None), config)
            elif opcion == "6":
                run_id = _elegir_tirada(preguntar, config, "¿Qué tirada quieres reanudar?",
                                        {"interrupted", "aborted"})
                if _si(preguntar, f"Se medirá lo que falta de {run_id}. ¿Continuar?"):
                    cli.cmd_reanudar(_ns(run_id=run_id, relaciones=None, presupuesto=None), config)
            else:
                print(f"La opción «{opcion}» no existe.")
        except KeyboardInterrupt:
            # Ctrl+C durante una acción: la tirada queda interrumpida y guardada; se vuelve al menú.
            print("Parado. Si había una tirada en marcha, quedó guardada: reanúdala con la opción 6.")
        except EOFError:
            print("Hasta luego.")
            return 0
        except _Volver as aviso:
            print(aviso)
        except (Exception, SystemExit) as error:  # noqa: BLE001 - se informa y se vuelve al menú, no se sale
            print(f"Error: {error}")
