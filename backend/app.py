"""The FinShield service. A bank calls POST /api/score before it approves a payment.

Run from the project folder:  venv/bin/uvicorn app:app --app-dir backend --port 8000
Interactive API page:         http://localhost:8000/docs
"""
import os
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, conlist, model_validator
from sqlalchemy import select

from audit import Audit
from bank import load, short_name
from database import Alert, Session, iso_utc
from security import Analyst, CentralAdmin, admin_login, login as analyst_login, require_admin, require_analyst, require_bank_or_admin
from scoring import ARTIFACTS, BANKS, FEATURES, RESULTS, Scorer, read_json
from workflow import DELAYS, Problem, Workflow, features_of, play, read_csv

app = FastAPI(title="FinShield")
scorer = Scorer()
menu = scorer.samples()
# three addresses, in the order of BANKS, when each bank runs as its own program (see start_federated.sh)
workflow = Workflow([u for u in os.environ.get("BANK_URLS", "").split(",") if u])
# the audit page is a separate demonstration on the saved data
audit = Audit(workflow.data if workflow.data is not None else load(ARTIFACTS / "bank_files.npz"))
MAX_UPLOAD = 80 * 1024 * 1024


def populate_flagged_queue():
    """Ensure every payment flagged by the active scorer has one persisted analyst case."""
    flagged = [i for i, risk in enumerate(scorer.risk)
               if scorer.decision(float(risk), int(scorer.step[i])) != "approve"]
    with Session() as db:
        existing = set(db.scalars(select(Alert.transaction_id)))
        now = datetime.now(timezone.utc).isoformat()
        for i in flagged:
            tx_id = int(scorer.tx_id[i])
            if tx_id in existing:
                continue
            details = scorer.score(tx_id=tx_id)
            db.add(Alert(transaction_id=tx_id, bank=details["bank"], step=details["step"], risk=details["risk"],
                         decision=details["decision"], details=details, investigation_status="Pending Review",
                         history=[{"event": "Flagged", "analyst": "FinShield", "timestamp_utc": now}]))
        db.commit()


populate_flagged_queue()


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
        if self.transaction_id is None or self.features is not None:
            missing = [f for f in FEATURES if f not in (self.features or {})]
            if missing:
                raise ValueError(f"{len(missing)} features are missing, for example {missing[0]}")
        if not 35 <= self.step <= 49:
            raise ValueError("step must be between 35 and 49")
        return self


class Verdict(BaseModel):
    verdict: Literal["fraud", "normal"]
    reason: str = Field(min_length=1, max_length=1000)


class InvestigationAction(BaseModel):
    action: Literal["open", "verify", "verification_complete", "fraud", "legitimate"]
    reason: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def reason_for_decision(self):
        if self.action not in {"open"} and not (self.reason or "").strip():
            raise ValueError("A short remark is required for this investigation action.")
        return self


class AnalystLogin(BaseModel):
    bank: str
    password: str = Field(min_length=1, max_length=512)


class CentralLogin(BaseModel):
    password: str = Field(min_length=1, max_length=512)


class ClearCasesRequest(BaseModel):
    confirmation: Literal["CLEAR ACTIVE QUEUE"]


@app.post("/api/analyst/session")
def create_analyst_session(body: AnalystLogin):
    analyst, token, expires = analyst_login(body.bank, body.password)
    return {"role": analyst.role, "bank": analyst.bank, "bank_index": analyst.bank_index, "analyst": analyst.identity,
            "token": token, "expires_at_utc": datetime.fromtimestamp(expires, timezone.utc).isoformat()}


@app.post("/api/central/session")
def create_central_session(body: CentralLogin):
    admin, token, expires = admin_login(body.password)
    return {"role": admin.role, "analyst": admin.identity, "token": token,
            "expires_at_utc": datetime.fromtimestamp(expires, timezone.utc).isoformat()}


@app.get("/api/results")
def results(admin: CentralAdmin = Depends(require_admin)):
    return read_json("results.json")


