import shutil
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
SUJET_DEMO = RACINE / "exemple" / "sujets" / "demo"

fpc_requis = pytest.mark.skipif(shutil.which("fpc") is None, reason="fpc absent")


@pytest.fixture
def atelier(tmp_path):
    from tpnote.service import Atelier
    shutil.copytree(SUJET_DEMO, tmp_path / "sujets" / "demo")
    return Atelier(tmp_path)
