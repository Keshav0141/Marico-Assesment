"""Deterministic business logic: who to call, what to recommend, how much, what to cross-sell.

Kept out of the LLM on purpose - these are auditable rules the sales team can tune, and the
LLM only *talks about* their output.
"""
from __future__ import annotations

import math

from .store import Store

DUE_THRESHOLD = 0.8          # call when >= 80% of the usual purchase cycle has elapsed
SKU_DUE_THRESHOLD = 0.8
CORE_ITEMS = 5               # items the agent proactively walks through


# --------------------------------------------------------------------------- when to call
def call_list(store: Store, include_not_due: bool = False) -> list[dict]:
    """Rank retailers for today's outbound list.

    priority = min(due_ratio, 2) x expected monthly value, where
      due_ratio      = days since last order / usual purchase frequency
      monthly value  = typical order value x 30 / frequency
    Do-not-call retailers are excluded (listed separately so the UI can show why)."""
    rows = []
    last = store.history.groupby("Retailer_ID").Days_Since_Last_Order.min()
    for rid, r in store.prefs.iterrows():
        m = store.retailers.loc[rid]
        F = int(r.Purchase_Frequency_Days)
        days = int(last.get(rid, 999))
        due = days / F
        monthly = r.Typical_Order_Value_INR * 30 / F
        dnc = str(r.Do_Not_Call_Flag).strip().lower() == "yes"
        rows.append({
            "retailer_id": rid, "name": m.Retailer_Name, "owner": m.Owner_Name, "city": m.City,
            "language": r.Preferred_Language, "segment": m.Segment, "distributor_id": m.Distributor_ID,
            "calling_window": r.Preferred_Calling_Window, "days_since_last_order": days,
            "purchase_frequency_days": F, "due_ratio": round(due, 2),
            "expected_monthly_value_inr": round(monthly),
            "priority_score": 0 if dnc else round(min(due, 2.0) * monthly),
            "do_not_call": dnc,
            "status": "DO NOT CALL" if dnc else ("DUE" if due >= DUE_THRESHOLD else "NOT DUE"),
        })
    rows.sort(key=lambda x: (x["do_not_call"], x["status"] != "DUE", -x["priority_score"]))
    if not include_not_due:
        rows = [x for x in rows if x["status"] != "NOT DUE"]
    return rows


# --------------------------------------------------------------------- how much to suggest
def suggested_qty(last_qty: int, avg_monthly: float, freq_days: int) -> int:
    """One purchase cycle of demand, kept within 0.8x-1.5x of the last order so we never
    shock the retailer with a number far from what they usually buy."""
    cycle_need = avg_monthly * freq_days / 30
    lo, hi = 0.8 * last_qty, 1.5 * last_qty
    return max(1, int(round(min(max(cycle_need, lo), hi))))


def recommendations(store: Store, rid: str) -> dict:
    r = store.retailer(rid)
    dist, F = r["Distributor_ID"], int(r["Purchase_Frequency_Days"])
    hist = store.history_for(rid)
    items = []
    for _, h in hist.iterrows():
        sku = h.SKU_ID
        p = store.product(sku)
        units, status = store.stock(dist, sku)
        due_ratio = h.Days_Since_Last_Order / F
        qty = suggested_qty(int(h.Last_Order_Qty), float(h.Avg_Monthly_Qty), F)
        item = {
            "sku_id": sku, "product": store.product_label(sku), "selling_unit": p["Selling_Unit"],
            "billing_price_inr": int(p["Distributor_Billing_Price_INR"]),
            "last_order_qty": int(h.Last_Order_Qty), "previous_order_qty": int(h.Previous_Order_Qty),
            "days_since_last_order": int(h.Days_Since_Last_Order), "due": bool(due_ratio >= SKU_DUE_THRESHOLD),
            "suggested_qty": min(qty, units), "distributor_stock": units, "stock_status": status,
        }
        if units == 0:
            item["note"] = "OUT OF STOCK at distributor - do not offer; suggest an alternative if asked"
            item["alternatives"] = alternatives(store, sku, dist)
        elif units < qty:
            item["note"] = f"Only {units} available - suggestion capped"
        item["suggested_value_inr"] = item["suggested_qty"] * item["billing_price_inr"]
        items.append(item)
    items.sort(key=lambda x: (not x["due"], x["distributor_stock"] == 0, -x["suggested_value_inr"]))
    return {"replenishment": items, "core_items": [i["sku_id"] for i in items if i["due"] and i["distributor_stock"] > 0][:CORE_ITEMS],
            "cross_sell": cross_sell(store, rid)}


def alternatives(store: Store, sku: str, dist: str, k: int = 2) -> list[dict]:
    """Same category first, same brand preferred, in stock at this distributor."""
    p = store.products.loc[sku]
    cands = []
    for s, q in store.products.iterrows():
        if s == sku:
            continue
        units, _ = store.stock(dist, s)
        if units <= 0:
            continue
        score = (q.Category == p.Category) * 2 + (q.Brand == p.Brand) * 1 + (q.Product_Name == p.Product_Name) * 1
        if score >= 2:
            cands.append((score, -abs(q.Pack_Size_Value - p.Pack_Size_Value), s, units))
    cands.sort(reverse=True)
    return [{"sku_id": s, "product": store.product_label(s), "available_units": u} for _, _, s, u in cands[:k]]


