"""Generate SIMULATED payment transactions (seeded) with 3 injected incidents + 1 decoy dip."""
import numpy as np, pandas as pd, sqlite3, os
rng = np.random.default_rng(42)
DAYS, START = 60, pd.Timestamp("2026-09-01")
METHODS = {"UPI": (.55, .94), "Card": (.25, .91), "Netbanking": (.12, .89), "Wallet": (.08, .96)}
BANKS = {"HDFC": .30, "SBI": .30, "ICICI": .20, "Axis": .12, "Kotak": .08}
HOUR_W = np.array([1,.6,.4,.3,.3,.5,1,2,3,4,4.5,5,5,4.5,4.5,5,5.5,6,7,8,8,7,4,2], float); HOUR_W /= HOUR_W.sum()
# (name, day, start_hr, end_hr, method or None, bank or None, success_prob, reason)
INCIDENTS = [("HDFC card issuer outage", 17, 14, 17, "Card", "HDFC", .50, "issuer_downtime"),
             ("UPI timeout spike", 34, 19, 21, "UPI", None, .72, "timeout"),
             ("SBI netbanking downtime", 49, 10, 16, "Netbanking", "SBI", .35, "bank_downtime")]
DECOY = (26, "Card", -.03)  # whole-day 3pt card dip: normal variation, should NOT alert
REASONS = ["insufficient_funds","user_dropped","risk_declined","timeout","bank_error"]; RW = [.35,.25,.15,.15,.10]

def build(path="data/payments.db"):
    frames = []
    for d in range(DAYS):
        day = START + pd.Timedelta(days=d)
        n = int(rng.normal(15000, 600) * (1.08 if day.dayofweek >= 5 else 1))
        hrs = rng.choice(24, n, p=HOUR_W)
        ts = day + pd.to_timedelta(hrs*3600 + rng.integers(0, 3600, n), unit="s")
        m = rng.choice(list(METHODS), n, p=[v[0] for v in METHODS.values()])
        b = rng.choice(list(BANKS), n, p=list(BANKS.values()))
        p = np.array([METHODS[x][1] for x in m]) + rng.normal(0, .003)
        if d == DECOY[0]: p = np.where(m == DECOY[1], p + DECOY[2], p)
        reason_override = np.full(n, "", dtype=object)
        for _, di, h0, h1, im, ib, ps, rs in INCIDENTS:
            if d == di:
                hit = (hrs >= h0) & (hrs < h1) & ((m == im) if im else True) & ((b == ib) if ib else True)
                p = np.where(hit, ps, p); reason_override[hit] = rs
        ok = rng.random(n) < p
        reason = rng.choice(REASONS, n, p=RW).astype(object)
        reason = np.where(reason_override != "", reason_override, reason)
        amt = np.round(rng.lognormal(6.6, 1.0, n), 2)
        frames.append(pd.DataFrame({"ts": ts, "method": m, "bank": b, "amount": amt,
            "status": np.where(ok, "success", "failed"), "failure_reason": np.where(ok, None, reason)}))
    df = pd.concat(frames, ignore_index=True).sort_values("ts").reset_index(drop=True)
    df.insert(0, "txn_id", ["TXN%07d" % i for i in range(len(df))]); df["ts"] = df["ts"].dt.strftime("%Y-%m-%d %H:%M:%S")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path): os.remove(path)
    con = sqlite3.connect(path); df.to_sql("txns", con, index=False)
    con.execute("CREATE INDEX ix_ts ON txns(ts)"); con.commit(); con.close()
    return len(df)
if __name__ == "__main__": print("rows:", build())
