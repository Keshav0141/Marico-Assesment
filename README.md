# AI-Powered General Trade Telecalling Agent

**Aryan Prasad · Roll No. DA25M007**

Submission for the Marico × IIT Madras case study. **Asha** is an AI sales rep that phones a General Trade retailer and talks in the retailer's language. It recommends products from their purchase history and live distributor stock, captures the order, reads it back, and writes a confirmed, structured order for the distributor's order system.

| Deliverable | Where |
|---|---|
| **Live demo** | **https://marico-agent.vercel.app** (use Chrome or Edge, allow the microphone) |
| Working prototype and source code | [`marico-agent/`](marico-agent/README.md) |
| Solution presentation (5 slides) | [`deck/Solution_Presentation.pptx`](deck/Solution_Presentation.pptx) · [PDF](deck/Solution_Presentation.pdf) |
| Scalability approach (3 slides) | [`deck/Scalability_Approach.pptx`](deck/Scalability_Approach.pptx) · [PDF](deck/Scalability_Approach.pdf) |
| Architecture, business logic, impact and roadmap | [`marico-agent/docs/SOLUTION.md`](marico-agent/docs/SOLUTION.md) |
| Results of the 19 call scenarios, with transcripts | [`marico-agent/docs/scenario_results.md`](marico-agent/docs/scenario_results.md) |

## Quick start

1. Install the dependencies:
   ```powershell
   cd marico-agent
   pip install -r requirements.txt
   ```
2. Create your settings file:
   ```powershell
   copy .env.example .env
   ```
3. Paste a free Gemini key into `.env`. Get one at https://aistudio.google.com/apikey. A Groq key is optional, as a backup.
4. Start the server:
   ```powershell
   python server.py
   ```
5. Open http://localhost:8000 in Chrome or Edge.
6. Pick **R039, Anand Stores (Patna),** and press **📞 Call**. Or press **✨ Guide** and choose an option.

To check the business rules without any key, run `python -m pytest -q tests` (33 tests).

## What the website shows

| Tab | What it's for |
|---|---|
| 📞 **Live call** | Call any due retailer by voice or text. The order, follow-ups and order record update as you talk, and **🧠 Asha checked** chips show each decision in plain words, such as "Owner verified", "Asked for 40, distributor has only 18: capped", or "Confirm blocked: must hear the retailer's own yes". |
| 🎧 **Recorded real calls** | Real calls recorded through the same server code, with both sides voiced. They play with no mic and no API quota. If the free AI quota is used up when someone visits, the site says so and plays one of these, so it never looks broken. Re-record with `python -m tests.record_replays`. |
| 🧪 **Scenario lab** | One click plays any of the 19 test cases. A second AI plays the retailer, and a code check marks the run pass or fail. **🎲 Surprise me** picks 3 of the brief's six live-test situations at random. |
| 📊 **Dashboard** | Today's call plan from the scheduler, lost demand from stock-outs, the value of cross-sell opportunities, and the results of calls made in this browser (conversion, average order value, cross-sell acceptance, AI cost per call). |

## Highlights

- **Every brief scenario passes:** all 19 call scenarios pass, played by a simulated retailer and graded in code.
- **Free to run:** the prototype uses Gemini Flash-Lite's free tier, falls back to Groq when Gemini's quota runs out, and uses the browser's built-in speech.
- **Hard rules in code, not in the prompt:**
  - no account details until the person confirms they are the owner (a son or staff member is refused)
  - no quantity above distributor stock
  - no guessed box-to-piece conversion, and no gram item when the retailer said ml
  - an order is confirmed only after the current version is read back
  - no discount tool exists

## Data note

The agent runs on Marico's synthetic case workbook as supplied, all 7 sheets ([`marico-agent/data/Marico_Synthetic_Data_Final.xlsx`](marico-agent/data/Marico_Synthetic_Data_Final.xlsx)). The data has no owner names, so the agent asks for the owner of the shop rather than inventing a name. Assumptions and data issues we found are listed in section 0 of [SOLUTION.md](marico-agent/docs/SOLUTION.md). All data is synthetic.
