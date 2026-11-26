"""Build the full 7-sheet workbook from the 3 supplied sheets + 4 stand-in sheets.

The supplied workbook only contains Call_Scenarios, Retailer_Preferences and
Distributor_Inventory. Retailer_Master, Product_Master, Purchase_History and README
are missing, so this script generates clearly-labelled STAND-IN versions that are
consistent with the supplied sheets (language -> region -> distributor, preferred
brands -> purchase history, cross-sell tag -> history shape, frequency/order value
-> quantities). Deterministic (fixed seed).

Usage:  python data/build_data.py [path/to/Marico_CaseStudy_Data.xlsx]
"""
from __future__ import annotations

import random
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
SRC_DEFAULT = Path.home() / "Downloads" / "Marico_CaseStudy_Data.xlsx"
OUT = HERE / "Marico_CaseStudy_Data_Full.xlsx"
REF_DATE = date(2026, 11, 26)  # "today" for the synthetic world
rng = random.Random(42)

# --------------------------------------------------------------------------- products
# Illustrative only: names follow Marico brand families, prices are invented.
PRODUCTS = [
    # SKU,  brand,      product name,                              pack,    size_value, size_unit, category,       MRP, selling unit
    ("P001", "Parachute", "Parachute Coconut Oil",                 "100 ml", 100, "ml", "Hair Oil - Coconut", 52, "Bottle"),
    ("P002", "Parachute", "Parachute Coconut Oil",                 "200 ml", 200, "ml", "Hair Oil - Coconut", 100, "Bottle"),
    ("P003", "Parachute", "Parachute Coconut Oil",                 "500 ml", 500, "ml", "Hair Oil - Coconut", 235, "Bottle"),
    ("P004", "Parachute", "Parachute Coconut Oil",                 "1 L",   1000, "ml", "Hair Oil - Coconut", 450, "Bottle"),
    ("P005", "Parachute", "Parachute Advansed Aloe Vera Hair Oil", "250 ml", 250, "ml", "Hair Oil - Value Added", 160, "Bottle"),
    ("P006", "Saffola",   "Saffola Gold Edible Oil",               "1 L",   1000, "ml", "Edible Oil", 210, "Pouch"),
    ("P007", "Saffola",   "Saffola Gold Edible Oil",               "5 L",   5000, "ml", "Edible Oil", 1050, "Jar"),
    ("P008", "Saffola",   "Saffola Active Edible Oil",             "1 L",   1000, "ml", "Edible Oil", 195, "Pouch"),
    ("P009", "Saffola",   "Saffola Masala Oats Classic",           "38 g",    38, "g",  "Foods - Oats", 15, "Sachet"),
    ("P010", "Saffola",   "Saffola Oats",                          "400 g",  400, "g",  "Foods - Oats", 99, "Pack"),
    ("P011", "Saffola",   "Saffola Oats",                          "1 kg",  1000, "g",  "Foods - Oats", 215, "Pack"),
    ("P012", "Saffola",   "Saffola Masala Oats Classic",           "500 g",  500, "g",  "Foods - Oats", 199, "Pack"),
    ("P013", "Nihar",     "Nihar Naturals Shanti Amla Badam Hair Oil", "100 ml", 100, "ml", "Hair Oil - Value Added", 45, "Bottle"),
    ("P014", "Nihar",     "Nihar Naturals Shanti Amla Badam Hair Oil", "200 ml", 200, "ml", "Hair Oil - Value Added", 86, "Bottle"),
    ("P015", "Livon",     "Livon Hair Serum",                      "50 ml",   50, "ml", "Hair Care - Serum", 199, "Bottle"),
    ("P016", "Livon",     "Livon Hair Serum",                      "100 ml", 100, "ml", "Hair Care - Serum", 340, "Bottle"),
    ("P017", "Set Wet",   "Set Wet Hair Gel",                      "100 ml", 100, "ml", "Male Grooming", 125, "Tube"),
    ("P018", "Set Wet",   "Set Wet Deodorant Spray",               "150 ml", 150, "ml", "Male Grooming", 199, "Can"),
    ("P019", "Parachute", "Parachute Coconut Oil",                 "50 ml",   50, "ml", "Hair Oil - Coconut", 25, "Bottle"),
    ("P020", "Set Wet",   "Set Wet Hair Gel",                      "50 ml",   50, "ml", "Male Grooming", 65, "Tube"),
]
SKU_BY_BRAND: dict[str, list[str]] = {}
for p in PRODUCTS:
    SKU_BY_BRAND.setdefault(p[1], []).append(p[0])