@app.get("/api/dataset")
def dataset_info(admin: CentralAdmin = Depends(require_admin)):
    summary = ARTIFACTS / "synthetic_training.json"
    if ARTIFACTS != RESULTS and summary.exists():
        info = json.loads(summary.read_text(encoding="utf-8"))
        return {key: info[key] for key in ("dataset", "rows", "frauds", "fraud_rate", "training_period", "mean_pr_auc")} | {"synthetic": True}
    return {"dataset": "Elliptic Bitcoin transaction dataset", "rows": 203769, "synthetic": False}


@app.get("/api/tests")
def tests(admin: CentralAdmin = Depends(require_admin)):
    """The last full test run, written by tests/conftest.py."""
    return read_json("tests.json")


@app.get("/api/examples")
def examples(analyst: Analyst = Depends(require_analyst)):
    data = read_json("examples.json")
    return data | {"items": [item for item in data.get("items", []) if item.get("bank") == analyst.bank]}


@app.get("/api/transactions")
def transactions(user=Depends(require_bank_or_admin)):
    if user.role == "central_admin":
        return menu
    return [item for item in menu if item["bank"] == user.bank]


def stored_prediction(alert: Alert):
    details = dict(alert.details or {})
    details.update({"transaction_id": int(alert.transaction_id), "payment_id": scorer.payment_id(alert.transaction_id),
                    "bank": alert.bank, "step": alert.step, "risk": alert.risk, "decision": alert.decision,
                    "alert_id": alert.id})
    return details


@app.post("/api/score")
def score(payment: Payment, user=Depends(require_bank_or_admin)):
    if payment.transaction_id is None:
        answer = scorer.score(features=payment.features, step=payment.step)
        if user.role != "bank_analyst":
            raise HTTPException(422, "Choose a stored bank payment for the central payment demonstration.")
        answer["bank"] = user.bank
        if answer["decision"] != "approve":
            raise HTTPException(422, "A flagged payment needs its bank payment ID so it can be saved to your investigation queue.")
        return answer
    if payment.transaction_id in scorer.row:
        if user.role == "bank_analyst" and int(scorer.owner[scorer.row[payment.transaction_id]]) != user.bank_index:
            raise HTTPException(404, "This transaction is not available to this bank.")
        with Session() as db:
            saved = db.scalar(select(Alert).where(Alert.transaction_id == payment.transaction_id))
            if saved is not None:
                if user.role == "bank_analyst" and saved.bank != user.bank:
                    raise HTTPException(404, "This payment ID is not available to this bank.")
                return stored_prediction(saved)
        answer = scorer.score(tx_id=payment.transaction_id)
    elif payment.features is not None:
        answer = scorer.score(features=payment.features, step=payment.step)
        if user.role != "bank_analyst":
            raise HTTPException(422, "Choose a stored bank payment for the central payment demonstration.")
        answer |= {"transaction_id": payment.transaction_id, "payment_id": scorer.payment_id(payment.transaction_id), "bank": user.bank}
    else:
        raise HTTPException(404, "This transaction is not in the demo data")
    if answer["decision"] != "approve":
        with Session() as db:
            alert = db.scalar(select(Alert).where(Alert.transaction_id == payment.transaction_id))
            if alert is None:
                now = datetime.now(timezone.utc).isoformat()
                details = {key: value for key, value in answer.items() if key != "reasons"}
                alert = Alert(transaction_id=payment.transaction_id, bank=answer["bank"], step=answer["step"],
                              risk=answer["risk"], decision=answer["decision"], details=details,
                              investigation_status="Pending Review", history=[{"event": "Flagged", "analyst": "FinShield", "timestamp_utc": now}])
                db.add(alert)
                db.commit()
            else:
                if user.role == "bank_analyst" and alert.bank != user.bank:
                    raise HTTPException(404, "This payment ID is not available to this bank.")
                # An already flagged payment keeps its persisted prediction snapshot.
                answer = (alert.details or {}) | {"risk": alert.risk, "decision": alert.decision,
                                                   "transaction_id": alert.transaction_id, "alert_id": alert.id}
            answer["alert_id"] = alert.id
    return answer


@app.get("/api/transactions/{tx_id}")
def look(tx_id: int, analyst: Analyst = Depends(require_analyst)):
    """The same answer as /api/score, for looking only: no alert is created."""
    if tx_id not in scorer.row:
        raise HTTPException(404, "This transaction is not in the demo data")
    if int(scorer.owner[scorer.row[tx_id]]) != analyst.bank_index:
        raise HTTPException(404, "This transaction is not available to this bank.")
    with Session() as db:
        saved = db.scalar(select(Alert).where(Alert.transaction_id == tx_id, Alert.bank == analyst.bank))
        if saved is not None:
            return stored_prediction(saved)
    return scorer.score(tx_id=tx_id)


