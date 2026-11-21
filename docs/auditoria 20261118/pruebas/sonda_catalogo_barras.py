"""Lee el catálogo vivo del Broker (solo GET, sin token) y cuenta los modelos con «/» en el nombre."""
import sys
from datetime import datetime
sys.path.insert(0, ".")
from model_drift.broker_client import BrokerClient
from model_drift.config import AppConfig
with BrokerClient(AppConfig.load().broker_config()) as c:
    cat = c.catalog(refresh=True)
barra = sorted(e.key for e in cat if "/" in e.model)
print(f"{datetime.now():%Y-%m-%d %H:%M} catálogo={len(cat)} despachables={sum(e.dispatchable for e in cat)}")
print(f"con '/' en model={len(barra)}; de ellos despachables={sum(e.dispatchable for e in cat if '/' in e.model)}")
print("\n".join(barra))
