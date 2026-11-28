import os
import tempfile
from pathlib import Path

os.environ.setdefault("WARM_INTRO_DB", str(Path(tempfile.mkdtemp()) / "test.db"))
