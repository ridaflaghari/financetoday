"""Builds data/baskets.json: an industry basket and a ranked peer list for every company.

    pip install pandas scikit-learn
    python tools/build_baskets.py equities.bz2 company_tickers.json

equities.bz2          github.com/JerBouma/FinanceDatabase, compression folder (MIT licence)
company_tickers.json  sec.gov/files/company_tickers.json

Companies are keyed by CIK, the SEC's permanent number, so a ticker change never
breaks a basket. Peers are ranked by how alike the business descriptions are,
with a penalty for a large gap in size.
"""
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer

KEEP = 24
TIERS = ["Nano Cap", "Micro Cap", "Small Cap", "Mid Cap", "Large Cap", "Mega Cap"]
# Checked by hand: finer than the general industry labels
CURATED = {
    "Apparel brands": ["LULU", "NKE", "UAA", "COLM", "VFC", "RL", "PVH", "LEVI", "KTB", "GIII", "OXM", "CRI", "TPR"],
    "Apparel retail": ["GAP", "ANF", "AEO", "URBN", "BKE", "BURL", "ROST", "TJX", "VSXY", "BOOT", "ZUMZ", "TLYS"],
    "Footwear": ["DECK", "CROX", "SHOO", "WWW", "CAL", "GCO", "SHOE", "NKE", "BOOT"],
}
SHELL = re.compile(r"acquisition|blank check|\btrust units\b|\betf\b|\bfund\b", re.I)


def read_tickers(path):
    if path.endswith(".parquet"):
        d = pd.read_parquet(path)[["cik", "ticker", "name"]]
    else:
        d = pd.DataFrame(json.loads(Path(path).read_text()).values()).rename(columns={"cik_str": "cik", "title": "name"})
    d["cik"] = d["cik"].astype(int)
    d["t"] = d["ticker"].str.upper()
    return d


def main(equities, tickers):
    f = pd.read_csv(equities, compression="bz2", low_memory=False)
    f = f[f.symbol.notna() & f.industry.notna()]
    f["t"] = f.symbol.str.upper()
    f = f[~f.t.str.contains(".", regex=False)].drop_duplicates("t")
    d = read_tickers(tickers).merge(f[["t", "industry", "market_cap", "summary"]], on="t").drop_duplicates("cik").reset_index(drop=True)
    d["tier"] = d.market_cap.map({t: i for i, t in enumerate(TIERS)}).fillna(1).astype(int)
    d["shell"] = d.name.str.contains(SHELL) | d.summary.fillna("").str.contains("blank check|special purpose acquisition", case=False)
    d["shell"] &= d.industry.isin(["Capital Markets", "Payments & Specialty Finance"])
    vec = TfidfVectorizer(stop_words="english", sublinear_tf=True, min_df=3, max_df=0.2, ngram_range=(1, 2), max_features=120000)
    x = vec.fit_transform(d.summary.fillna("") + " " + d.industry)

    names = sorted(d.industry.unique()) + list(CURATED)
    ids = {n: i for i, n in enumerate(names)}
    out = {}
    for industry, g in d.groupby("industry"):
        rows = g.index.to_numpy()
        sims = (x[rows] @ x[rows].T).toarray()
        tier = g.tier.to_numpy()
        usable = ~g.shell.to_numpy()
        for a, row in enumerate(rows):
            score = sims[a] - 0.07 * np.abs(tier - tier[a]) - 0.5 * (usable != usable[a])
            score[a] = -9
            best = np.argsort(-score)[:KEEP]
            out[int(d.cik[row])] = [ids[industry], int(tier[a]), [int(d.cik[rows[b]]) for b in best]]

    cik = read_tickers(tickers).drop_duplicates("t").set_index("t").cik.to_dict()
    for name, members in CURATED.items():
        members = [int(cik[t]) for t in members if t in cik]
        for m in members:
            if m in out and names[out[m][0]] not in CURATED:
                out[m] = [ids[name], out[m][1], [o for o in members if o != m]]
    path = Path(__file__).resolve().parent.parent / "data" / "baskets.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"names": names, "companies": out}, separators=(",", ":")))
    print(f"{len(out)} companies in {len(names)} baskets, {path.stat().st_size / 1e6:.1f} MB")
    return d, out, names


if __name__ == "__main__":
    main(*sys.argv[1:3])
