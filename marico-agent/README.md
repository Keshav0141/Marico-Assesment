# AI Telecalling Agent: General Trade prototype

This is a voice agent that calls a retailer, confirms who they are, speaks their language, recommends products from their purchase history, captures an order, reads it back for confirmation and writes a structured order record for the distributor's order system. It also handles callbacks, complaints, requests for a person, do-not-call requests and out-of-stock items.

- Solution note (architecture, business logic, impact, roadmap): [docs/SOLUTION.md](docs/SOLUTION.md)
- Data: `data/Marico_Synthetic_Data_Final.xlsx`, Marico's synthetic case workbook as supplied (all 7 sheets), read directly by `agent/store.py`.

## Run it (free API keys)

1. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
2. Get free keys (no card needed):
   - **Gemini**, the main model: https://aistudio.google.com/apikey
   - **Groq**, optional backup: https://console.groq.com/keys
3. Copy `.env.example` to `.env` and paste the keys:
   ```powershell
   copy .env.example .env
   ```
4. Start the server:
   ```powershell
   python server.py
   ```
5. Open http://localhost:8000 **in Chrome or Edge**. Speech input uses the browser's built-in Web Speech API. Replies use the device's voice for the language, or Gemini's free text-to-speech voice when the device has none (common for Hindi and Tamil on Windows).

The agent uses Gemini Flash-Lite through Google's OpenAI-compatible endpoint. If Gemini's free per-minute or per-day quota runs out during a call, it switches to Groq for the rest of the call. Model names are discovered from your key automatically; to pin one, set `GEMINI_MODEL` or `GROQ_MODEL`. With a paid Anthropic key you can set `LLM_PROVIDER=claude`.

**Placing a call:**
1. Pick a retailer from the call list. **R039, Anand Stores (Patna),** is closest to the brief's example: it last bought 16 × Parachute 500 ml and 8 × 200 ml, and is tagged for Saffola Gold.
2. Press **📞 Call**.
3. Answer as the shopkeeper: tap a **Try saying** suggestion, use the 🎤 button, or type. **🎲 Test a tricky case** sends the brief's surprise situations (language switch, out-of-stock, complaint, boxes, callback) with one click. The 🌙 button switches to dark mode.

**Watching what happens:** the right-hand panel shows the order as it is captured, the follow-up records and **🧠 Asha's decisions** in plain words (the raw tool trace is folded underneath). Records are written to `outputs/*.jsonl`.

**Testing the page without any key:** run `python server.py --fake`. This replays only a scripted version of the brief's example call. It is a check of the page and server, not the agent.

## Tests

| Command | What it checks | Needs an API key |
|---|---|---|
| `python -m pytest -q tests` | Business rules (identity gate, stock cap, box vs piece, read-back versioning, do-not-call…), the LLM tool loop including the switch to the backup provider, and server plumbing | No |
| `python -m tests.run_scenarios CS01 CS04 CS07` | The named Call_Scenarios end to end. A simulated retailer (an LLM on Groq) talks to the agent, and code checks the resulting order state. Writes `outputs/scenario_report.md`. | Yes (free) |

Each scenario uses about 15–30 model requests, so on free tiers run 3–5 scenarios at a time rather than all 19.

Latest results: **19/19 scenarios pass** on Gemini Flash-Lite (free tier). Transcripts and tool traces are in [docs/scenario_results.md](docs/scenario_results.md).

## Layout

```
agent/store.py     data access (workbook -> retailer, catalogue, history, stock) + record sink
agent/logic.py     when to call, how much to suggest, cross-sell selection, alternatives
agent/session.py   call state machine + the tools the LLM can call (all hard rules live here)
agent/llm.py       system prompt + tool loop (Gemini / Groq via OpenAI-compatible API, or Claude)
agent/scenarios.py the 19 Call_Scenarios: retailer briefs, pass/fail checks, simulated retailer
agent/state.py     signed call-state token (serverless hosts spread one call across instances)
agent/tts.py       Gemini text-to-speech for devices with no voice for the call language
agent/config.py    loads .env
server.py          FastAPI API + serves static/index.html (voice console, scenario lab, dashboard)
static/replays/    recorded real calls (turns + audio), played as a demo and when the AI is busy
tests/             rule tests, plumbing test, scenario runner, replay recorder, scripted fake client
```
