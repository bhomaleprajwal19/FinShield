"""The FinShield service. A bank calls POST /api/score before it approves a payment.

Run from the project folder:  venv/bin/uvicorn app:app --app-dir backend --port 8000
Interactive API page:         http://localhost:8000/docs
"""
import os
from pathlib import Path
from typing import Literal

import numpy as np
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, conlist, model_validator
from sqlalchemy import select

from audit import Audit
from bank import load, short_name
from database import Alert, Session
from scoring import BANKS, FEATURES, RESULTS, Scorer, read_json
from workflow import DELAYS, Problem, Workflow, features_of, play, read_csv

app = FastAPI(title="FinShield")
scorer = Scorer()
menu = scorer.samples()
# three addresses, in the order of BANKS, when each bank runs as its own program (see start_federated.sh)
workflow = Workflow([u for u in os.environ.get("BANK_URLS", "").split(",") if u])
# the audit page is a separate demonstration on the saved data
audit = Audit(workflow.data if workflow.data is not None else load(RESULTS / "bank_files.npz"))
MAX_UPLOAD = 80 * 1024 * 1024


@app.exception_handler(Problem)
def problem(_, error):
    return JSONResponse({"detail": str(error)}, status_code=400)


async def uploaded(request: Request):
    raw = bytearray()
    async for part in request.stream():
        raw += part
        if len(raw) > MAX_UPLOAD:
            raise HTTPException(413, "The file is larger than 80 MB.")
    return bytes(raw)


def csv_file(text, name):
    return Response(text, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}"'})


def bank_number(bank: int):
    if not 0 <= bank < len(BANKS):
        raise HTTPException(404, "No such bank")
    return bank


class Payment(BaseModel):
    """Send the id of a stored transaction, or all 165 features of a new one."""
    transaction_id: int | None = None
    features: dict[str, float] | None = None
    step: int = 49

    @model_validator(mode="after")
    def complete(self):
        if self.transaction_id is None:
            missing = [f for f in FEATURES if f not in (self.features or {})]
            if missing:
                raise ValueError(f"{len(missing)} features are missing, for example {missing[0]}")
        if not 35 <= self.step <= 49:
            raise ValueError("step must be between 35 and 49")
        return self


class Verdict(BaseModel):
    verdict: Literal["fraud", "normal"]


@app.get("/api/results")
def results():
    return read_json("results.json")


@app.get("/api/tests")
def tests():
    """The last full test run, written by tests/conftest.py."""
    return read_json("tests.json")


@app.get("/api/examples")
def examples():
    return read_json("examples.json")


@app.get("/api/transactions")
def transactions():
    return menu


@app.post("/api/score")
def score(payment: Payment):
    if payment.transaction_id is None:
        return scorer.score(features=payment.features, step=payment.step)
    if payment.transaction_id not in scorer.row:
        raise HTTPException(404, "This transaction is not in the demo data")
    answer = scorer.score(tx_id=payment.transaction_id)
    if answer["decision"] != "approve":
        with Session() as db:
            alert = db.scalar(select(Alert).where(Alert.transaction_id == payment.transaction_id))
            if alert is None:
                alert = Alert(transaction_id=payment.transaction_id, bank=answer["bank"], step=answer["step"],
                              risk=answer["risk"], decision=answer["decision"], details=answer)
                db.add(alert)
                db.commit()
            answer["alert_id"] = alert.id
    return answer


@app.get("/api/transactions/{tx_id}")
def look(tx_id: int):
    """The same answer as /api/score, for looking only: no alert is created."""
    if tx_id not in scorer.row:
        raise HTTPException(404, "This transaction is not in the demo data")
    return scorer.score(tx_id=tx_id)


@app.get("/api/payments")
def payments(bank: int, step: int):
    if not 35 <= step <= 49:
        raise HTTPException(422, "step must be between 35 and 49")
    return scorer.payments(bank_number(bank), step)


@app.get("/api/check-file/sample.csv")
def check_sample():
    return csv_file(scorer.sample_csv(), "payments_to_check.csv")


@app.post("/api/check-file")
async def check_file(request: Request):
    raw = await uploaded(request)
    table = await run_in_threadpool(read_csv, raw)
    if not 1 <= len(table) <= 20000:
        raise Problem("The file must hold between 1 and 20,000 payments.")
    names = table["transaction_id"].astype(str).tolist() if "transaction_id" in table else [f"Row {i + 1}" for i in range(len(table))]
    return await run_in_threadpool(scorer.check, names, features_of(table))


def decisions(bank):
    """What the bank's analysts decided about payments that the bank could not have confirmed yet."""
    first, now = workflow.step - DELAYS[bank] + 1, workflow.step
    with Session() as db:
        found = db.scalars(select(Alert).where(Alert.bank == BANKS[bank], Alert.verdict.is_not(None), Alert.step >= first, Alert.step < now))
        return [(scorer.row[a.transaction_id], a.verdict == "fraud", a.step) for a in found]


def room():
    state = workflow.state()
    for k, bank in enumerate(state["banks"]):
        bank["decisions"] = len(decisions(k))
    return state


# ---- the live workflow: banks train, the server blends ----
class Round(BaseModel):
    step: int = Field(ge=35, le=49)


