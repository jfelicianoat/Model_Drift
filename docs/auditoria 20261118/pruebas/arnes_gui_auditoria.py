"""Arnés de la auditoría 18-nov: maneja la ModelDriftGUI REAL con un Broker simulado.

No es parte de la app. Abre la ventana de verdad (Tk real, hilos reales, SQLite
real en una carpeta temporal), pulsa sus botones con `invoke()` y llama a los
mismos manejadores que el ratón, y hace capturas GDI de la ventana en pantalla.
No usa SendInput: no puede teclear en otra aplicación.

Limitaciones declaradas:
- Los cuadros de diálogo (`messagebox`) se sustituyen por un registro que
  guarda título y texto y contesta «Sí»: así se ve QUÉ diría la app sin bloquear.
- El Broker es `tests/broker_fake.py` salvo en el escenario «Broker
  inalcanzable», que usa el cliente HTTP real contra 10.255.255.1 (no enrutable).

Uso (desde la raíz del proyecto):
    .venv/Scripts/python "docs/auditoria 20261118/pruebas/arnes_gui_auditoria.py" <carpeta_evidencias> [cerrar]
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import shutil
import struct
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

import httpx

ctypes.windll.shcore.SetProcessDpiAwareness(1)
# Lección de la ronda 1: sin esto el arnés escribía en el AI OS Core real (H-21).
os.environ["AI_OS_CONNECT_DIR"] = tempfile.mkdtemp(prefix="sin-core-")
RAIZ_PROYECTO = Path.cwd()
sys.path.insert(0, str(RAIZ_PROYECTO))

from model_drift.config import AppConfig  # noqa: E402
from model_drift.gui.ventana import ModelDriftGUI  # noqa: E402
from tests.broker_fake import FakeBroker  # noqa: E402

EVID = Path(sys.argv[1]).resolve()
EVID.mkdir(parents=True, exist_ok=True)
MODO = sys.argv[2] if len(sys.argv) > 2 else "recorrido"
RESULTADOS: list[dict[str, object]] = []
DIALOGOS: list[dict[str, str]] = []
EXCEPCIONES: list[str] = []

user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
user32.GetDC.restype = wt.HDC
user32.GetParent.restype = wt.HWND
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.CreateCompatibleBitmap.restype = wt.HBITMAP
gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
gdi32.SelectObject.restype = wt.HGDIOBJ
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.BitBlt.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HDC,
                         ctypes.c_int, ctypes.c_int, wt.DWORD]
gdi32.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.UINT]


def anotar(id_: str, objetivo: str, esperado: str, observado: object, ok: bool) -> None:
    RESULTADOS.append({"id": id_, "objetivo": objetivo, "esperado": esperado,
                       "observado": str(observado)[:600], "estado": "PASA" if ok else "FALLA"})
    print(("PASA " if ok else "FALLA"), id_, objetivo, "->", str(observado)[:200], flush=True)


def captura(nombre: str, ventana: tk.Misc) -> None:
    ventana.update()
    time.sleep(0.3)
    ventana.update()
    hwnd = user32.GetParent(ventana.winfo_id()) or ventana.winfo_id()
    r = wt.RECT()
    user32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    pantalla = user32.GetDC(None)
    memoria = gdi32.CreateCompatibleDC(pantalla)
    mapa = gdi32.CreateCompatibleBitmap(pantalla, w, h)
    gdi32.SelectObject(memoria, mapa)
    gdi32.BitBlt(memoria, 0, 0, w, h, pantalla, r.left, r.top, 0x00CC0020)
    cabecera = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    datos = ctypes.create_string_buffer(w * h * 4)
    info = ctypes.create_string_buffer(cabecera + b"\0" * 16)
    gdi32.GetDIBits(memoria, mapa, 0, h, datos, info, 0)
    (EVID / f"{nombre}.bmp").write_bytes(struct.pack("<2sIHHI", b"BM", 54 + len(datos), 0, 0, 54)
                                         + cabecera + datos.raw)


def _registrar_dialogo(tipo: str):  # type: ignore[no-untyped-def]
    def f(titulo: str = "", texto: str = "", **_: object) -> bool:
        DIALOGOS.append({"tipo": tipo, "titulo": titulo, "texto": texto})
        print(f"  [diálogo {tipo}] {titulo}: {texto[:160]!r}", flush=True)
        return True
    return f


for _nombre in ("showerror", "showwarning", "showinfo", "askyesno"):
    setattr(messagebox, _nombre, _registrar_dialogo(_nombre))


def esperar_hilo(app: ModelDriftGUI, limite: float = 60.0) -> float:
    """Espera hasta que no haya trabajo durante 1 s (el lanzamiento tiene dos fases)."""
    inicio = time.monotonic()
    quieto_desde = None
    while time.monotonic() - inicio < limite:
        app.update()
        ocupado = app.hilo is not None and app.hilo.is_alive()
        if ocupado or not app.cola.empty():
            quieto_desde = None
        elif quieto_desde is None:
            quieto_desde = time.monotonic()
        elif time.monotonic() - quieto_desde > 1.0:
            break
        time.sleep(0.05)
    for _ in range(10):
        app.update()
        time.sleep(0.03)
    return time.monotonic() - inicio


class BrokerLento(FakeBroker):
    retardo: float = 0.0

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path.startswith("/api/v1/tasks/") and self.retardo:
            time.sleep(self.retardo)
        return super().handler(request)


def preparar() -> tuple[Path, AppConfig, BrokerLento]:
    trabajo = Path(tempfile.mkdtemp(prefix="md-gui-aud-"))
    for carpeta in ("suites", "relaciones"):
        shutil.copytree(RAIZ_PROYECTO / carpeta, trabajo / carpeta)
    shutil.copy(RAIZ_PROYECTO / "politica-ejemplo.yaml", trabajo / "politica-ejemplo.yaml")
    os.chdir(trabajo)
    for variable in ("MODEL_DRIFT_CORE_URL", "MODEL_DRIFT_CORE_TOKEN", "MODEL_DRIFT_BROKER_TOKEN"):
        os.environ.pop(variable, None)
    config = AppConfig(database=str(trabajo / "state" / "md.sqlite"), reports_dir=str(trabajo / "informes"),
                       repetitions=5, broker_url="http://broker.test")
    broker = BrokerLento()
    for clave in ("ollama/local/viejo:1b", "ollama/local/nuevo:1b", "lmstudio/local/qwen/qwen3.8-27b"):
        broker.add_model(clave)
        broker.respond_fixed(clave, '{"total": 968.0, "moneda": "EUR"}')
    return trabajo, config, broker


def main() -> int:
    trabajo, config, broker = preparar()
    raiz = tk.Tk()
    raiz.withdraw()
    raiz.report_callback_exception = lambda tipo, valor, tb: (  # type: ignore[assignment]
        EXCEPCIONES.append(f"{tipo.__name__}: {valor}"), print(f"  [excepción en callback] {tipo.__name__}: {valor}"))
    app = ModelDriftGUI(config, master=raiz)
    app.report_callback_exception = raiz.report_callback_exception  # type: ignore[assignment]
    app.attributes("-topmost", True)
    app.deiconify()
    cliente_real = app._cliente
    app._cliente = lambda base_url="", token="": broker.client()  # type: ignore[assignment]
    app.update()

    if MODO == "cerrar":
        return escenario_cerrar(app, raiz, broker, config)

    # --- G01 primera ejecución: pestañas vacías -----------------------------------
    for indice, nombre in enumerate(("01_modelos_inicio", "02_ejecutar_inicio", "03_tiradas_inicio",
                                     "04_comparar_inicio", "05_system1_inicio")):
        app.pestanas.select(indice)
        captura(nombre, app)
    anotar("G01", "primera ejecución sin datos", "la ventana abre y cada pestaña dice qué hacer",
           f"estado='{app.estado.get()}'", True)

    # --- G02 consultar catálogo --------------------------------------------------
    app.pestanas.select(0)
    app.refrescar_catalogo()
    esperar_hilo(app)
    captura("06_catalogo", app)
    anotar("G02", "consultar catálogo", "3 modelos en la tabla",
           f"{len(app.catalogo)} modelos; estado='{app.estado.get()}'", len(app.catalogo) == 3)

    # --- G03 modelo con «/» en el nombre -----------------------------------------
    app.seleccionados = {"lmstudio/local/qwen/qwen3.8-27b"}
    app._sincronizar_selecciones()
    app.pestanas.select(1)
    antes = (len(DIALOGOS), len(EXCEPCIONES), len(broker.requests))
    app.boton_lanzar.invoke()
    esperar_hilo(app, 10)
    captura("07_lanzar_modelo_con_barra", app)
    nuevos_dialogos = DIALOGOS[antes[0]:]
    nuevas_exc = EXCEPCIONES[antes[1]:]
    anotar("G03", "lanzar con un modelo del catálogo cuyo nombre lleva «/»",
           "la tirada arranca o un diálogo explica por qué no",
           f"diálogos={nuevos_dialogos}; excepciones mudas={nuevas_exc}; peticiones={len(broker.requests) - antes[2]}",
           not nuevas_exc and (bool(nuevos_dialogos) or len(broker.requests) > antes[2]))

    # --- G04 tirada base ----------------------------------------------------------
    app.seleccionados = {"ollama/local/viejo:1b"}
    app._sincronizar_selecciones()
    app.var_etiqueta.set("base auditoría")
    app.boton_lanzar.invoke()
    duracion = esperar_hilo(app, 120)
    captura("08_tirada_base", app)
    with sqlite_ro(config) as c:
        fila = c.execute("select run_id, status from run order by created_at desc limit 1").fetchone()
    anotar("G04", "tirada base con la suite de ejemplo", "queda guardada como completed", f"{fila} en {duracion:.1f}s",
           bool(fila) and fila[1] == "completed")

    # --- G05 tirada candidata que deja de responder en un caso ---------------------
    caso_roto = "El total de una factura con base imponible de 800 € y un IVA del 21 % es:\n"
    broker.fail_prompts[caso_roto] = "TASK_TIMEOUT"
    app.seleccionados = {"ollama/local/nuevo:1b"}
    app._sincronizar_selecciones()
    app.var_etiqueta.set("candidata que no responde distractor-01")
    app.boton_lanzar.invoke()
    esperar_hilo(app, 120)
    captura("09_tirada_candidata", app)
    app.pestanas.select(2)
    app.refrescar_tiradas()
    primera = app.tabla_tiradas.get_children()[0]
    app.tabla_tiradas.selection_set(primera)
    app._mostrar_detalle_tirada()
    captura("10_tiradas_detalle", app)

    # --- G06 comparar ---------------------------------------------------------------
    app.pestanas.select(3)
    app.var_politica_cmp.set(str(trabajo / "politica-ejemplo.yaml"))
    etiquetas = list(app._opciones_comparar)
    app.var_base.set(next(e for e in etiquetas if "viejo:1b" in e))
    app.var_candidata.set(next(e for e in etiquetas if "nuevo:1b" in e))
    app.comparar()
    esperar_hilo(app, 120)
    captura("11_comparar_resultado", app)
    resumen = app.resumen.get("1.0", "end")
    filas = [app.tabla_casos.item(i, "values") for i in app.tabla_casos.get_children()]
    distractor = [f for f in filas if f[0] == "distractor-01"]
    anotar("G06", "comparar base vs candidata que dejó de responder un caso",
           "el veredicto no es «Sin cambios»/pass; ninguna métrica del caso caído sale como mejora",
           f"veredicto='{app.var_veredicto.get()}'; filas distractor-01={distractor}",
           "pas" not in app.var_veredicto.get().lower() and not any("mejora" in str(f[3]).lower() for f in distractor))
    (EVID / "11_comparar_resumen.txt").write_text(resumen, encoding="utf-8")
    anotar("G07", "el informe HTML se genera y existe", "fichero .html en reports_dir",
           app.ruta_informe, bool(app.ruta_informe and Path(app.ruta_informe).is_file()))

    # --- G08 Broker inalcanzable: ¿se congela la ventana? --------------------------
    app._cliente = cliente_real  # type: ignore[assignment]
    app.var_broker.set("https://10.255.255.1:8765")
    app.pestanas.select(1)
    app.seleccionados = {"ollama/local/viejo:1b"}
    app._sincronizar_selecciones()
    latidos: list[float] = []
    parar = threading.Event()

    def latido() -> None:  # mide desde otro hilo si el hilo de Tk deja de atender
        while not parar.is_set():
            latidos.append(time.monotonic())
            time.sleep(0.2)
    threading.Thread(target=latido, daemon=True).start()
    marcas: list[float] = []

    def tic() -> None:
        marcas.append(time.monotonic())
        if not parar.is_set():
            app.after(100, tic)
    app.after(100, tic)
    app.update()
    inicio = time.monotonic()
    n_dialogos = len(DIALOGOS)
    app.boton_lanzar.invoke()
    bloqueo = time.monotonic() - inicio
    parar.set()
    huecos = [b - a for a, b in zip(marcas, marcas[1:], strict=False)]
    anotar("G08", "lanzar con el Broker caído", "la ventana sigue respondiendo (<1 s sin atender eventos)",
           f"el clic retuvo el hilo de Tk {bloqueo:.1f}s; mayor hueco entre eventos={max(huecos or [0]):.1f}s; "
           f"diálogo={DIALOGOS[n_dialogos:]}", bloqueo < 1.0)

    (EVID / "resultados_gui.json").write_text(json.dumps(
        {"resultados": RESULTADOS, "dialogos": DIALOGOS, "excepciones": EXCEPCIONES}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    app.cerrar()
    raiz.destroy()
    return 0


def escenario_cerrar(app: ModelDriftGUI, raiz: tk.Tk, broker: BrokerLento, config: AppConfig) -> int:
    """G09: cerrar la ventana con una tirada en marcha, como haría main()."""
    broker.retardo = 0.15
    app.refrescar_catalogo()
    esperar_hilo(app)
    app.seleccionados = {"ollama/local/viejo:1b"}
    app._sincronizar_selecciones()
    app.pestanas.select(1)
    app.boton_lanzar.invoke()
    inicio = time.monotonic()
    while time.monotonic() - inicio < 4:
        app.update()
        time.sleep(0.05)
    print(f"  peticiones enviadas antes de cerrar: {len(broker.requests)}", flush=True)
    (EVID / "cerrar_peticiones.txt").write_text(str(len(broker.requests)), encoding="utf-8")
    (EVID / "cerrar_db.txt").write_text(config.database, encoding="utf-8")
    app._al_cerrar()  # askyesno sustituido: contesta «Sí»
    inicio = time.monotonic()
    while time.monotonic() - inicio < 60:
        try:
            if not app.winfo_exists():
                break
            raiz.update()
        except tk.TclError:
            break
        time.sleep(0.05)
    raiz.destroy()
    return 0  # el proceso termina aquí, como main(): el hilo daemon muere con él


class sqlite_ro:  # noqa: N801 - gestor de contexto mínimo
    def __init__(self, config: AppConfig) -> None:
        import sqlite3
        self.c = sqlite3.connect(f"file:{config.database}?mode=ro", uri=True)

    def __enter__(self):  # type: ignore[no-untyped-def]
        return self.c

    def __exit__(self, *_: object) -> None:
        self.c.close()


if __name__ == "__main__":
    raise SystemExit(main())