@app.get("/api/payments")
def payments(bank: int, step: int, analyst: Analyst = Depends(require_analyst)):
    bank_number(bank)
    if bank != analyst.bank_index:
        raise HTTPException(404, "These payments are not available to this bank.")
    if not 35 <= step <= 49:
        raise HTTPException(422, "step must be between 35 and 49")
    result = scorer.payments(bank_number(bank), step)
    ids = [int(p["transaction_id"]) for p in result["payments"]]
    if ids:
        with Session() as db:
            saved = {int(a.transaction_id): a for a in db.scalars(select(Alert).where(
                Alert.bank == analyst.bank, Alert.transaction_id.in_(ids)))}
        for payment in result["payments"]:
            alert = saved.get(int(payment["transaction_id"]))
            if alert is not None:
                payment.update({"payment_id": scorer.payment_id(alert.transaction_id), "risk": alert.risk,
                                "decision": alert.decision})
    return result


@app.get("/api/check-file/sample.csv")
def check_sample(analyst: Analyst = Depends(require_analyst)):
    return csv_file(scorer.sample_csv(bank=analyst.bank_index), "payments_to_check.csv")


@app.post("/api/check-file")
async def check_file(request: Request, analyst: Analyst = Depends(require_analyst)):
    raw = await uploaded(request)
    table = await run_in_threadpool(read_csv, raw)
    if not 1 <= len(table) <= 20000:
        raise Problem("The file must hold between 1 and 20,000 payments.")
    names = table["transaction_id"].astype(str).tolist() if "transaction_id" in table else [f"Row {i + 1}" for i in range(len(table))]
    return await run_in_threadpool(scorer.check, names, features_of(table))


def decisions(bank):
    """Return verified, bank-owned outcomes as IDs and labels; raw features stay with the bank."""
    first, now = workflow.step - DELAYS[bank] + 1, workflow.step
    with Session() as db:
        found = db.scalars(select(Alert).where(Alert.bank == BANKS[bank], Alert.verdict.is_not(None),
                                               Alert.verified_at.is_not(None), Alert.step >= first, Alert.step < now))
        return [{"transaction_id": int(a.transaction_id), "fraud": a.verdict == "fraud", "step": int(a.step)} for a in found]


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
def try_formulas(body: Try, admin: CentralAdmin = Depends(require_admin)):
    return play(body.frauds, body.delays, body.answers, body.age)


@app.get("/api/workflow")
def workflow_state(admin: CentralAdmin = Depends(require_admin)):
    return room()


@app.post("/api/workflow")
def workflow_start(body: Round, admin: CentralAdmin = Depends(require_admin)):
    workflow.idle()
    workflow.start(body.step)
    return room()


def own_workflow_bank(bank: int, analyst: Analyst):
    bank_number(bank)
    if bank != analyst.bank_index:
        raise HTTPException(404, "This bank workflow is not available to this analyst.")
    return bank


def own_bank_snapshot(bank: int):
    state = workflow.state()
    return {"step": state["step"], "bank": state["banks"][bank]}


def bank_alert_ids(bank: int):
    with Session() as db:
        return set(db.scalars(select(Alert.transaction_id).where(Alert.bank == BANKS[bank])))


