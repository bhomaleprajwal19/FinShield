"""Writes results/tests.json after a complete run, so that the website can show the test cases."""
import datetime as dt
import json
import os
from pathlib import Path

# PyTorch and XGBoost each bring a threading library. On macOS both in one process can crash, unless it uses one thread.
os.environ.setdefault("OMP_NUM_THREADS", "1")

cases = []


def pytest_configure(config):
    config.addinivalue_line("markers", "case(id, name, input, expected): one row of the test case table")


def pytest_runtest_makereport(item, call):
    mark = item.get_closest_marker("case")
    if mark and (call.when == "call" or call.excinfo):
        skipped = call.excinfo is not None and call.excinfo.typename == "Skipped"
        result = "skipped" if skipped else "failed" if call.excinfo else "passed"
        cases.append(dict(zip(("id", "name", "input", "expected"), mark.args)) | {"result": result, "seconds": round(call.duration, 2)})


def pytest_sessionfinish(session):
    if session.testscollected and len(cases) == session.testscollected:
        out = Path(__file__).resolve().parent.parent / "results" / "tests.json"
        out.write_text(json.dumps({"date": dt.date.today().isoformat(), "cases": cases}, indent=1))