OATS = {"P009", "P010", "P011", "P012"}

# ----------------------------------------------------------------- geography / names
REGIONS = {
    # language: list of (city, state, distributor)
    "Hindi": [("Delhi", "Delhi", "D001"), ("Lucknow", "Uttar Pradesh", "D002"), ("Jaipur", "Rajasthan", "D003"),
              ("Noida", "Uttar Pradesh", "D001"), ("Kanpur", "Uttar Pradesh", "D002"), ("Indore", "Madhya Pradesh", "D003")],
    "Marathi": [("Pune", "Maharashtra", "D004"), ("Mumbai", "Maharashtra", "D004"), ("Nagpur", "Maharashtra", "D004")],
    "Gujarati": [("Ahmedabad", "Gujarat", "D005"), ("Surat", "Gujarat", "D005"), ("Vadodara", "Gujarat", "D005")],
    "Tamil": [("Chennai", "Tamil Nadu", "D006"), ("Coimbatore", "Tamil Nadu", "D010"), ("Madurai", "Tamil Nadu", "D010")],
    "Telugu": [("Hyderabad", "Telangana", "D007"), ("Vijayawada", "Andhra Pradesh", "D007")],
    "Kannada": [("Bengaluru", "Karnataka", "D008"), ("Mysuru", "Karnataka", "D008")],
    "Malayalam": [("Kochi", "Kerala", "D008"), ("Thiruvananthapuram", "Kerala", "D008")],
    "Bengali": [("Kolkata", "West Bengal", "D009")],
    "Odia": [("Bhubaneswar", "Odisha", "D009")],
    "Assamese": [("Guwahati", "Assam", "D009")],
}
NAMES = {
    "Hindi": [("Ramesh", "Saxena"), ("Suresh", "Gupta"), ("Anil", "Verma"), ("Manoj", "Agarwal"), ("Rajesh", "Yadav"),
              ("Sunil", "Jain"), ("Pawan", "Mishra"), ("Deepak", "Singh"), ("Vinod", "Tiwari"), ("Ashok", "Bansal")],
    "Marathi": [("Santosh", "Patil"), ("Ganesh", "Jadhav"), ("Prakash", "Kulkarni"), ("Mahesh", "Shinde"), ("Vijay", "Deshmukh")],
    "Gujarati": [("Bharat", "Patel"), ("Jignesh", "Shah"), ("Hitesh", "Desai"), ("Kalpesh", "Mehta"), ("Nilesh", "Parmar")],
    "Tamil": [("Murugan", "S"), ("Senthil", "Kumar"), ("Rajendran", "P"), ("Karthik", "R"), ("Selvam", "M")],
    "Telugu": [("Srinivas", "Rao"), ("Venkatesh", "Reddy"), ("Ramana", "Naidu"), ("Prasad", "Chowdary")],
    "Kannada": [("Manjunath", "Gowda"), ("Basavaraj", "Patil"), ("Ravi", "Shetty")],
    "Malayalam": [("Biju", "Thomas"), ("Suresh", "Nair"), ("Anil", "Menon")],
    "Bengali": [("Subrata", "Das"), ("Amit", "Ghosh"), ("Partha", "Banerjee")],
    "Odia": [("Prasanta", "Mohanty"), ("Bijay", "Sahoo"), ("Sanjay", "Pradhan")],
    "Assamese": [("Dipankar", "Bora"), ("Pranjal", "Gogoi"), ("Hemanta", "Kalita")],
}
SHOP_SUFFIX = ["General Store", "Kirana Store", "Provision Store", "Traders", "Super Mart", "Stores"]
OUTLET_TYPES = ["Kirana", "Kirana", "Kirana", "General Store", "General Store", "Cosmetics & Beauty", "Chemist", "Mini Supermarket"]


def load_supplied(src: Path) -> dict[str, pd.DataFrame]:
    x = pd.ExcelFile(src)
    out = {}
    for s in x.sheet_names:  # sheet names are truncated in the supplied file
        key = ("Call_Scenarios" if "Call_Scen" in s else
               "Retailer_Preferences" if "Retailer_" in s else
               "Distributor_Inventory" if "Distribut" in s else s)
        out[key] = pd.read_excel(x, s)
    return out