def validate_bank_training_upload(bank: int, raw: bytes):
    table = read_csv(raw)
    if "transaction_id" not in table:
        raise Problem("The CSV must include transaction_id so payment ownership and investigation status can be checked.")
    if "step" not in table or "fraud" not in table:
        raise Problem("The CSV must include valid step and fraud columns.")
    ids = pd.to_numeric(table["transaction_id"], errors="coerce").to_numpy(float)
    if not np.isfinite(ids).all() or not np.equal(ids, np.floor(ids)).all() or len(np.unique(ids)) != len(ids):
        raise Problem("The CSV needs one unique whole numeric transaction_id per payment.")
    labels = pd.to_numeric(table["fraud"], errors="coerce").to_numpy(float)
    steps = pd.to_numeric(table["step"], errors="coerce").to_numpy(float)
    if (len(labels) != len(ids) or len(steps) != len(ids)
            or not np.isfinite(labels).all() or not np.isfinite(steps).all()
            or not np.isin(labels, (0, 1)).all()
            or not np.equal(steps, np.floor(steps)).all()):
        raise Problem("The CSV needs finite whole-number stages and binary fraud labels (0 or 1).")
    ids = ids.astype(np.int64)
    for tx_id in ids:
        index = scorer.row.get(int(tx_id))
        if index is not None and int(scorer.owner[index]) != bank:
            raise Problem("The CSV contains a payment owned by another bank.")
    if set(map(int, ids)) & bank_alert_ids(bank):
        raise Problem("Payments with investigation records cannot be uploaded as training labels. Use only bank-confirmed data; include an analyst outcome later with the verified-outcomes option.")

    # For IDs present in the scoring fixture, prevent cross-bank imports. For IDs in
    # the bank's own training fixture, verify the exact local stage, features and label.
    bank_obj = workflow.banks[bank]
    local_data = getattr(bank_obj, "own", None)
    local_rows = {} if local_data is None else {int(tx_id): index for index, tx_id in enumerate(local_data["tx_id"])}
    known_owners = {int(tx_id): k for k, other in enumerate(workflow.banks)
                    for tx_id in getattr(other, "own", {}).get("tx_id", ())}
    for tx_id in ids:
        owner_index = known_owners.get(int(tx_id))
        if owner_index is not None and owner_index != bank:
            raise Problem("The CSV contains a payment owned by another bank.")
    known = [(row, local_rows[int(tx_id)]) for row, tx_id in enumerate(ids) if int(tx_id) in local_rows]
    if known:
        x = features_of(table)
        for row, source in known:
            if int(steps[row]) != int(local_data["step"][source]) or int(labels[row]) != int(local_data["y"][source]):
                raise Problem("A known payment's stage or label does not match this bank's local verified data.")
            if not np.allclose(x[row], local_data["x"][source], rtol=0, atol=1e-6):
                raise Problem("A known payment's features do not match this bank's local record.")


@app.get("/api/workflow/banks/{bank}/sample.csv")
def bank_sample(bank: int, analyst: Analyst = Depends(require_analyst)):
    own_workflow_bank(bank, analyst)
    name = short_name(bank_number(bank))
    table = read_csv(workflow.sample_csv(bank).encode("utf-8"))
    excluded = bank_alert_ids(bank)
    if excluded:
        table = table[~table["transaction_id"].isin(excluded)]
    return csv_file(table.to_csv(index=False, float_format="%.6g"), f"{name}_confirmed_cases.csv")


