import os
import sys
import uuid
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
os.environ["LOCAL_AI_DATA"] = str(root / "data" / ("test-" + uuid.uuid4().hex))
os.environ["LOCAL_AI_DEMO"] = "1"