def build_retailer_master(prefs: pd.DataFrame) -> pd.DataFrame:
    rows, counters = [], {}
    monthly = prefs.Typical_Order_Value_INR * 30 / prefs.Purchase_Frequency_Days
    q80, q40 = monthly.quantile(0.8), monthly.quantile(0.4)
    for i, r in prefs.iterrows():
        lang = r.Preferred_Language
        k = counters.get(lang, 0)
        counters[lang] = k + 1
        city, state, dist = REGIONS[lang][k % len(REGIONS[lang])]
        firsts = [n[0] for n in NAMES[lang]]
        lasts = [n[1] for n in NAMES[lang]]
        first, last = firsts[k % len(firsts)], lasts[(k + k // len(firsts)) % len(lasts)]  # unique combos
        shop = f"{last if lang in ('Hindi','Gujarati','Marathi','Bengali','Odia','Assamese') else first} {SHOP_SUFFIX[(i * 7) % len(SHOP_SUFFIX)]}"
        m = monthly[i]
        rows.append({
            "Retailer_ID": r.Retailer_ID,
            "Retailer_Name": shop,
            "Owner_Name": f"{first} {last}",
            "Salutation": f"{last} ji" if lang == "Hindi" else f"{first}",
            "City": city, "State": state,
            "Preferred_Language": lang,
            "Outlet_Type": OUTLET_TYPES[(i * 5 + 3) % len(OUTLET_TYPES)],
            "Segment": "Gold" if m >= q80 else ("Silver" if m >= q40 else "Bronze"),
            "Distributor_ID": dist,
            "Synthetic_Phone": f"+91-90000-{10000 + i:05d}",
            "Data_Source": "STAND-IN (generated)",
        })
    return pd.DataFrame(rows)


def build_purchase_history(prefs: pd.DataFrame, master: pd.DataFrame, inv: pd.DataFrame) -> pd.DataFrame:
    price = {p[0]: round(p[7] * 0.82) for p in PRODUCTS}
    rows = []
    for _, r in prefs.iterrows():
        brands = [b.strip() for b in r.Preferred_Brands.split(",")]
        F, T, tag = int(r.Purchase_Frequency_Days), int(r.Typical_Order_Value_INR), r.Cross_Sell_Opportunity
        pool = [s for b in brands for s in SKU_BY_BRAND.get(b, [])]
        if tag == "Saffola Oats cross-sell":
            pool = [s for s in pool if s not in OATS]
        if tag == "Parachute 200 ml to 500 ml trade-up":
            pool = [s for s in pool if s != "P003"]
        n = min(len(pool), rng.randint(7, 12))
        skus = rng.sample(pool, n) if pool else []
        must = {"Parachute 200 ml to 500 ml trade-up": "P002", "Saffola Gold replenishment": "P006"}.get(tag)
        if must and must not in skus:
            skus.append(must)  # history is the source of truth even where the brand list disagrees
        if "Saffola" in brands and tag == "Saffola Oats cross-sell" and not ({"P006", "P007", "P008"} & set(skus)):
            skus.append("P006")
        d0 = max(1, int(F * rng.uniform(0.4, 1.5)))  # days since the retailer's last order
        per_sku_value = T / max(1, len(skus))
        for s in skus:
            q = max(2, round(per_sku_value / price[s] * rng.uniform(0.7, 1.3)))
            if s == "P007":
                q = max(1, round(q / 4))
            skipped_cycles = 0 if rng.random() < 0.7 else rng.randint(1, 2)
            days = d0 + skipped_cycles * F
            if s == "P006" and tag == "Saffola Gold replenishment":
                days = max(days, int(F * 1.3))  # overdue -> replenishment opportunity
            last_q = q
            prev_q = max(1, round(q * rng.uniform(0.75, 1.25)))
            avg_m = round(((last_q + prev_q) / 2) * 30 / F * rng.uniform(0.85, 1.1), 1)
            rows.append({
                "Retailer_ID": r.Retailer_ID, "SKU_ID": s,
                "Last_Order_Date": (REF_DATE - timedelta(days=days)).isoformat(),
                "Last_Order_Qty": last_q, "Previous_Order_Qty": prev_q,
                "Avg_Monthly_Qty": avg_m, "Days_Since_Last_Order": days,
                "Data_Source": "STAND-IN (generated)",
            })
    ph = pd.DataFrame(rows)
    return ph


def pin_demo_retailer(prefs, master, ph, inv) -> str:
    """Make one Hindi retailer match the brief's illustrative 'Sharma ji' call."""
    stock = inv.set_index(["Distributor_ID", "SKU_ID"]).Available_Stock_Units
    for _, r in prefs.iterrows():
        m = master.set_index("Retailer_ID").loc[r.Retailer_ID]
        if (r.Preferred_Language == "Hindi" and r.Do_Not_Call_Flag == "No"
                and "Parachute" in r.Preferred_Brands and "Saffola" in r.Preferred_Brands
                and all(stock[(m.Distributor_ID, s)] >= 20 for s in ("P002", "P003", "P006"))):
            rid = r.Retailer_ID
            break
    i = master.index[master.Retailer_ID == rid][0]
    master.loc[i, ["Retailer_Name", "Owner_Name", "Salutation"]] = ["Sharma General Store", "Ramesh Sharma", "Sharma ji"]
    F = int(prefs.set_index("Retailer_ID").loc[rid, "Purchase_Frequency_Days"])
    ph.drop(ph.index[(ph.Retailer_ID == rid) & ph.SKU_ID.isin(["P002", "P003", "P006"])], inplace=True)
    d = int(F * 1.1)
    for s, last, prev in (("P003", 12, 10), ("P002", 8, 8), ("P006", 10, 12)):
        ph.loc[len(ph) + 10_000] = {
            "Retailer_ID": rid, "SKU_ID": s, "Last_Order_Date": (REF_DATE - timedelta(days=d)).isoformat(),
            "Last_Order_Qty": last, "Previous_Order_Qty": prev, "Avg_Monthly_Qty": round((last + prev) / 2 * 30 / F, 1),
            "Days_Since_Last_Order": d, "Data_Source": "STAND-IN (generated)"}
    return rid


def main():
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else SRC_DEFAULT
    sheets = load_supplied(src)
    prefs, inv, scen = sheets["Retailer_Preferences"], sheets["Distributor_Inventory"], sheets["Call_Scenarios"]
    master = build_retailer_master(prefs)
    ph = build_purchase_history(prefs, master, inv)
    demo = pin_demo_retailer(prefs, master, ph, inv)
    ph = ph.sort_values(["Retailer_ID", "SKU_ID"]).reset_index(drop=True)
    pm = pd.DataFrame([{
        "SKU_ID": p[0], "Brand": p[1], "Product_Name": p[2], "Pack_Size": p[3], "Pack_Size_Value": p[4],
        "Pack_Size_Unit": p[5], "Category": p[6], "MRP_INR": p[7], "Distributor_Billing_Price_INR": round(p[7] * 0.82),
        "Selling_Unit": p[8], "Data_Source": "STAND-IN (generated)"} for p in PRODUCTS])
    readme = pd.DataFrame({"Item": [
        "Status", "Supplied sheets", "Stand-in sheets", "Product_Master", "Retailer_Master", "Purchase_History",
        "Case packs", "Reference date", "Demo retailer", "Rules"], "Detail": [
        "The supplied workbook contained only 3 of the 7 sheets described in the brief.",
        "Call_Scenarios (19 rows), Retailer_Preferences (100), Distributor_Inventory (200) - copied unchanged.",
        "README, Retailer_Master, Product_Master, Purchase_History - generated by data/build_data.py (seed 42).",
        "20 illustrative SKUs over Parachute, Saffola, Nihar, Livon, Set Wet. Billing price = 82% of MRP. Prices are invented.",
        "Language -> city/state -> distributor mapping chosen so each distributor serves one region.",
        "Generated from preferred brands, purchase frequency and typical order value; shaped by the cross-sell tag "
        "(oats absent for oats cross-sell, 200 ml present / 500 ml absent for trade-up, Saffola Gold overdue for replenishment).",
        "Deliberately NOT supplied (scenario CS07): the agent must ask how many pieces a 'box' means.",
        REF_DATE.isoformat(),
        f"{demo} is pinned to the brief's 'Sharma ji' example (Parachute 500 ml x12, 200 ml x8, Saffola Gold).",
        "Never accept more than Available_Stock_Units; use Distributor_Billing_Price_INR for order value; skip Do_Not_Call_Flag = Yes."]})
    with pd.ExcelWriter(OUT) as w:
        readme.to_excel(w, sheet_name="README", index=False)
        master.to_excel(w, sheet_name="Retailer_Master", index=False)
        pm.to_excel(w, sheet_name="Product_Master", index=False)
        ph.to_excel(w, sheet_name="Purchase_History", index=False)
        inv.to_excel(w, sheet_name="Distributor_Inventory", index=False)
        prefs.to_excel(w, sheet_name="Retailer_Preferences", index=False)
        scen.to_excel(w, sheet_name="Call_Scenarios", index=False)
    print(f"Wrote {OUT}  | retailers={len(master)} skus={len(pm)} history_rows={len(ph)} demo_retailer={demo}")


if __name__ == "__main__":
    main()
