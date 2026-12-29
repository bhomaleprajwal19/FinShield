"""Run from the project folder: venv/bin/python -m pytest tests -q"""
import os
import sys
import tempfile
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "ml"), str(ROOT / "backend")]
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"

import trust  # noqa: E402


@pytest.mark.case("TC01", "Trust follows recent frauds",
                  "10 fresh frauds, 10 old ones, 2 fresh ones", "Most trust for 10 fresh, least for old")
def test_recent_experience_earns_trust():
    frauds = np.zeros((3, 50))
    frauds[0, 40], frauds[1, 32], frauds[2, 40] = 10, 10, 2
    t = trust.bank_trust(frauds, now=41)
    assert t.sum() == pytest.approx(1)
    assert t[0] > t[2] > t[1]           # recent and many, recent and few, old


@pytest.mark.case("TC02", "Unconfirmed frauds are ignored",
                  "99 frauds of the current step", "Trust stays equal")
def test_unconfirmed_labels_do_not_count():
    frauds = np.zeros((3, 50))
    frauds[:, 30], frauds[1, 41:] = 5, 99      # bank 1 has nothing confirmed for the current step or later
    assert trust.bank_trust(frauds, now=41) == pytest.approx([1 / 3] * 3)


@pytest.mark.case("TC03", "Weights per payment",
                  "One sure bank, two that guess", "The sure bank weighs most; weights add up to 100%")
def test_each_transaction_gets_its_own_weights():
    p = np.array([[0.99, 0.5], [0.5, 0.99], [0.5, 0.5]])
    w = trust.transaction_weights(p, np.full(3, 1 / 3))
    assert w.sum(0) == pytest.approx([1, 1])
    assert w[0, 0] > w[1, 0] and w[1, 1] > w[0, 1]


@pytest.mark.case("TC04", "Importance of lessons",
                  "A calm, a fraud-like and a disputed payment", "Fraud-like and disputed ones count more")
def test_fraud_like_and_disputed_lessons_count_more():
    p = np.array([[0.0, 0.9, 0.9], [0.0, 0.9, 0.1], [0.0, 0.9, 0.5]])
    calm, fraud, disputed = trust.lesson_importance(p, p.mean(0), np.full(3, 40), now=41)
    assert fraud > calm and disputed > calm


@pytest.mark.case("TC05", "No look into the future",
                  "1,000 frauds that are not confirmed yet", "Trust does not change")
def test_slow_banks_never_use_future_labels():
    simulate = pytest.importorskip("simulate")
    replay = simulate.Replay.__new__(simulate.Replay)
    replay.frauds = np.ones((3, 50))
    before = replay.trust_at(43, [1, 4, 8])
    replay.frauds[0, 43:], replay.frauds[1, 40:], replay.frauds[2, 36:] = 1000, 1000, 1000   # still unconfirmed
    assert replay.trust_at(43, [1, 4, 8]) == pytest.approx(before)


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient
    import app
    return TestClient(app.app)


@pytest.mark.case("TC06", "From payment to decision",
                  "Every payment of the demo menu", "Risky ones become alerts; the truth stays hidden until the decision")
def test_payment_becomes_alert_and_verdict(client):
    client.delete("/api/alerts")
    answers = [client.post("/api/score", json={"transaction_id": t["transaction_id"]}).json() for t in client.get("/api/transactions").json()]
    assert {a["decision"] for a in answers} == {"approve", "check", "hold"}
    for a in answers:
        mixed = a["own_share"] * (a["own_teacher"] or 0) + (1 - a["own_share"]) * a["student"]
        assert a["risk"] == pytest.approx(mixed, abs=2e-3)
    alerts = client.get("/api/alerts").json()
    assert len(alerts) == sum(a["decision"] != "approve" for a in answers)
    assert client.get(f"/api/alerts/{alerts[0]['id']}").json()["truth"] is None          # hidden before the verdict
    after = client.post(f"/api/alerts/{alerts[0]['id']}/verdict", json={"verdict": "fraud"}).json()
    assert after["verdict"] == "fraud" and after["truth"] in ("fraud", "normal")


