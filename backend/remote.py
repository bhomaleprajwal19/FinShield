"""The website's side of a bank that runs as its own program. Same methods as bank.Bank, over HTTP."""
import json
import urllib.error
import urllib.parse
import urllib.request

import numpy as np

from bank import Problem
from scoring import BANKS
from wire import pack, unpack

# never send bank traffic through a proxy set in the environment
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SERVER = "Central server"


class RemoteBank:
    def __init__(self, k, url, log):
        self.k, self.name, self.url, self.log = k, BANKS[k], url.rstrip("/"), log
        self.step = 44

    def call(self, path, body=None, method="POST", timeout=600):
        request = urllib.request.Request(self.url + path, data=body, method=method, headers={"Content-Type": "application/octet-stream"})
        try:
            with HTTP.open(request, timeout=timeout) as answer:
                return answer.read()
        except urllib.error.HTTPError as error:
            try:
                detail = json.loads(error.read())["detail"]
            except (ValueError, KeyError):
                detail = f"{self.name} answered with error {error.code}"
            raise Problem(detail) from None
        except OSError:
            raise Problem(f"{self.name} is not reachable. Is its program running?") from None

    def state(self):
        try:
            info = json.loads(self.call("/state", method="GET", timeout=5))
            if info["number"] != self.k:
                raise Problem(f"The address of {self.name} leads to another bank.")
            if info["step"] != self.step:          # the program was restarted: bring it to the step we are living in
                info = json.loads(self.call(f"/reset?step={self.step}"))
        except Problem:
            return {"status": "offline", "trees": 0}
        return info

    def reset(self, step):
        self.step = step
        try:
            self.call(f"/reset?step={step}", timeout=5)
        except Problem:
            pass                                    # offline: state() brings it up to date when it is back

    def sample_csv(self):
        return self.call("/sample.csv", method="GET").decode()

    def use_sample(self, excluded_ids=()):
        body = pack(transaction_ids=np.asarray(list(excluded_ids), dtype=np.int64)) if excluded_ids else b""
        self.call("/sample", body)

    def upload(self, name, raw):
        self.call("/file?name=" + urllib.parse.quote(name), raw)

    def train(self, extra=None):
        # Only identifiers and verified labels cross to the bank process. It resolves
        # the identifiers against its local rows and keeps feature vectors there.
        body = b"" if extra is None else pack(transaction_ids=extra["transaction_ids"], y=extra["y"], step=extra["step"])
        self.call("/train", body)
        if extra is not None:
            self.log(SERVER, self.name, f"{len(extra['y'])} verified outcome IDs and labels", len(body))

    def model_file(self):
        return self.call("/teacher.json", method="GET")

    def send(self):
        raw = self.call("/send")
        got = unpack(raw)
        self.log(self.name, SERVER, f"Answers on {len(got['answers']):,} shared payments, and fraud counts per step", len(raw))
        return got["answers"], got["report"]

    def answer(self, x):
        body = pack(x=x)
        self.log(SERVER, self.name, f"{len(x):,} practice payments", len(body))
        raw = self.call("/answer", body)
        self.log(self.name, SERVER, "Answers on the practice payments", len(raw))
        return unpack(raw)["p"]

    def exam(self, students, own_trust):
        body = pack(ours=np.frombuffer(students[0], np.uint8), plain=np.frombuffer(students[1], np.uint8), own_trust=np.array(own_trust))
        self.log(SERVER, self.name, "The student model (and the equal-trust one, to compare)", len(body))
        raw = self.call("/exam", body)
        self.log(self.name, SERVER, "Demonstration exam only: risk and true answer of this step's payments", len(raw))
        return unpack(raw)
