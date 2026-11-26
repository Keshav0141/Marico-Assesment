"""Data access layer over the 7-sheet workbook (stand-in for the DMS / order system)."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
WORKBOOK = ROOT / "data" / "Marico_CaseStudy_Data_Full.xlsx"
# Serverless hosts (Vercel) only allow writes under /tmp; records written there are ephemeral.
OUTPUTS = Path("/tmp/marico-outputs") if os.environ.get("VERCEL") else ROOT / "outputs"
REF_DATE = date(2026, 11, 26)

LANG_CODES = {"Hindi": "hi-IN", "English": "en-IN", "Tamil": "ta-IN", "Gujarati": "gu-IN", "Marathi": "mr-IN",
              "Telugu": "te-IN", "Kannada": "kn-IN", "Malayalam": "ml-IN", "Bengali": "bn-IN", "Odia": "or-IN",
              "Assamese": "as-IN"}


@dataclass
class Store:
    retailers: pd.DataFrame
    prefs: pd.DataFrame
    products: pd.DataFrame
    history: pd.DataFrame
    inventory: pd.DataFrame
    scenarios: pd.DataFrame

    # ------------------------------------------------------------------ lookups
    def retailer(self, rid: str) -> dict:
        r = self.retailers.loc[rid].to_dict() | self.prefs.loc[rid].to_dict()
        r["Retailer_ID"] = rid
        return r

    def product(self, sku: str) -> dict | None:
        if sku not in self.products.index:
            return None
        d = self.products.loc[sku].to_dict()
        d["SKU_ID"] = sku
        return d

    def stock(self, distributor_id: str, sku: str) -> tuple[int, str]:
        try:
            row = self.inventory.loc[(distributor_id, sku)]
            return int(row.Available_Stock_Units), str(row.Stock_Status)
        except KeyError:
            return 0, "Not listed"

    def history_for(self, rid: str) -> pd.DataFrame:
        return self.history[self.history.Retailer_ID == rid]

    def product_label(self, sku: str) -> str:
        p = self.products.loc[sku]
        return f"{p.Product_Name} {p.Pack_Size}"

    def search(self, query: str, distributor_id: str | None = None, limit: int = 8) -> list[dict]:
        """Fuzzy catalogue search over brand / name / pack / category. Returns every
        plausible match so the agent can disambiguate (e.g. 'Parachute small bottle')."""
        toks = [t for t in re.split(r"[^a-z0-9]+", query.lower()) if t]
        syn = {"oil": ["oil"], "coconut": ["coconut", "parachute"], "serum": ["serum", "livon"], "gel": ["gel"],
               "deo": ["deodorant"], "deodorant": ["deodorant"], "oats": ["oats"], "amla": ["amla", "nihar"],
               "gold": ["gold"], "litre": ["l"], "liter": ["l"], "ltr": ["l"], "kg": ["kg"]}
        scored = []
        for sku, p in self.products.iterrows():
            hay = f"{p.Brand} {p.Product_Name} {p.Pack_Size} {p.Category} {p.Selling_Unit}".lower()
            hay_toks = set(re.split(r"[^a-z0-9]+", hay)) | {p.Pack_Size.lower().replace(" ", "")}
            score = 0
            for t in toks:
                alts = syn.get(t, [t])
                if any(a in hay_toks for a in alts):
                    score += 2
                elif any(a in hay for a in alts) and len(t) > 2:
                    score += 1
            if score:
                scored.append((score, sku))
        scored.sort(key=lambda x: (-x[0], x[1]))
        best = scored[0][0] if scored else 0
        out = []
        for s, sku in scored:
            if s < best - 1 or len(out) >= limit:
                continue
            out.append(self.catalogue_entry(sku, distributor_id))
        return out

    def catalogue_entry(self, sku: str, distributor_id: str | None) -> dict:
        p = self.products.loc[sku]
        d = {"sku_id": sku, "brand": p.Brand, "name": p.Product_Name, "pack_size": p.Pack_Size,
             "selling_unit": p.Selling_Unit, "billing_price_inr": int(p.Distributor_Billing_Price_INR),
             "mrp_inr": int(p.MRP_INR), "category": p.Category}
        if distributor_id:
            units, status = self.stock(distributor_id, sku)
            d |= {"available_units": units, "stock_status": status}
        return d


@lru_cache(maxsize=1)
def load_store(path: str = str(WORKBOOK)) -> Store:
    x = pd.ExcelFile(path)
    rd = lambda s: pd.read_excel(x, sheet_name=s)
    inv = rd("Distributor_Inventory")
    return Store(
        retailers=rd("Retailer_Master").set_index("Retailer_ID"),
        prefs=rd("Retailer_Preferences").set_index("Retailer_ID"),
        products=rd("Product_Master").set_index("SKU_ID"),
        history=rd("Purchase_History"),
        inventory=inv.set_index(["Distributor_ID", "SKU_ID"]),
        scenarios=rd("Call_Scenarios"),
    )


# ---------------------------------------------------------------- outputs (the "OMS")
def append_record(kind: str, record: dict) -> dict:
    """Append a structured record to outputs/<kind>.jsonl (orders, callbacks, complaints,
    escalations, dnc_updates, market_insights, call_logs). Stands in for the OMS / CRM API."""
    record = {"recorded_at": datetime.now().isoformat(timespec="seconds"), **record}
    try:
        OUTPUTS.mkdir(parents=True, exist_ok=True)
        with open(OUTPUTS / f"{kind}.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass  # read-only filesystem: the record still goes back to the caller and the UI
    return record