# ------------------------------------------------------------------------ when to cross-sell
CROSS_SELL_TARGETS = {   # SKU codes as in the official Product_Master
    "Saffola Oats cross-sell": ["P009", "P011", "P010"],                       # Oats 500 g, Masala Oats 40 g, Oats 1 kg
    "Livon / Set Wet personal care cross-sell": ["P012", "P014", "P013", "P015"],  # Livon Serum, Set Wet Gel / Deo
    "Parachute 200 ml to 500 ml trade-up": ["P001"],                           # Parachute 500 ml
    "Saffola Gold replenishment": ["P006", "P007"],                            # Saffola Gold 1 L, 5 L
}


def cross_sell(store: Store, rid: str) -> dict | None:
    """At most ONE contextual cross-sell / upsell per call. The tag in Retailer_Preferences is
    treated as a hint and validated against actual purchase history and distributor stock;
    when the tag is empty or stale, fall back to what peer outlets of the same distributor buy."""
    r = store.retailer(rid)
    dist, tag = r["Distributor_ID"], r["Cross_Sell_Opportunity"]
    bought = set(store.history_for(rid).SKU_ID)
    typical = float(r["Typical_Order_Value_INR"])

    def starter_qty(sku):
        price = store.products.loc[sku].Distributor_Billing_Price_INR
        return max(3, int(round(0.05 * typical / price)))

    if tag == "Saffola Gold replenishment":
        focus = saffola_gold_focus(store, rid, CROSS_SELL_TARGETS[tag])
        if focus:
            return focus
    for sku in ([] if tag == "Saffola Gold replenishment" else CROSS_SELL_TARGETS.get(tag, [])):
        if sku in bought:
            continue
        units, _ = store.stock(dist, sku)
        if units >= 3:
            q = min(units, starter_qty(sku))
            why = {"Parachute 200 ml to 500 ml trade-up":
                   "Buys Parachute 200 ml regularly but never 500 ml - 500 ml gives better value per ml and higher margin per bottle",
                   }.get(tag, f"Tagged '{tag}' and has never bought this SKU; same shoppers buy it")
            if tag == "Parachute 200 ml to 500 ml trade-up":
                p2 = store.history_for(rid).set_index("SKU_ID")
                if "P002" in p2.index:
                    q = min(units, max(3, int(p2.loc["P002"].Last_Order_Qty) // 2))
            return {"type": "upsell" if "trade-up" in tag else "cross_sell", "source": "preference_tag",
                    "sku_id": sku, "product": store.product_label(sku), "suggested_qty": q,
                    "billing_price_inr": int(store.products.loc[sku].Distributor_Billing_Price_INR), "reason": why}
    # Peer-based fallback: most common SKU among outlets of the same distributor that this one lacks.
    peers = store.retailers[store.retailers.Distributor_ID == dist].index
    pop = (store.history[store.history.Retailer_ID.isin(peers)].groupby("SKU_ID").Retailer_ID.nunique()
           .sort_values(ascending=False))
    for sku, n in pop.items():
        if sku in bought:
            continue
        units, _ = store.stock(dist, sku)
        if units >= 3:
            return {"type": "cross_sell", "source": "peer_outlets", "sku_id": sku, "product": store.product_label(sku),
                    "suggested_qty": min(units, starter_qty(sku)),
                    "billing_price_inr": int(store.products.loc[sku].Distributor_Billing_Price_INR),
                    "reason": f"{n} of {len(peers)} outlets served by {dist} stock it; this outlet does not"}
    return None


def saffola_gold_focus(store: Store, rid: str, skus: list[str]) -> dict | None:
    """Saffola Gold replenishment: pitch the Saffola Gold SKU that is due and in stock."""
    r = store.retailer(rid)
    F, dist = int(r["Purchase_Frequency_Days"]), r["Distributor_ID"]
    h = store.history_for(rid).set_index("SKU_ID")
    for sku in skus:
        units, _ = store.stock(dist, sku)
        if units < 1:
            continue
        if sku in h.index:
            row = h.loc[sku]
            q = min(units, suggested_qty(int(row.Last_Order_Qty), float(row.Avg_Monthly_Qty), F))
            reason = f"Last bought {int(row.Days_Since_Last_Order)} days ago (usual cycle {F} days) - likely running low"
        else:
            q = min(units, 5)
            reason = "Tagged for Saffola Gold replenishment; no Saffola Gold purchase on record"
        return {"type": "replenishment_focus", "source": "preference_tag", "sku_id": sku,
                "product": store.product_label(sku), "suggested_qty": q,
                "billing_price_inr": int(store.products.loc[sku].Distributor_Billing_Price_INR), "reason": reason}
    return None