@app.get("/api/workflow/banks/{bank}/teacher.json")
def bank_teacher(bank: int, analyst: Analyst = Depends(require_analyst)):
    own_workflow_bank(bank, analyst)
    name = short_name(bank_number(bank))
    return Response(workflow.model_file(bank), media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{name}_teacher.json"'})


@app.post("/api/workflow/banks/{bank}/file")
async def bank_file(bank: int, request: Request, name: str = "Your file",
                    analyst: Analyst = Depends(require_analyst)):
    own_workflow_bank(bank, analyst)
    raw = await uploaded(request)
    validate_bank_training_upload(bank, raw)
    await run_in_threadpool(workflow.upload, bank_number(bank), name, raw)
    return own_bank_snapshot(bank)


@app.post("/api/workflow/banks/{bank}/{action}")
def bank_action(bank: int, action: Literal["sample", "train", "send"], with_decisions: bool = False,
                analyst: Analyst = Depends(require_analyst)):
    own_workflow_bank(bank, analyst)
    if action == "train":
        extra = decisions(bank_number(bank)) if with_decisions else []
        feedback = ({"transaction_ids": np.array([item["transaction_id"] for item in extra], dtype=np.int64),
                     "y": np.array([item["fraud"] for item in extra], dtype=np.int8),
                     "step": np.array([item["step"] for item in extra], dtype=np.int64)} if extra else None)
        workflow.train(bank, feedback)
    elif action == "sample":
        workflow.use_sample(bank_number(bank), bank_alert_ids(bank))
    else:
        workflow.send(bank_number(bank))
    return own_bank_snapshot(bank)


@app.post("/api/workflow/server")
def server_train(admin: CentralAdmin = Depends(require_admin)):
    workflow.blend()
    return room()


@app.get("/api/workflow/banks/{bank}/status")
def own_bank_status(bank: int, analyst: Analyst = Depends(require_analyst)):
    own_workflow_bank(bank, analyst)
    return own_bank_snapshot(bank)


@app.get("/api/admin/overview")
def admin_overview(admin: CentralAdmin = Depends(require_admin)):
    state = room()
    return {"step": state["step"], "banks": state["banks"], "server": state["server"],
            "traffic": state.get("traffic"), "online": sum(b["status"] != "offline" for b in state["banks"])}


# ---- the audit: can a bank lie about its frauds? ----
class AuditRound(BaseModel):
    step: int = Field(44, ge=35, le=49)
    liar: int | None = Field(2, ge=0, le=2)
    lie: int = Field(20, ge=0, le=300)
    checks: int = Field(5, ge=0, le=15)


@app.get("/api/audit")
def audit_state(admin: CentralAdmin = Depends(require_admin)):
    return audit.state()


@app.post("/api/audit")
def audit_run(body: AuditRound, admin: CentralAdmin = Depends(require_admin)):
    return audit.run(body.step, body.liar, body.lie, body.checks)


@app.post("/api/audit/change/{number}")
def audit_change(number: int, admin: CentralAdmin = Depends(require_admin)):
    if not 1 <= number <= len(audit.log.entries):
        raise HTTPException(404, "No such log entry")
    return audit.tamper(number)


@app.get("/api/privacy")
def privacy(epsilon: float = Query(1, ge=0.05, le=10), step: int = Query(44, ge=35, le=49), admin: CentralAdmin = Depends(require_admin)):
    return audit.noise(step, epsilon)


@app.get("/api/formula-trial")
def formula_trial(admin: CentralAdmin = Depends(require_admin)):
    """The stronger teacher and the fifth formula we tried and did not adopt (docs/formula_plan.md)."""
    return read_json("formula_trial.json")


@app.get("/api/second-dataset")
def second_dataset(admin: CentralAdmin = Depends(require_admin)):
    return read_json("second_dataset.json")


@app.get("/api/alerts")
def alerts(analyst: Analyst = Depends(require_analyst)):
    with Session() as db:
        # "right" compares the analyst with the dataset, and only after the analyst has decided
        rows = []
        for a in db.scalars(select(Alert).where(Alert.bank == analyst.bank, Alert.cleared_at.is_(None)).order_by(Alert.id.desc())):
            why = (a.details or {}).get("why_flagged", [])
            top = (why or [None])[0]
            rows.append(a.row() | {"payment_id": scorer.payment_id(a.transaction_id), "top_reason": top})
        return rows


@app.get("/api/alerts/{alert_id}")
def alert(alert_id: int, analyst: Analyst = Depends(require_analyst)):
    with Session() as db:
        a = db.get(Alert, alert_id)
        if a is None or a.bank != analyst.bank or a.cleared_at is not None:
            raise HTTPException(404, "No such alert")
        details = stored_prediction(a) | {"confirm_after": DELAYS[BANKS.index(a.bank)]}
        return a.row() | {"payment_id": scorer.payment_id(a.transaction_id), "details": details}


@app.post("/api/alerts/{alert_id}/investigation")
def investigation_action(alert_id: int, body: InvestigationAction, analyst: Analyst = Depends(require_analyst)):
    with Session() as db:
        a = db.get(Alert, alert_id)
        if a is None or a.bank != analyst.bank or a.cleared_at is not None:
            raise HTTPException(404, "No such alert")
        if a.investigation_status == "Resolved" and body.action != "verification_complete":
            raise HTTPException(409, "This case is resolved.")
        now = datetime.now(timezone.utc).isoformat()
        reason = (body.reason or "").strip()
        if body.action == "open":
            if a.investigation_status == "Pending Review":
                a.investigation_status = "Under Investigation"
            event = "Opened"
        elif body.action == "verify":
            a.investigation_status = "Awaiting Customer Verification"
            event = "Customer verification requested"
        elif body.action == "verification_complete":
            if a.verified_at is not None:
                raise HTTPException(409, "Verification is already marked complete.")
            a.verified_at = datetime.now(timezone.utc)
            a.verified_by = analyst.identity
            a.investigation_status = "Resolved" if a.verdict else "Under Investigation"
            event = "Verification completed"
        else:
            if a.verified_at is None:
                raise HTTPException(409, "Complete bank verification before submitting a final outcome.")
            a.verdict = "fraud" if body.action == "fraud" else "normal"
            a.decision_reason = reason
            a.investigation_status = "Resolved"
            event = "Confirmed fraud" if body.action == "fraud" else "Marked legitimate"
        history = list(a.history or [])
        if not history:
            history.append({"event": "Flagged", "analyst": "FinShield", "timestamp_utc": a.created_at.replace(tzinfo=timezone.utc).isoformat()})
        if body.action != "open" or not any(entry.get("event") == "Opened" for entry in history):
            history.append({"event": event, "analyst": analyst.identity, "timestamp_utc": now, "reason": reason or None})
        if body.action in {"fraud", "legitimate"}:
            a.analyst = analyst.identity
            report = {"alert_id": a.id, "transaction_id": a.transaction_id, "payment_id": scorer.payment_id(a.transaction_id), "bank": a.bank,
                      "risk": a.risk, "decision": a.verdict, "decision_reason": reason,
                      "analyst": analyst.identity, "resolved_at": now,
                      "verified_at": iso_utc(a.verified_at),
                      "verified_by": a.verified_by, "overview": (a.details or {}).get("overview"),
                      "why_flagged": (a.details or {}).get("why_flagged", []), "history": history}
            a.report = report
        elif body.action == "verification_complete" and a.report:
            a.report = a.report | {"verified_at": iso_utc(a.verified_at), "verified_by": analyst.identity,
                                   "history": history}
        a.history = history
        db.commit()
        db.refresh(a)
        return a.row() | {"payment_id": scorer.payment_id(a.transaction_id),
                         "details": stored_prediction(a) | {"confirm_after": DELAYS[BANKS.index(a.bank)]}}


@app.post("/api/alerts/{alert_id}/verdict")
def verdict(alert_id: int, body: Verdict, analyst: Analyst = Depends(require_analyst)):
    return investigation_action(alert_id, InvestigationAction(
        action="fraud" if body.verdict == "fraud" else "legitimate", reason=body.reason), analyst)


@app.get("/api/banks/{bank}/investigation-reports/{alert_id}")
def bank_investigation_report(bank: str, alert_id: int, analyst: Analyst = Depends(require_analyst)):
    bank_name = next((name for name in BANKS if name.split()[0].lower() == bank.lower()), None)
    if bank_name is None or bank_name != analyst.bank:
        raise HTTPException(404, "No such bank")
    with Session() as db:
        a = db.get(Alert, alert_id)
        if a is None or a.bank != bank_name:
            raise HTTPException(404, "No report for this bank and payment")
        if not a.report:
            raise HTTPException(404, "The investigation is not resolved yet")
        return a.report | {"payment_id": scorer.payment_id(a.transaction_id)}


@app.get("/api/banks/{bank}/investigation-reports")
def bank_investigation_reports(bank: str, analyst: Analyst = Depends(require_analyst)):
    bank_name = next((name for name in BANKS if name.split()[0].lower() == bank.lower()), None)
    if bank_name is None or bank_name != analyst.bank:
        raise HTTPException(404, "No such bank")
    with Session() as db:
        rows = db.scalars(select(Alert).where(Alert.bank == analyst.bank, Alert.report.is_not(None)).order_by(Alert.id.desc()))
        return [a.row() | {"payment_id": scorer.payment_id(a.transaction_id), "report": a.report} for a in rows]


@app.delete("/api/alerts")
def clear_alerts(body: ClearCasesRequest, analyst: Analyst = Depends(require_analyst)):
    with Session() as db:
        db.query(Alert).filter(Alert.bank == analyst.bank, Alert.cleared_at.is_(None)).update(
            {Alert.cleared_at: datetime.now(timezone.utc)}, synchronize_session=False)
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
