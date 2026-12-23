"""Builds the offline demo data.

LULU: real figures copied from the SEC's companyconcept API (10-K filings for
FY2019 to FY2025), in $ thousands.
PEER1 to PEER9: INVENTED companies, so the industry panel has something to show
without a connection. They are not based on any real business.
"""
import json
import random
from pathlib import Path

OUT = Path(__file__).parent / "data"
PERIODS = [("2019-02-04", "2020-02-02"), ("2020-02-03", "2021-01-31"), ("2021-02-01", "2022-01-30"),
           ("2022-01-31", "2023-01-29"), ("2023-01-30", "2024-01-28"), ("2024-01-29", "2025-02-02"),
           ("2025-02-03", "2026-02-01")]
FILINGS = [(2019, "2020-03-26", "0001397187-20-000012"), (2020, "2021-03-30", "0001397187-21-000009"),
           (2021, "2022-03-29", "0001397187-22-000014"), (2022, "2023-03-28", "0001397187-23-000012"),
           (2023, "2024-03-21", "0001397187-24-000010"), (2024, "2025-03-27", "0001397187-25-000013"),
           (2025, "2026-03-17", "0001397187-26-000020")]
LULU = {
    "RevenueFromContractWithCustomerExcludingAssessedTax": [3979296, 4401879, 6256617, 8110518, 9619278, 10588126, 11102600],
    "GrossProfit": [2223386, 2463991, 3608565, 4492340, 5609405, 6270811, 6284132],
    "SellingGeneralAndAdministrativeExpense": [1334247, 1609003, 2225034, 2757447, 3397218, 3762379, 4066556],
    "OperatingIncomeLoss": [889110, 819986, 1333355, 1328408, 2132676, 2505697, 2210615],
    "NetIncomeLoss": [645596, 588913, 975322, 854800, 1550190, 1814616, 1579183],
    "NetCashProvidedByUsedInOperatingActivities": [669316, 803336, 1389108, 966463, 2296164, 2272713, 1602477],
    "PaymentsToAcquirePropertyPlantAndEquipment": [283048, 229226, 394502, 638657, 651865, 689232, 680802],
    "InventoryNet": [518513, 647230, 966481, 1447367, 1323602, 1442081, 1700753],
    "Assets": [3281354, 4185215, 4942478, 5607038, 7091941, 7603292, 8456743],
    "AssetsCurrent": [1807938, 2124379, 2614853, 3159453, 4060577, 3980302, 4262701],
    "LiabilitiesCurrent": [620418, 883178, 1405334, 1492198, 1631261, 1839630, 1887548],
    "StockholdersEquity": [1952218, 2558566, 2740046, 3148799, 4232081, 4324047, 4961840],
}
INSTANT = {"InventoryNet", "Assets", "AssetsCurrent", "LiabilitiesCurrent", "StockholdersEquity"}


def to_facts(name, table, filings):
    gaap = {}
    for tag, vals in table.items():
        rows = []
        for i, v in enumerate(vals):
            reach = 2 if tag in INSTANT else 3  # a 10-K shows 2 balance sheets and 3 income statements
            for fy, filed, accn in filings[i:i + reach]:
                row = {"end": PERIODS[i][1], "val": v * 1000, "accn": accn, "fy": fy, "fp": "FY", "form": "10-K", "filed": filed}
                if tag not in INSTANT:
                    row["start"] = PERIODS[i][0]
                rows.append(row)
        gaap[tag] = {"units": {"USD": rows}}
    return {"entityName": name, "facts": {"us-gaap": gaap}}


def invent(n):
    rng = random.Random(n)
    gm, sga, rev = rng.uniform(.36, .58), rng.uniform(.25, .38), rng.uniform(9e5, 8e6)
    inv_days, turn, eq = rng.uniform(75, 150), rng.uniform(1.0, 1.7), rng.uniform(.33, .6)
    t = {k: [] for k in LULU}
    for _ in PERIODS:
        rev *= 1 + rng.gauss(.035, .05)
        g, s = gm + rng.gauss(0, .012), sga + rng.gauss(0, .01)
        ni, assets = rev * (g - s) * .75, rev / turn
        cur = assets * .5
        for k, v in zip(LULU, [rev, rev * g, rev * s, rev * (g - s), ni, ni * rng.uniform(.9, 1.5), rev * rng.uniform(.02, .05),
                               rev * (1 - g) * inv_days * rng.uniform(.93, 1.07) / 364, assets, cur, cur / rng.uniform(1.3, 2.4), assets * eq]):
            t[k].append(round(v))
    return to_facts(f"Invented Peer {n}", t, [(fy, filed, f"0000000000-{fy - 1999}-{n:06d}") for fy, filed, _ in FILINGS])


OUT.mkdir(exist_ok=True)
tick = {"LULU": {"cik": 1397187, "name": "lululemon athletica inc."}}
(OUT / "facts-1397187.json").write_text(json.dumps(to_facts("lululemon athletica inc.", LULU, FILINGS)))
(OUT / "profile-1397187.json").write_text(json.dumps({"name": "lululemon athletica inc.", "sic": "2300",
                                                      "sicDescription": "Apparel and other finished products", "docs": {}}))
for n in range(1, 10):
    tick[f"PEER{n}"] = {"cik": n, "name": f"Invented Peer {n}"}
    (OUT / f"facts-{n}.json").write_text(json.dumps(invent(n)))
(OUT / "tickers.json").write_text(json.dumps(tick))
