import os
import tempfile
from pathlib import Path

# Banco temporário antes de importar a aplicação.
_tmp = Path(tempfile.mkdtemp(prefix="pmi-tests-"))
os.environ["PMI_DATABASE_URL"] = f"sqlite:///{_tmp / 'test.db'}"
os.environ["PMI_DATA_DIR"] = str(_tmp)
os.environ["PMI_ENVIRONMENT"] = "test"