class Try(BaseModel):
    """The sliders on the research page. Every bank confirms the same number of frauds in each step it knows."""
    frauds: conlist(int, min_length=3, max_length=3)
    delays: conlist(int, min_length=3, max_length=3)
    answers: conlist(float, min_length=3, max_length=3)
    age: int = Field(ge=0, le=20)

    @model_validator(mode="after")
    def in_range(self):
        if not all(0 <= f <= 1000 for f in self.frauds) or not all(1 <= d <= 20 for d in self.delays) or not all(0 <= a <= 1 for a in self.answers):
            raise ValueError("a slider is out of range")
        return self


@app.post("/api/try")
def try_formulas(body: Try):
    return play(body.frauds, body.delays, body.answers, body.age)


@app.get("/api/workflow")
def workflow_state():
    return room()


@app.post("/api/workflow")
def workflow_start(body: Round):
    workflow.idle()
    workflow.start(body.step)
    return room()


@app.get("/api/workflow/banks/{bank}/sample.csv")
def bank_sample(bank: int):
    name = short_name(bank_number(bank))
    return csv_file(workflow.sample_csv(bank), f"{name}_confirmed_cases.csv")


@app.get("/api/workflow/banks/{bank}/teacher.json")
def bank_teacher(bank: int):
    name = short_name(bank_number(bank))
    return Response(workflow.model_file(bank), media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{name}_teacher.json"'})


@app.post("/api/workflow/banks/{bank}/file")
async def bank_file(bank: int, request: Request, name: str = "Your file"):
    raw = await uploaded(request)
    await run_in_threadpool(workflow.upload, bank_number(bank), name, raw)
    return room()


@app.post("/api/workflow/banks/{bank}/{action}")
def bank_action(bank: int, action: Literal["sample", "train", "send"], with_decisions: bool = False):
    if action == "train":
        extra = decisions(bank_number(bank)) if with_decisions else []
        rows = [i for i, _, _ in extra]
        workflow.train(bank, (scorer.x[rows], np.array([f for _, f, _ in extra], dtype=int), np.array([s for _, _, s in extra], dtype=int)) if extra else None)
    else:
        {"sample": workflow.use_sample, "send": workflow.send}[action](bank_number(bank))
    return room()


@app.post("/api/workflow/server")
def server_train():
    workflow.blend()
    return room()


# ---- the audit: can a bank lie about its frauds? ----
class AuditRound(BaseModel):
    step: int = Field(44, ge=35, le=49)
    liar: int | None = Field(2, ge=0, le=2)
    lie: int = Field(20, ge=0, le=300)
    checks: int = Field(5, ge=0, le=15)


@app.get("/api/audit")
def audit_state():
    return audit.state()


@app.post("/api/audit")
def audit_run(body: AuditRound):
    return audit.run(body.step, body.liar, body.lie, body.checks)


@app.post("/api/audit/change/{number}")
def audit_change(number: int):
    if not 1 <= number <= len(audit.log.entries):
        raise HTTPException(404, "No such log entry")
    return audit.tamper(number)


@app.get("/api/privacy")
def privacy(epsilon: float = Query(1, ge=0.05, le=10), step: int = Query(44, ge=35, le=49)):
    return audit.noise(step, epsilon)


@app.get("/api/formula-trial")
def formula_trial():
    """The stronger teacher and the fifth formula we tried and did not adopt (docs/formula_plan.md)."""
    return read_json("formula_trial.json")


@app.get("/api/second-dataset")
def second_dataset():
    return read_json("second_dataset.json")


@app.get("/api/alerts")
def alerts():
    with Session() as db:
        # "right" compares the analyst with the dataset, and only after the analyst has decided
        return [a.row() | {"right": None if a.verdict is None or scorer.truth(a.transaction_id) == "unknown" else scorer.truth(a.transaction_id) == a.verdict}
                for a in db.scalars(select(Alert).order_by(Alert.id.desc()).limit(200))]


@app.get("/api/alerts/{alert_id}")
def alert(alert_id: int):
    with Session() as db:
        a = db.get(Alert, alert_id)
        if a is None:
            raise HTTPException(404, "No such alert")
        # the true answer is shown only after the analyst has decided
        return a.row() | {"details": a.details | {"confirm_after": DELAYS[BANKS.index(a.bank)]}, "truth": scorer.truth(a.transaction_id) if a.verdict else None}


@app.post("/api/alerts/{alert_id}/verdict")
def verdict(alert_id: int, body: Verdict):
    with Session() as db:
        a = db.get(Alert, alert_id)
        if a is None:
            raise HTTPException(404, "No such alert")
        a.verdict = body.verdict
        db.commit()
    return alert(alert_id)


@app.delete("/api/alerts")
def clear_alerts():
    with Session() as db:
        db.query(Alert).delete()
        db.commit()
    return []


site = RESULTS.parent / "frontend" / "dist"
if site.exists():
    app.mount("/assets", StaticFiles(directory=site / "assets"), name="assets")

    @app.get("/{page:path}")
    def website(page: str):
        if page.startswith("api/"):
            raise HTTPException(404)
        diagram = site / "diagrams" / Path(page).name
        return FileResponse(diagram if page.startswith("diagrams/") and diagram.is_file() else site / "index.html")