@pytest.mark.case("TC07", "Incomplete payment",
                  "1 of 165 details; an unknown number", "Refused with error 422 or 404")
def test_new_transaction_needs_all_features(client):
    from scoring import FEATURES
    assert client.post("/api/score", json={"features": {"local_1": 1}}).status_code == 422
    assert client.post("/api/score", json={"features": dict.fromkeys(FEATURES, 0.0)}).status_code == 200
    assert client.post("/api/score", json={"transaction_id": 1}).status_code == 404


def wait(client, busy):
    import time
    for _ in range(300):
        state = client.get("/api/workflow").json()
        if not busy(state):
            return state
        time.sleep(0.2)
    raise AssertionError("training took too long")


@pytest.mark.case("TC08", "Whole training round",
                  "Data of three banks, step 44", "Three teachers, one student; every blend equals the formula")
def test_banks_train_and_server_blends(client):
    import app
    assert client.post("/api/workflow", json={"step": 44}).json()["server"]["status"] == "waiting"
    assert client.post("/api/workflow/server").status_code == 400                     # nobody has sent anything yet
    assert client.post("/api/workflow/banks/0/train").status_code == 400              # no file yet
    csv = client.get("/api/workflow/banks/0/sample.csv").content                      # Aurora uploads its file by hand
    assert client.post("/api/workflow/banks/0/file?name=aurora.csv", content=csv).status_code == 200
    for k in (1, 2):
        client.post(f"/api/workflow/banks/{k}/sample")
    for k, last in enumerate((43, 40, 36)):                                           # no label arrives early
        assert client.get("/api/workflow").json()["banks"][k]["file"]["last_step"] <= last
        assert client.post(f"/api/workflow/banks/{k}/train").status_code == 200
        state = wait(client, lambda s: s["banks"][k]["status"] == "training")
        assert state["banks"][k]["status"] == "trained" and state["banks"][k]["trees"] == 200
        client.post(f"/api/workflow/banks/{k}/send")
    assert "fraud" not in str(state["banks"][0]["letter"]["answers"])
    assert client.post("/api/workflow/server").status_code == 200
    result = wait(client, lambda s: s["server"]["status"] == "working")["server"]["result"]
    assert sum(b["trust"] for b in result["trust"]["banks"]) == pytest.approx(1, abs=1e-3)
    for e in result["examples"]:
        assert e["blend"] == pytest.approx(sum(a * w for a, w in zip(e["answers"], e["weights"])), abs=1e-3)
        first = result["examples"][0]
        product = lambda r: r["fraud_factor"] * r["dispute_factor"] * r["recent_factor"]
        assert e["times"] == pytest.approx(product(e) / product(first), rel=0.05)
    assert result["exam"]["methods"]["finshield"]["caught"] <= result["exam"]["frauds"]
    assert app.workflow.data["y"][app.workflow.data["owner"] == 3].max() == -1        # the server has no labels


@pytest.mark.case("TC09", "Bad files",
                  "Empty, wrong columns, not text, future labels", "Refused with a clear message")
def test_bad_files_get_a_clear_answer(client):
    client.post("/api/workflow", json={"step": 44})
    send = lambda text: client.post("/api/workflow/banks/0/file", content=text)
    for text in (b"", b"a,b\n1,2\n", b"\xff\xfe\x00"):
        assert send(text).status_code == 400
    good = client.get("/api/workflow/banks/0/sample.csv").text.splitlines()
    future = good[1].split(",")
    future[1] = "44"
    assert "step 44" in send("\n".join([*good, ",".join(future)])).json()["detail"]


@pytest.mark.case("TC10", "Payment list and file check",
                  "Aurora, step 44; a file with 60 payments", "Riskiest first; 60 answers; looking creates no alert")
