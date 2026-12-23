"""Run the whole test suite with nothing but the standard library.

    python3 tests/run_tests.py

The test modules are plain `test_*` functions so `pytest -q` works too, but a
judge should not have to install anything to see the deterministic parts hold.
"""
import importlib.util
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    files = sorted(p for p in HERE.glob("test_*.py"))
    passed, failed = 0, []
    t0 = time.time()
    for path in files:
        try:
            mod = load(path)
        except Exception:
            failed.append((f"{path.name}:import", traceback.format_exc()))
            continue
        names = [n for n in dir(mod) if n.startswith("test_") and callable(getattr(mod, n))]
        for name in names:
            try:
                getattr(mod, name)()
                passed += 1
            except Exception:
                failed.append((f"{path.name}::{name}", traceback.format_exc()))
        print(f"{path.name}: {len(names)} tests")

    dt = time.time() - t0
    for where, tb in failed:
        print(f"\nFAIL {where}\n{tb}")
    print(f"\n{passed} passed, {len(failed)} failed in {dt:.2f}s")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
