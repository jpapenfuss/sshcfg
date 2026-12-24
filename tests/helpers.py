import importlib.util
import os
import sys
from importlib.machinery import SourceFileLoader

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sshcfg")


def load():
    if "sshcfg" in sys.modules:
        return sys.modules["sshcfg"]
    # no .pyc litter next to the script
    sys.dont_write_bytecode = True
    loader = SourceFileLoader("sshcfg", SCRIPT)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("sshcfg", loader))
    # dataclasses look the module up here on 3.9
    sys.modules["sshcfg"] = module
    loader.exec_module(module)
    return module


def doc(text):
    return load().Document.from_bytes(text.encode())


def write(path, text, mode=0o600):
    """ssh rejects group-writable includes, so don't trust the umask."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(text.encode() if isinstance(text, str) else text)
    os.chmod(path, mode)
    return path
