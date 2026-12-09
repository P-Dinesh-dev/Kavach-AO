"""Loaded automatically when scripts/pyboot is on PYTHONPATH (see scripts/py).

Adds the project's .venv site-packages (processing its .pth files) to the base interpreter.
Used on machines where antivirus blocks uv's venv launcher exe.
"""

import os
import site

_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
site.addsitedir(os.path.join(_root, ".venv", "Lib", "site-packages"))
os.environ.setdefault("VIRTUAL_ENV", os.path.join(_root, ".venv"))
