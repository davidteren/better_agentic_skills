"""Load a plugin script as a module, for tests."""

import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "plugins" / "ba-orchestration" / "scripts"

# A global trace2 target can start a daemon that writes into a temp repository while the test removes it.
os.environ["GIT_TRACE2_EVENT"] = "0"


def load_script(name):
    # A script imports its siblings (ba_config), as it does when it runs from its own folder.
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