def test_payment_list_and_file_check(client):
    day = client.get("/api/payments?bank=0&step=44").json()
    risks = [p["risk"] for p in day["payments"]]
    assert risks == sorted(risks, reverse=True) and "truth" not in str(day["payments"][0])
    assert all(lv["caught"] + lv["false_alarms"] == lv["reviewed"] for lv in day["levels"])
    before = len(client.get("/api/alerts").json())
    assert client.get(f"/api/transactions/{day['payments'][0]['transaction_id']}").json()["decision"] == day["payments"][0]["decision"]
    assert len(client.get("/api/alerts").json()) == before                            # looking does not create an alert
    sample = client.get("/api/check-file/sample.csv").content
    assert len(client.post("/api/check-file", content=sample).json()) == 60


@pytest.mark.case("TC11", "Learning from analysts",
                  "Three decisions on step 43 at Cobalt", "Used in round 44, not in round 43")
def test_analyst_decisions_speed_up_learning(client):
    """Cobalt needs 8 steps to confirm. An analyst's decision on step 43 already counts in round 44."""
    client.delete("/api/alerts")
    client.post("/api/workflow", json={"step": 44})
    held = [p for p in client.get("/api/payments?bank=2&step=43").json()["payments"] if p["decision"] == "hold"][:3]
    for p in held:
        alert = client.post("/api/score", json={"transaction_id": p["transaction_id"]}).json()["alert_id"]
        client.post(f"/api/alerts/{alert}/verdict", json={"verdict": "fraud"})
    assert [b["decisions"] for b in client.get("/api/workflow").json()["banks"]] == [0, 0, len(held)]
    client.post("/api/workflow/banks/2/sample")
    client.post("/api/workflow/banks/2/train?with_decisions=true")
    bank = wait(client, lambda s: s["banks"][2]["status"] == "training")["banks"][2]
    assert bank["learned_decisions"] == len(held)
    assert {f["step"]: f["count"] for f in bank["letter"]["frauds"]}[43] == len(held)
    client.post("/api/workflow", json={"step": 43})                                   # one step earlier the decisions are in the future
    assert client.get("/api/workflow").json()["banks"][2]["decisions"] == 0


@pytest.mark.case("TC12", "Sliders on the research page",
                  "Equal banks, then different delays", "Equal trust, then most trust for the fastest bank")
def test_sliders_use_the_real_formulas(client):
    same = {"frauds": [20, 20, 20], "delays": [1, 1, 1], "answers": [0.5, 0.5, 0.5], "age": 0}
    r = client.post("/api/try", json=same).json()
    assert r["trust"] == pytest.approx([1 / 3] * 3) and r["blend"] == pytest.approx(0.5)
    r = client.post("/api/try", json=same | {"delays": [8, 4, 1], "answers": [0.9, 0.2, 0.1], "age": 4}).json()
    assert r["trust"][2] > r["trust"][1] > r["trust"][0]
    assert r["times"] == pytest.approx(r["fraud_factor"] * r["dispute_factor"] * r["recent_factor"], rel=1e-3)
    assert client.post("/api/try", json=same | {"answers": [2, 0, 0]}).status_code == 422


@pytest.mark.case("TC13", "Audit catches a lying bank",
                  "Honest reports, a lie of 200 frauds, more or fewer checks", "Honest banks are never caught; bigger lies and more checks raise the chance")
def test_audit_finds_lies_but_never_blames_honest_banks():
    real = np.zeros(50)
    real[30:36] = 10
    small, big = real.copy(), real.copy()
    small[40:43], big[40:43] = 5, 200
    assert trust.catch_chance(real, real, now=43) == 0
    assert trust.catch_chance(small, real, now=43, checks=1) < trust.catch_chance(small, real, now=43) < trust.catch_chance(big, real, now=43)
    assert trust.catch_chance(big, real, now=43) > 0.999


@pytest.mark.case("TC14", "An audit round on the website",
                  "Cobalt claims 200 frauds per step; 5 cases are opened", "Cobalt falls to 0% trust; the others share the rest")
