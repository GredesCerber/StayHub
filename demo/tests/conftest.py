import os
import sys
import tempfile
from pathlib import Path

# Своя база: мост удаляет и создаёт её заново
os.environ["STAYHUB_DB_URL"] = f"sqlite:///{Path(tempfile.mkdtemp()) / 'demo.db'}"
DEMO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(DEMO), str(DEMO.parent / "stayhub_package")]
