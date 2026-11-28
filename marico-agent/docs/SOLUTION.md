# AI Telecalling Agent for General Trade: Solution Note

Covers deliverables B (architecture and scale), C (business logic), D (business impact) and E (roadmap). Deliverable A, the working prototype, is the code in this folder; the README explains how to run it.

## 0. Data: what the workbook contains and what we assumed

The agent reads Marico's synthetic workbook as supplied (`data/Marico_Synthetic_Data_Final.xlsx`, all 7 sheets): 100 retailers, 20 SKUs, 1,000 purchase-history rows, 10 distributors × 20 SKUs of stock, 100 preference rows and 19 call scenarios. `agent/store.py` maps the sheet columns to the names the code uses; nothing in the workbook is edited.

**Assumptions we made:**
- **Today is 2026-11-20.** Every purchase row's order date plus its days-since-last-order lands on 20 Nov, and the stock snapshot has the same date.
- **No owner names in the data.** The agent asks for "the owner of Anand Stores" and addresses them without a name. When the shop carries a family name ("Gupta Traders"), it says "Gupta ji". It never invents a name.
- **Units follow the workbook README.** Saffola Gold is sold in 1-litre packs, so "10 litre" is 10 units, and litres or kilograms convert only when they make whole packs.
- **No case-pack sizes in the data.** "2 box" is never guessed: the agent asks how many pieces (scenario CS07).

**Issues we found in the data:**
- **Do-not-call retailers:** R001, R025 and R082 are flagged. R001 is the first row, so a naive demo would call a do-not-call retailer.
- **Counts in the README differ from the sheets:** it says 100 inventory rows and 20 scenarios; the sheets have 200 and 19.
- **Stale cross-sell tags:** 11 retailers tagged for a Parachute 200 → 500 ml trade-up already buy 500 ml, all 13 tagged for an oats cross-sell already buy oats (8 of them two of the three oats SKUs), and 9 tagged for Livon / Set Wet already buy both. Six trade-up and six Saffola Gold tags name a brand the retailer does not list as preferred. The agent treats a tag as a hint and checks it against purchase history and stock, falling back to what peer outlets of the same distributor buy.
- **Preferred brands vs history:** 354 of 1,000 purchase rows are for a brand the retailer does not list as preferred, so recommendations follow actual purchases, not the brand list.
- **Frequency vs order size:** the two have a correlation of −0.82. Retailers who order often place small orders; those who order rarely place large ones.
- **Due items out of stock:** 43 of 100 retailers have at least one due SKU that is out of stock at their distributor. That is lost sales the agent can surface (see section 3).

## 1. Architecture (B)

```
 Dialler / scheduler ──► Telephony (SIP/PSTN, consent-based) ──► Voice gateway (streaming audio)
   (call_list: due ×                                              │   ▲
    value, DNC, window)                                    STT (Indic)  TTS (Indic)
                                                                  │   │
                                                                  ▼   │
                         ┌──────────── Conversation engine (agent/llm.py) ───────────┐
                         │  LLM (Gemini Flash-Lite, Groq backup) ◄──► tool loop      │
                         └──────────────────────────────┬─────────────────────────────┘
                                                        │ tool calls (JSON)
                         ┌──────────────────────────────▼─────────────────────────────┐
                         │ Call session & rules (agent/session.py)                     │
                         │  identity gate · order state machine · stock/unit checks    │
                         │  read-back versioning · escalation/complaint/DNC records    │
                         ├──────────────────────────────┬─────────────────────────────┤
                         │ Business logic (agent/logic.py)│ Data access (agent/store.py)│
                         │  when to call · how much ·    │ retailer, catalogue, history,│
                         │  cross-sell · alternatives    │ distributor stock → OMS/CRM  │
                         └──────────────────────────────┴─────────────────────────────┘
```

| Layer | Prototype | Production choice |
|---|---|---|
| Voice interface | Browser console (FastAPI + Web Speech API), hands-free turn-taking | Telephony provider (e.g. Exotel or Plivo SIP) with streaming audio, barge-in and voice-activity detection |
| Speech-to-text | Browser STT; recogniser language follows the agent's `switch_language` | Streaming Indic STT (e.g. Sarvam, Google Chirp, Deepgram) tuned on the SKU and brand vocabulary. Low-confidence results are passed to the agent as a flag. |
| Text-to-speech | The device's voice for the language code, or Gemini's free TTS voice when the device has none | Neural Indic TTS with a consistent agent voice per language |
| Language model | Gemini Flash-Lite (free tier) through an OpenAI-compatible tool-calling loop. It switches to Groq (gpt-oss / Qwen, free tier) when Gemini's quota runs out. Claude is supported as a paid option. | Choose the model per route: a small, cheap model for routine turns, a larger one for complaints and edge cases (see the cost table below). The provider can be changed through configuration alone. |
| Conversation logic | System prompt for tone and flow; **rules enforced in code** | Same, plus prompt and version control and an evaluation suite (`tests/run_scenarios.py`) in CI |
| Recommendation engine | Deterministic rules in `logic.py` | The same rules, plus a learned model (propensity × margin) once real order data exists |
| Data integration | Excel workbook in memory; orders and records appended to `outputs/*.jsonl` | Distributor DMS and OMS APIs, CRM tickets, a do-not-call registry and a warehouse feed |

