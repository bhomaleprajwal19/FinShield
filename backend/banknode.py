"""One bank as its own program. It loads only its own file and the shared payments.

    venv/bin/python backend/banknode.py aurora --port 8011

It listens on this computer only and has no login: it is for the demonstration, not for a real network.
"""
import argparse

import numpy as np
import uvicorn
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from bank import SPLIT, Bank, Problem, load, short_name
from wire import pack, unpack

NAMES = [short_name(k) for k in range(3)]


def make_app(bank):
    app = FastAPI(title=f"FinShield bank: {NAMES[bank.k]}")

    @app.exception_handler(Problem)
    def problem(_, error):
        return JSONResponse({"detail": str(error)}, status_code=400)

    def state():
        return bank.state() | {"step": bank.step, "number": bank.k}

    def binary(raw):
        return Response(raw, media_type="application/octet-stream")

    @app.get("/state")
    def look():
        return state()

    @app.post("/reset")
    def reset(step: int):
        bank.reset(step)
        return state()

    @app.get("/sample.csv")
    def sample_csv():
        return Response(bank.sample_csv(), media_type="text/csv")

    @app.post("/sample")
    async def sample(request: Request):
        raw = await request.body()
        excluded = unpack(raw)["transaction_ids"] if raw else ()
        bank.use_sample(excluded)
        return state()

    @app.post("/file")
    async def file(request: Request, name: str = "Your file"):
        raw = await request.body()
        await run_in_threadpool(bank.upload, name, raw)
        return state()

    @app.post("/train")
    async def train(request: Request):
        raw = await request.body()
        extra = unpack(raw) if raw else None
        await run_in_threadpool(bank.train, extra)
        return state()

    @app.get("/teacher.json")
    def teacher():
        return Response(bank.model_file(), media_type="application/json")

    @app.post("/send")
    def send():
        answers, report = bank.send()
        return binary(pack(answers=answers, report=report))

    @app.post("/answer")
    async def answer(request: Request):
        x = unpack(await request.body())["x"]
        return binary(pack(p=await run_in_threadpool(bank.answer, x)))

    @app.post("/exam")
    async def exam(request: Request):
        got = unpack(await request.body())
        students = [got["ours"].tobytes(), got["plain"].tobytes()]
        return binary(pack(**await run_in_threadpool(bank.exam, students, got["own_trust"])))

    return app


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("bank", choices=NAMES)
    args.add_argument("--port", type=int, required=True)
    a = args.parse_args()
    k = NAMES.index(a.bank)
    own = SPLIT / f"{a.bank}.npz"
    if not own.exists():
        raise SystemExit("The bank files are missing. Run: venv/bin/python ml/split_banks.py")
    uvicorn.run(make_app(Bank(k, load(own), load(SPLIT / "shared.npz"))), host="127.0.0.1", port=a.port, log_level="warning")