def test_audit_round(client):
    r = client.post("/api/audit", json={"liar": 2, "lie": 200, "checks": 5}).json()
    cobalt = r["banks"][2]
    assert cobalt["claimed"] != cobalt["real"] and cobalt["caught"] and cobalt["trust_claimed"] > 0.5
    assert cobalt["trust_audited"] == pytest.approx(0, abs=1e-3) and sum(b["trust_audited"] for b in r["banks"]) == pytest.approx(1, abs=1e-3)
    honest = client.post("/api/audit", json={"liar": None, "checks": 15}).json()
    assert not any(b["caught"] for b in honest["banks"])


@pytest.mark.case("TC15", "The log cannot be changed in secret",
                  "One number in an old log entry is changed", "The check names that entry")
def test_changed_log_is_noticed(client):
    assert client.post("/api/audit", json={}).json()["broken"] is None
    assert client.post("/api/audit/change/2").json()["broken"] == 2
    assert client.post("/api/audit/change/99").status_code == 404


@pytest.fixture(scope="module")
def bank_programs():
    """The three banks as three real programs on free ports."""
    import socket
    import subprocess
    import time

    import split_banks
    split_banks.main()
    ports, programs = [], []
    for name in ("aurora", "borealis", "cobalt"):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            ports.append(s.getsockname()[1])
        programs.append(subprocess.Popen([sys.executable, str(ROOT / "backend" / "banknode.py"), name, "--port", str(ports[-1])]))
    for port in ports:
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.2)
    yield [f"http://127.0.0.1:{p}" for p in ports], programs
    for p in programs:
        p.kill()
        p.wait()


def run_round(workflow, banks=(0, 1, 2)):
    import time

    def wait_while(busy):
        for _ in range(600):
            state = workflow.state()
            if not busy(state):
                return state
            time.sleep(0.2)
        raise AssertionError("training took too long")

    workflow.start(44)
    for k in banks:
        workflow.use_sample(k)
        workflow.train(k)
        wait_while(lambda s: s["banks"][k]["status"] == "training")
        workflow.send(k)
    workflow.blend()
    state = wait_while(lambda s: s["server"]["status"] == "working")
    assert state["server"]["status"] == "done", state["server"]
    result = dict(state["server"]["result"])
    result.pop("seconds")
    return result, state


@pytest.mark.case("TC16", "Banks as separate programs",
                  "One round with three bank programs, and one inside a single program", "The same result; no bank label reaches the server before the exam")
def test_separate_bank_programs_give_the_same_result(bank_programs):
    from workflow import Workflow
    urls, _ = bank_programs
    together, apart = Workflow(), Workflow(urls)
    assert apart.data is None and "y" not in apart.shared                # the server has no bank file and no label
    expected, _ = run_round(together)
    got, state = run_round(apart)
    assert got == expected
    sent = [m for m in state["traffic"] if m["to"] == "Central server"]
    assert [m["from"] for m in sent[:3]] == ["Aurora Bank", "Borealis Credit", "Cobalt Trust"]


@pytest.mark.case("TC17", "A bank is switched off",
                  "Cobalt's program is stopped", "The server continues with two banks; Cobalt has trust 0")
def test_round_without_a_bank(bank_programs):
    from workflow import Problem, Workflow
    urls, programs = bank_programs
    programs[2].kill()
    programs[2].wait()
    workflow = Workflow(urls)
    result, state = run_round(workflow, banks=(0, 1))
    assert state["banks"][2]["status"] == "offline" and result["offline"] == ["Cobalt Trust"]
    assert result["trust"]["banks"][2]["trust"] == 0
    assert sum(b["trust"] for b in result["trust"]["banks"]) == pytest.approx(1, abs=1e-3)
    assert all(e["answers"][2] is None for e in result["examples"])
    with pytest.raises(Problem, match="not reachable"):
        workflow.use_sample(2)
