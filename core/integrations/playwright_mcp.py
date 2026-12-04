"""Backward-compatibility shim for brickai.core.integrations.playwright_mcp."""

import importlib
import sys
import types
from pathlib import Path

_ROOT = str(Path(__file__).resolve().parents[2])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

if __name__ == '__main__':
    import runpy
    runpy.run_module('brickai.core.integrations.playwright_mcp', run_name='__main__')
else:
    _target = importlib.import_module("brickai.core.integrations.playwright_mcp")
    class _ShimModule(types.ModuleType):
        def __getattr__(self, name):
            return getattr(_target, name)
        def __setattr__(self, name, value):
            if name == '__class__':
                object.__setattr__(self, name, value)
            else:
                setattr(_target, name, value)
        def __delattr__(self, name):
            delattr(_target, name)
    _mod = sys.modules.get(__name__)
    if _mod is not None and _mod is not _target:
        _mod.__class__ = _ShimModule
    else:
        globals().update(_target.__dict__)
