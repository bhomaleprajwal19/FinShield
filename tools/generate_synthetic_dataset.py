"""Generate FinShield's reproducible synthetic transaction dataset (stdlib only)."""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "datasets" / "synthetic"
BANKS = ("Aurora Bank", "Borealis Credit", "Cobalt Trust")
SHARED = "Shared set"
STEPS = 50
ROWS_PER_STEP = 1_000
SHIFT_STEP = 25
FEATURES = [f"local_{i}" for i in range(1, 94)] + [f"agg_{i}" for i in range(1, 73)]
CHANNELS = ("card_present", "ecommerce", "mobile_wallet", "bank_transfer")
CATEGORIES = ("grocery", "fuel", "travel", "electronics", "dining", "clothing", "health", "digital",
              "home", "cash_like", "subscription", "other")


def make_row(rng: random.Random, step: int, row_number: int):
    hour = rng.randrange(24)
    weekday = (step + 1) % 7
    weekend = int(weekday >= 5)
    channel_code = rng.choices(range(4), weights=(48, 25, 19, 8))[0]
    category_code = rng.choices(range(12), weights=(20, 13, 12, 10, 9, 8, 7, 6, 5, 4, 3, 3))[0]
    amount = min(25_000.0, max(1.0, rng.lognormvariate(3.35, 1.0)))
    avg_amount = min(8_000.0, max(1.0, rng.lognormvariate(3.25, .7)))
    account_age = min(5_500.0, max(1.0, rng.gammavariate(3.0, 430.0)))
    balance = min(200_000.0, rng.lognormvariate(7.3, 1.05))
    credit_limit = min(300_000.0, max(500.0, rng.lognormvariate(8.1, .65)))
    tx_1h = rng.poisson(1.0) if hasattr(rng, "poisson") else max(0, round(rng.gauss(1.0, 1.0)))
    tx_24h = tx_1h + max(0, round(rng.gauss(5.0, 2.3)))
    failed = max(0, round(rng.gauss(.12, .4)))
    declines = max(0, round(rng.gauss(.3, .7)))
    merchant_risk = rng.betavariate(1.5, 7.0)
    device_trust = rng.betavariate(7.0, 1.8)
    distance = min(20_000.0, rng.lognormvariate(3.1, 1.2))
    card_present = int(channel_code == 0 and rng.random() < .94)
    cross_border = int(rng.random() < (.055 + .02 * (channel_code == 2)))
    auth_3ds = int(rng.random() < (.62 + .12 * (channel_code == 2)))
    tokenized = int(rng.random() < (.38 + .24 * (channel_code == 1)))
    utilization = min(3.0, amount / max(credit_limit, 1.0))
    amount_vs_usual = math.log1p(amount) - math.log1p(avg_amount)
    segment = rng.randrange(3)
    anomaly_a, anomaly_b = rng.gauss(0, 1), rng.gauss(0, 1)
    pre_score = 1.35 * anomaly_a + .65 * failed + .4 * cross_border + .5 * (1 - device_trust) + .25 * amount_vs_usual + rng.gauss(0, .8)
    post_score = .25 * anomaly_a + 1.45 * anomaly_b + .55 * (channel_code == 2) + .45 * (1 - auth_3ds) + .35 * distance / 1000 + rng.gauss(0, .8)
    fraud_score = pre_score if step < SHIFT_STEP else post_score

    # The first 33 local columns have documented transaction meanings. The
    # remainder add noisy combinations, and the aggregate block models
    # synthetic account, merchant, device, and channel rolling-window signals.
    core = [math.log1p(amount), amount_vs_usual, hour, math.sin(2 * math.pi * hour / 24),
            math.cos(2 * math.pi * hour / 24), weekday, weekend, channel_code, category_code,
            card_present, cross_border, math.log1p(account_age), math.log1p(balance), math.log1p(credit_limit),
            math.log1p(avg_amount), tx_1h, tx_24h, failed, declines, merchant_risk, device_trust,
            math.log1p(distance), auth_3ds, tokenized, utilization, anomaly_a, anomaly_b,
            pre_score, post_score, segment, math.log1p(rng.randrange(12_000)),
            math.log1p(rng.randrange(2_500)), math.log1p(rng.randrange(18_000))]
    local = core[:]
    while len(local) < 93:
        j = len(local)
        local.append(core[j % len(core)] + .35 * core[(j * 7 + 3) % len(core)] + rng.gauss(0, .3))
    aggregate_core = [tx_1h, tx_24h, max(0, round(rng.gauss(18, 5))), failed, declines,
                      max(0, round(rng.gauss(2, 1.5))), max(0, round(rng.gauss(4, 2))),
                      max(0, round(rng.gauss(11, 4))), rng.lognormvariate(2.2, .8),
                      rng.lognormvariate(2.8, .8), rng.lognormvariate(3.3, .8), merchant_risk,
                      device_trust, distance / 1000, utilization, amount_vs_usual, anomaly_a,
                      anomaly_b, pre_score, post_score, segment, category_code, channel_code, cross_border]
    aggregate = aggregate_core[:]
    while len(aggregate) < 72:
        j = len(aggregate)
        aggregate.append(aggregate_core[j % len(aggregate_core)] + .4 * aggregate_core[(j * 5 + 1) % len(aggregate_core)] + rng.gauss(0, .4))

    if rng.random() < .15:
        bank = SHARED
    else:
        probabilities = [.15, .15, .15]
        probabilities[segment] = .70
        r = rng.random()
        bank = BANKS[0] if r < probabilities[0] else BANKS[1] if r < probabilities[0] + probabilities[1] else BANKS[2]
    date = datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(days=step - 1, hours=hour, minutes=rng.randrange(60))
    return {
        "transaction_id": 9_000_000_000_001 + row_number,
        "timestamp_utc": date.isoformat().replace("+00:00", "Z"), "step": step, "bank": bank,
        "customer_id": f"C{rng.randrange(12_000):05d}", "merchant_id": f"M{rng.randrange(2_500):04d}",
        "device_id": f"D{rng.randrange(18_000):05d}", "amount": round(amount, 2), "hour_utc": hour,
        "weekday": weekday, "weekend": weekend, "channel": CHANNELS[channel_code],
        "merchant_category": CATEGORIES[category_code], "card_present": card_present,
        "cross_border": cross_border, "account_age_days": round(account_age, 1),
        "account_balance": round(balance, 2), "credit_limit": round(credit_limit, 2),
        "customer_avg_amount_30d": round(avg_amount, 2), "customer_tx_count_1h": tx_1h,
        "customer_tx_count_24h": tx_24h, "failed_attempts_24h": failed, "declines_7d": declines,
        "merchant_risk_score": round(merchant_risk, 5), "device_trust_score": round(device_trust, 5),
        "distance_from_usual_km": round(distance, 2), "auth_3ds": auth_3ds, "tokenized": tokenized,
        "credit_utilization": round(utilization, 5), "fraud": 0, "fraud_pattern": "none",
        "_score": fraud_score, "_features": local + aggregate,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--seed", type=int, default=20261229)
    parser.add_argument("--rows-per-step", type=int, default=ROWS_PER_STEP)
    args = parser.parse_args()
    if args.rows_per_step < 100:
        parser.error("--rows-per-step must be at least 100")

    args.out.mkdir(parents=True, exist_ok=True)
    upload_dir = args.out / "upload_samples_step44"
    upload_dir.mkdir(parents=True, exist_ok=True)
    master = args.out / "finshield_synthetic_transactions.csv"
    semantic_names = ["transaction_id", "timestamp_utc", "step", "bank", "customer_id", "merchant_id", "device_id",
                      "amount", "hour_utc", "weekday", "weekend", "channel", "merchant_category", "card_present",
                      "cross_border", "account_age_days", "account_balance", "credit_limit", "customer_avg_amount_30d",
                      "customer_tx_count_1h", "customer_tx_count_24h", "failed_attempts_24h", "declines_7d",
                      "merchant_risk_score", "device_trust_score", "distance_from_usual_km", "auth_3ds", "tokenized",
                      "credit_utilization", "fraud", "fraud_pattern"]
    header = semantic_names + FEATURES
    rng = random.Random(args.seed)
    confirmed_to = {BANKS[0]: 43, BANKS[1]: 40, BANKS[2]: 36}
    counts = {"rows": 0, "fraud_rows": 0, "banks": {name: 0 for name in (*BANKS, SHARED)}}
    with master.open("w", newline="", encoding="utf-8") as mf:
        mw = csv.writer(mf)
        mw.writerow(header)
        bank_files = {}
        try:
            for bank, cutoff in confirmed_to.items():
                path = upload_dir / f"{bank.split()[0].lower()}_confirmed_to_step_{cutoff}.csv"
                f = path.open("w", newline="", encoding="utf-8")
                writer = csv.writer(f)
                writer.writerow(header)
                bank_files[bank] = (f, writer, cutoff)
            for step in range(1, STEPS + 1):
                rows = [make_row(rng, step, (step - 1) * args.rows_per_step + i) for i in range(args.rows_per_step)]
                fraud_count = round(args.rows_per_step * .015)
                for row in sorted(rows, key=lambda x: x["_score"])[-fraud_count:]:
                    row["fraud"] = 1
                    row["fraud_pattern"] = "account_takeover" if step < SHIFT_STEP else "remote_purchase_abuse"
                for row in rows:
                    values = [row[name] for name in semantic_names] + [round(v, 6) for v in row["_features"]]
                    mw.writerow(values)
                    counts["rows"] += 1
                    counts["fraud_rows"] += row["fraud"]
                    counts["banks"][row["bank"]] += 1
                    bank_file = bank_files.get(row["bank"])
                    if bank_file and step <= bank_file[2]:
                        bank_file[1].writerow(values)
                print(f"Generated step {step}/{STEPS}", flush=True)
        finally:
            for f, _, _ in bank_files.values():
                f.close()

    manifest = {
        "dataset": "FinShield synthetic card and account transaction dataset", "version": "1.0",
        "seed": args.seed, "rows": counts["rows"], "fraud_rows": counts["fraud_rows"],
        "fraud_rate": counts["fraud_rows"] / counts["rows"], "rows_per_step": args.rows_per_step,
        "steps": STEPS, "fraud_rate_per_step": round(args.rows_per_step * .015) / args.rows_per_step,
        "fraud_shift_step": SHIFT_STEP, "banks": list(BANKS), "partition_counts": counts["banks"],
        "shared_fraction_target": 0.15, "model_features": 165, "synthetic_only": True,
        "master_csv": master.name, "upload_samples_step": 44,
        "confirmed_through": {bank: cutoff for bank, cutoff in confirmed_to.items()},
    }
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
