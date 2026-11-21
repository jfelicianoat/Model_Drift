"""Comprobaciones de teclado, contraste y tamaño mínimo sobre la ModelDriftGUI real.

Aísla AI OS Core (AI_OS_CONNECT_DIR vacío) y usa una BD temporal. No envía
pulsaciones al sistema: recorre el orden de foco con `tk_focusNext()`, que es lo
que usa la tecla Tab de Tk, y consulta las asociaciones de teclado instaladas.

Uso: .venv/Scripts/python "docs/auditoria 20261118/pruebas/arnes_accesibilidad.py" <carpeta_evidencias>
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import tkinter as tk
from pathlib import Path

os.environ["AI_OS_CONNECT_DIR"] = tempfile.mkdtemp(prefix="sin-core-")
for variable in ("MODEL_DRIFT_CORE_URL", "MODEL_DRIFT_CORE_TOKEN"):
    os.environ.pop(variable, None)
sys.path.insert(0, str(Path.cwd()))
sys.path.insert(0, str(Path(__file__).parent))

import arnes_gui_auditoria as arnes  # noqa: E402  (reutiliza captura GDI y DPI)
from model_drift.config import AppConfig  # noqa: E402
from model_drift.gui.ventana import ModelDriftGUI  # noqa: E402

EVID = Path(sys.argv[1]).resolve()
EVID.mkdir(parents=True, exist_ok=True)
arnes.EVID = EVID


def luminancia(hex_: str) -> float:
    def canal(c: float) -> float:
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * canal(r) + 0.7152 * canal(g) + 0.0722 * canal(b)


def contraste(a: str, b: str) -> float:
    la, lb = sorted((luminancia(a), luminancia(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def describir(w: tk.Misc) -> str:
    clase = w.winfo_class()
    for opcion in ("text", "textvariable"):
        try:
            valor = w.cget(opcion)
            if valor:
                return f"{clase}:{w.getvar(valor) if opcion == 'textvariable' else valor}"[:60]
        except tk.TclError:
            pass
    return clase


def main() -> int:
    trabajo = Path(tempfile.mkdtemp(prefix="md-a11y-"))
    config = AppConfig(database=str(trabajo / "md.sqlite"), reports_dir=str(trabajo / "inf"))
    raiz = tk.Tk()
    raiz.withdraw()
    app = ModelDriftGUI(config, master=raiz)
    app.attributes("-topmost", True)
    app.deiconify()
    app.update()
    resultado: dict[str, object] = {}

    # 1. Orden de Tab en «Ejecutar tirada», desde la pestaña.
    app.pestanas.select(1)
    app.update()
    w: tk.Misc = app.pestanas
    orden = []
    for _ in range(30):
        w = w.tk_focusNext()
        if w is None:
            break
        orden.append(describir(w))
        if w is app.pestanas:
            break
    resultado["orden_tab_ejecutar"] = orden

    # 2. ¿Se puede cambiar de pestaña con el teclado (Ctrl+Tab)?
    resultado["ctrl_tab_instalado"] = bool(app.tk.call("bind", str(app), "<Control-Key-Tab>")) or bool(
        app.tk.call("bind", "TNotebook", "<Control-Key-Tab>"))
    resultado["atajos_globales"] = [s for s in app.tk.call("bind", str(app)) if "Key" in str(s)]

    # 3. Contraste (WCAG 2.x, 4,5:1 texto normal) de los colores fijados en el código.
    fondo = "#f0f0f0"  # fondo de ttk «vista»
    colores = {
        "Aviso.TLabel #8a5300 sobre fondo": ("#8a5300", fondo),
        "Grave.TLabel #b91c1c sobre fondo": ("#b91c1c", fondo),
        "Bien.TLabel #15803d sobre fondo": ("#15803d", fondo),
        "fila vacía #6b7280 sobre blanco": ("#6b7280", "#ffffff"),
        "texto negro sobre fila regresión #fee2e2": ("#000000", "#fee2e2"),
        "texto negro sobre fila mejora #dcfce7": ("#000000", "#dcfce7"),
    }
    resultado["contraste"] = {k: round(contraste(*v), 2) for k, v in colores.items()}

    # 4. Tamaño mínimo declarado (minsize 900x620): capturas de cada pestaña.
    app.geometry("900x620")
    app.update()
    for i, nombre in enumerate(("modelos", "ejecutar", "tiradas", "comparar", "system1")):
        app.pestanas.select(i)
        arnes.captura(f"min_{i + 1}_{nombre}", app)
    boton = app.boton_lanzar
    resultado["lanzar_visible_en_minimo"] = (boton.winfo_rooty() + boton.winfo_height()
                                             <= app.winfo_rooty() + app.winfo_height())
    (EVID / "accesibilidad.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    app.cerrar()
    raiz.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
