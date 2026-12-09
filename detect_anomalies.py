"""Success-rate anomaly detection. Baseline = pooled success rate of the same segment over the previous 7 days.
Alert when a one-sided binomial z-score <= -4.5, the drop is >= 8 points and the 2-hour window has >= 40 attempts.
Consecutive flagged windows merge into one incident; method-level alerts suppress overlapping method x bank alerts."""
import sqlite3, pandas as pd, numpy as np, json
Z_THRESH, MIN_N, MIN_DROP, WIN, BASE_H = -4.5, 40, 0.08, 2, 168
con = sqlite3.connect("data/payments.db")
h = pd.read_sql("""SELECT strftime('%Y-%m-%d %H:00', ts) AS hour, method, bank, COUNT(*) AS n, SUM(status='success') AS ok
                   FROM txns GROUP BY hour, method, bank""", con); h["hour"] = pd.to_datetime(h["hour"])
idx = pd.date_range(h.hour.min(), h.hour.max(), freq="h")

def score(df):
    s = df.groupby("hour")[["n", "ok"]].sum().reindex(idx, fill_value=0)
    r = s.rolling(WIN, min_periods=WIN).sum(); r["rate"] = r.ok / r.n.replace(0, np.nan)
    base = s[["n", "ok"]].shift(WIN).rolling(BASE_H, min_periods=72).sum(); r["exp"] = base.ok / base.n
    r["z"] = (r.rate - r.exp) / np.sqrt(r.exp*(1-r.exp)/r.n.replace(0, np.nan))
    r["flag"] = (r.z <= Z_THRESH) & (r.n >= MIN_N) & ((r.exp - r.rate) >= MIN_DROP); return r

def incidents(r, scope, method, bank):
    out, cur = [], None
    for t, row in r.iterrows():
        if row.flag:
            cur = cur or {"scope": scope, "method": method, "bank": bank, "start": t - pd.Timedelta(hours=WIN-1), "min_rate": 1, "min_z": 0, "exp": row.exp}
            cur["end"] = t + pd.Timedelta(hours=1); cur["min_rate"] = min(cur["min_rate"], row.rate); cur["min_z"] = min(cur["min_z"], row.z)
            cur["detected_at"] = cur.get("detected_at", t + pd.Timedelta(hours=1))
        elif cur: out.append(cur); cur = None
    return out + ([cur] if cur else [])

series, found = {}, []
for m in h.method.unique():
    r = score(h[h.method == m]); series[m] = r; found += incidents(r, "method", m, None)
for (m, b), g in h.groupby(["method", "bank"]):
    found += incidents(score(g), "method_bank", m, b)
# keep a method x bank alert only if no method-level alert overlaps it
meth = [i for i in found if i["scope"] == "method"]
keep = meth + [i for i in found if i["scope"] == "method_bank" and not any(
    k["method"] == i["method"] and k["start"] < i["end"] and i["start"] < k["end"] for k in meth)]
keep.sort(key=lambda i: i["start"])
# root-cause: dominant failure reason inside the window
for i in keep:
    q = f"SELECT failure_reason, COUNT(*) c FROM txns WHERE status='failed' AND method='{i['method']}' AND ts>='{i['start']}' AND ts<'{i['end']}'" \
        + (f" AND bank='{i['bank']}'" if i["bank"] else "") + " GROUP BY 1 ORDER BY c DESC LIMIT 1"
    i["top_reason"] = con.execute(q).fetchone()[0]
    i["severity"] = "CRITICAL" if i["min_rate"] < .6 else "HIGH" if i["min_rate"] < .8 else "WARN"
pd.DataFrame(keep).assign(start=lambda d: d.start.astype(str), end=lambda d: d.end.astype(str), detected_at=lambda d: d.detected_at.astype(str)) \
  .to_csv("alerts.csv", index=False)
for i in keep:
    print(f"[{i['severity']}] {i['method']}{'/'+i['bank'] if i['bank'] else ''} success {i['min_rate']*100:.0f}% vs expected {i['exp']*100:.0f}% | {i['start']} -> {i['end']} | top reason: {i['top_reason']} | alert fired {i['detected_at']}")

# ---- dashboard payload ----
daily = pd.read_sql("SELECT date(ts) d, COUNT(*) n, ROUND(100.0*SUM(status='success')/COUNT(*),2) sr FROM txns GROUP BY d", con)
meth_df = pd.read_sql("SELECT method, COUNT(*) n, ROUND(100.0*SUM(status='success')/COUNT(*),2) sr FROM txns GROUP BY method ORDER BY sr DESC", con)
tot = pd.read_sql("SELECT COUNT(*) n, ROUND(100.0*SUM(status='success')/COUNT(*),2) sr, ROUND(SUM(CASE WHEN status='failed' THEN amount END)) fv FROM txns", con).iloc[0]
fr = pd.read_sql("SELECT failure_reason r, COUNT(*) c FROM txns WHERE status='failed' GROUP BY r ORDER BY c DESC", con)
hourly = {m: {"t": [str(t) for t in r.index[WIN:]], "rate": [None if np.isnan(x) else round(x*100, 2) for x in r.rate[WIN:]],
              "exp": [None if np.isnan(x) else round(x*100, 2) for x in r.exp[WIN:]]} for m, r in series.items()}
payload = {"kpi": {"n": int(tot.n), "sr": float(tot.sr), "fv": float(tot.fv), "alerts": len(keep)},
    "daily": daily.to_dict("list"), "methods": meth_df.to_dict("list"), "reasons": fr.to_dict("list"), "hourly": hourly,
    "alerts": [{k: (str(v) if isinstance(v, pd.Timestamp) else (round(float(v), 4) if isinstance(v, (float, np.floating)) else v)) for k, v in i.items()} for i in keep]}
json.dump(payload, open("data/dashboard_data.json", "w"))