**Why rules live in code, not the prompt.** The model handles the conversation; the code is the only thing that can change an order. These checks are enforced by tools, so no wording from the retailer can get around them:
- **Identity:** no account data until the person confirms they are the named retailer.
- **Stock:** no quantity above distributor stock and no out-of-stock SKU.
- **Units:** no guessed box-to-piece conversion.
- **Size check:** if the retailer gave only ml sizes, a gram item cannot be added (and the reverse), unless they named that product.
- **Mishearing:** an unusually large quantity must be confirmed a second time.
- **Not the owner:** if the speaker says they are the owner's son, wife or staff, identity cannot be confirmed, so no history is revealed.
- **Read-back:** an order can be confirmed only after it has been read back, and any change after the read-back means it has to be read back again.
- **Retailer's yes:** the order is confirmed only on a retailer turn that follows the read-back, never in the same model step.
- **Discounts:** there is no discount tool at all.

`tests/test_rules.py` checks all nine without calling the model.

**Structured order record** (what goes to the distributor OMS):
```json
{"order_id":"SO-…","call_id":"CALL-…","retailer_id":"R039","retailer_name":"Anand Stores",
 "distributor_id":"D004","order_date":"2026-11-20","channel":"AI_TELECALL","language":"Hindi",
 "lines":[{"line_no":1,"sku_id":"P001","product":"Parachute Coconut Oil 500 ml","quantity":15,
           "selling_unit":"piece","unit_price_inr":176,"line_value_inr":2640}, …],
 "total_units":35,"order_value_inr":5160,"pricing_basis":"Distributor_Billing_Price_INR",
 "confirmation_status":"CONFIRMED_BY_RETAILER","retailer_confirmation_quote":"Haan, confirm kar dijiye.",
 "stock_snapshot_date":"2026-11-20"}
```
The agent also writes `callbacks`, `complaints`, `escalations`, `dnc_updates`, `market_insights` and a full `call_logs` record (transcript, outcome and token usage).

### Scaling to 5 lakh outlets a day

**Assumptions:**
- An average connected call lasts 2.5 minutes.
- Each connected call takes 1.6 dial attempts (no-answers and retries).
- Calls happen in the retailer's preferred window. In the sample, 40% of retailers prefer 17:00–19:00.

| | Value |
|---|---|
| Connected calls per day | 500,000 |
| Peak window (17:00–19:00, 40%) | 200,000 calls in 120 min ≈ 1,670 calls a minute |
| Concurrent live calls at peak | 1,670 × 2.5 ≈ **4,200** (≈ 6,700 channels including retries) |
| If the peak is flattened (due retailers called ±1 day, spread over the 8 window hours) | 500,000 × 2.5 min ÷ 480 min ≈ **2,600** concurrent |

**Measured model use per call:** the brief's example order (R039, ₹5,160) took 14 model requests and about 59k tokens, almost all input (58.4k in, 0.5k out). Across 26 test order calls on the official data it was 41–77k tokens (median 47k) and about 12 requests. So 5 lakh calls a day comes to about 25–30 billion input tokens a day. Latency measured on the live site: 1.5–3 s for most turns, slower on serverless cold starts. At this volume, cost decides the design:
- **Small, fast model for routine turns.** Use a Flash-Lite-class model or a hosted open-weight model such as Qwen or gpt-oss. At these models' paid prices of roughly $0.05–0.10 per million input tokens, that is about ₹0.5 or less per call.
- **Larger model for hard turns only.** Complaints and edge cases go to a larger model.
- **Cache the fixed prompt and catalogue** so they aren't re-sent at full price on every request.
- **Self-hosting option.** Running an open-weight model in-house (for example Qwen on Indian GPU cloud) is worth evaluating at this scale, to keep data in India.

These are planning estimates. Measure them on pilot calls before committing to a budget.

**Steps to get there:**
1. **Pilot:** 1 distributor, 2 languages, about 1,000 outlets, with a human reviewing every order before it is released.
2. **Regional rollout:** 10 distributors and 5 languages. Orders are released automatically above a confidence threshold, and the system connects live to the DMS and OMS.
3. **National:** multi-region telephony, an autoscaled stateless agent tier with session state in Redis, an event bus feeding the OMS and CRM, per-language STT and TTS pools, and a dialler that schedules calls by due date × value × window × answer probability.
4. **Ongoing:** consent and do-not-call compliance (TRAI DLT), call recording with retention rules, automated scenario evaluations on every prompt or model change, and A/B tests of scripts and recommendations.

## 2. Business logic (C)

