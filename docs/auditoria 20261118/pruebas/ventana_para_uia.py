"""Abre la ventana real 40 s (Core aislado, BD temporal) para leer su árbol UI Automation desde fuera."""
import os, sys, tempfile, tkinter as tk
from pathlib import Path
os.environ["AI_OS_CONNECT_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path.cwd()))
from model_drift.config import AppConfig
from model_drift.gui.ventana import ModelDriftGUI
t = Path(tempfile.mkdtemp())
raiz = tk.Tk(); raiz.withdraw()
app = ModelDriftGUI(AppConfig(database=str(t / "md.sqlite"), reports_dir=str(t / "i")), master=raiz)
app.pestanas.select(1)
app.after(40000, lambda: (app.cerrar(), raiz.destroy()))
raiz.wait_window(app)