| Decision | Rule in the prototype | Where |
|---|---|---|
| **When to call** | `due_ratio` = days since last order ÷ usual purchase frequency. Call when `due_ratio` ≥ 0.8. Rank by `min(due_ratio, 2)` × expected monthly value (typical order value × 30 ÷ frequency). Skip do-not-call retailers. Dial inside the preferred window. A callback request overrides the schedule. | `logic.call_list` |
| **What to recommend** | SKUs the retailer already buys that are due (≥ 80% of their usual cycle has passed) and in stock, ranked by expected value. The agent leads with the top one or two and mentions last time's quantity. | `logic.recommendations` |
| **How much** | One purchase cycle of demand (average monthly quantity × frequency ÷ 30), kept between 0.8× and 1.5× of the last order so the number feels familiar. Capped at distributor stock. | `logic.suggested_qty` |
| **When to cross-sell** | Exactly **one** offer per call, made only after the main items are captured. Not offered if the retailer is busy, irritated or has complained. The candidate comes from the preference tag, checked against purchase history (the SKU must not already be bought) and stock. If the tag is empty or stale, the agent offers the SKU most often stocked by other outlets of the same distributor. The starter quantity is about 5% of the typical order value. | `logic.cross_sell` |
| **When to escalate** | The retailer asks for a person; any complaint about a past order (logged and given high priority); requests for discounts, credit or schemes; anger; repeated speech-recognition failure; anything outside the catalogue; a model refusal. A callback is always offered and a request for a person is never blocked. | `session.py` + prompt |

**Exceptions** are covered by the 19 scenarios. The list below shows how the agent behaves in each:
- **Busy:** a callback is scheduled and no order is pushed.
- **Out of stock:** the agent explains and offers one in-stock alternative.
- **Quantity changed:** the line is replaced, not added to.
- **Language switch:** `switch_language` is called and the speech recogniser follows.
- **Complaint:** a ticket and an escalation are created.
- **Box vs piece:** the agent asks how many pieces.
- **Discount request:** nothing to grant; escalated if the retailer insists.
- **Not interested:** the agent closes politely.
- **Wants a person:** a callback from a person and an escalation are created.
- **Vague quantity ("a bit more than last time"):** the agent asks for the exact number.
- **Ambiguous SKU ("Parachute small bottle"):** the agent asks which size.
- **Over stock:** the agent offers the available amount.
- **Wrong person answers:** the agent reveals nothing.
- **"Don't call me again":** the do-not-call flag is set.
- **Read-back correction:** the agent reads back again before confirming.
- **Low speech-recognition confidence:** the agent asks the retailer to repeat.
- **Market news:** an insight is logged and no order is forced.

## 3. Business impact (D)

Baseline from the dataset:
- 100 outlets
- about ₹17.3 lakh a month
- about 216 orders a month
- 10 of 20 SKUs bought per outlet
- 31 outlets due today (plus 3 do-not-call outlets that are skipped)

| Lever | Mechanism | Indicative effect (to validate in the pilot) |
|---|---|---|
| Retailer engagement | Every due outlet is called inside its preferred window, in its own language. Callbacks are honoured automatically. | Coverage of due outlets goes from whatever telecaller capacity allows to 100%. |
| Calling productivity | One telecaller manages about 80–100 calls a day. The agent runs thousands of calls at once, and people handle only escalations. | Human effort goes to the roughly 10–15% of calls that need judgment. |
| Order conversion | The call comes when the outlet is due, opens with their last quantities and suggests a sensible amount. | Measure conversion per call against human telecallers (A/B by beat). |
| Average order value | One cross-sell per call. In this data its median value is ₹468, about 8% of a typical order. | At a 25–35% acceptance rate, about +2–3% order value. |
| Assortment | Each retailer buys 10 of the 20 SKUs. Cross-sells target the gaps (oats, Livon/Set Wet, the 500 ml trade-up). | Track SKUs per outlet each month. |
| Cost per order | Rough model and telephony cost per call vs about ₹12–15 for a human call. | A small model keeps the AI cost to about ₹0.5 or less per call, before telephony and speech costs. |
| Supply signals | 43 of 100 outlets have a due SKU that is out of stock at their distributor. The agent records this lost demand. | Feed it into distributor replenishment, so less demand goes unmet. |
| Market intelligence | Competitor promotions and prices are captured as structured records. | Gives brand teams a weekly view by city. |

## 4. From prototype to production (E)

1. **Real data and integration.** Replace the synthetic workbook with live data. Connect read and write APIs for the DMS, OMS and CRM. Add idempotent order submission and a retailer master keyed on the phone number.
2. **Telephony and speech.** Add a SIP dialler, streaming STT and TTS with interruption (barge-in), a target response delay under 1.5 seconds, and an SKU and brand vocabulary for the speech recogniser. Recognise dialects (Hinglish, Tanglish and so on).
3. **Safety and compliance.** Consent and TRAI DLT registration, do-not-call sync, PII redaction in logs, call-recording disclosure, an audit trail, and a human release gate in the early phases.
4. **Quality loop.** Expand the scenario suite with real call transcripts. Run regression evaluations on every prompt or model change. Review call samples by hand each week. Score calls with an LLM against a rubric.
5. **Intelligence.** Use a learned propensity model for what and how much to suggest, schemes from Marico's promotion calendar (only through an approved-scheme tool), and route-to-market signals (stock-outs, competitor activity).
6. **Operations.** Dashboards for conversion, order value, escalation rate, average handling time and cost per order by distributor and language. A queue of human callbacks with service-level targets.
