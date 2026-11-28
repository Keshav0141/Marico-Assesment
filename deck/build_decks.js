// Builds the two submission decks:
//   Solution_Presentation.pptx  (5 slides: solution, architecture, tech stack, integrations, logic + proof)
//   Scalability_Approach.pptx   (3 slides: phased rollout, capacity + cost, geographies + languages)
// Run: node build_decks.js
const pptxgen = require("pptxgenjs");
const React = require("react");
const ReactDOMServer = require("react-dom/server");
const sharp = require("sharp");
const md = require("react-icons/md");
const { applyTheme } = require("./apply_theme.js");

const THEME = {
  name: "GT Telecalling",
  headFontFace: "Arial",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "1B2A2A", lt1: "FFFFFF", dk2: "0B4F4A", lt2: "EEF5F2",
    accent1: "0B4F4A", accent2: "F2A900", accent3: "2E8B57", accent4: "C8553D",
    accent5: "5E6E6C", accent6: "9BC5B4", hlink: "0B4F4A", folHlink: "5E6E6C",
  },
};
const HEX = THEME.colors;
const W = 13.333, H = 7.5;
const AUTHOR = "Aryan Prasad  ·  Roll No. DA25M007";
const FOOT = "Aryan Prasad (DA25M007)  ·  AI Telecalling Agent for General Trade  ·  Marico × IIT Madras case study";
const DEVA = "Nirmala UI"; // Windows font with Devanagari glyphs

async function iconPng(name, color = "FFFFFF") {
  const svg = ReactDOMServer.renderToStaticMarkup(React.createElement(md[name], { color: "#" + color, size: 256 }));
  const buf = await sharp(Buffer.from(svg)).resize(256, 256).png().toBuffer();
  return "image/png;base64," + buf.toString("base64");
}

function makePres(title) {
  const pres = new pptxgen();
  pres.layout = "LAYOUT_WIDE";
  pres.title = title;
  pres.author = "Aryan Prasad (DA25M007)";
  pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
  const C = pres.SchemeColor;
  pres.defineSlideMaster({
    title: "Title Dark",
    background: { color: HEX.dk2 },
    objects: [
      { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.55, w: 7.4, h: 2.0, fontSize: 32, bold: true, align: "left",
                                  color: C.background1, valign: "top", margin: 0 }, text: "" } },
      { placeholder: { options: { name: "body", type: "body", x: 0.6, y: 2.75, w: 7.0, h: 1.4, fontSize: 18, align: "left",
                                  color: HEX.accent6, valign: "top", margin: 0 }, text: "" } },
    ],
  });
  pres.defineSlideMaster({
    title: "Content",
    background: { color: HEX.lt1 },
    margin: [0.5, 0.6, 0.6, 0.6],
    objects: [
      { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.4, w: 12.1, h: 0.8, fontSize: 28, bold: true, align: "left",
                                  color: C.text2, valign: "middle", margin: 0 }, text: "" } },
      { text: { text: FOOT, options: { x: 0.6, y: 7.05, w: 9, h: 0.3, fontSize: 10, color: C.accent5, margin: 0 } } },
    ],
    slideNumber: { x: 12.3, y: 7.05, w: 0.45, h: 0.3, fontSize: 10, color: C.accent5, align: "right" },
  });
  return { pres, C };
}

function card(slide, C, { x, y, w, h, fill, name }) {
  slide.addShape("roundRect", {
    x, y, w, h, rectRadius: 0.08, fill: { color: fill || C.background2 }, line: { color: fill || C.background2 },
    objectName: name,
  });
}

function iconCircle(slide, C, data, x, y, d, fill, name) {
  slide.addShape("ellipse", { x, y, w: d, h: d, fill: { color: fill || C.accent1 }, line: { color: fill || C.accent1 }, objectName: name + " circle" });
  const p = d * 0.22;
  slide.addImage({ data, x: x + p, y: y + p, w: d - 2 * p, h: d - 2 * p, altText: name, objectName: name + " icon" });
}

function arrowRight(slide, C, x, y, w, name) {
  slide.addShape("rightArrow", { x, y, w, h: 0.32, fill: { color: C.accent2 }, line: { color: C.accent2 }, objectName: name });
}

// =================================================================== SOLUTION DECK
async function buildSolution(file) {
  const { pres, C } = makePres("AI Telecalling Agent - Solution Presentation");
  const I = {};
  for (const n of ["MdPhoneInTalk", "MdSettingsVoice", "MdPsychology", "MdRule", "MdStorage", "MdShoppingCart",
                   "MdInventory2", "MdPeople", "MdSupportAgent", "MdBlock", "MdSchedule", "MdRecommend",
                   "MdTrendingUp", "MdVerified", "MdInsights", "MdHub"]) I[n] = await iconPng(n);

  // ---- 1. Solution at a glance (dark)
  pres.addSection({ title: "Solution" });
  let s = pres.addSlide({ masterName: "Title Dark", sectionTitle: "Solution" });
  s.addText("Asha: an AI sales rep that calls, recommends and books General Trade orders", { placeholder: "title" });
  s.addText("Calls each due retailer in their language, uses their purchase history and live distributor stock, and writes a confirmed order straight into the distributor OMS.", { placeholder: "body" });
  s.addText(AUTHOR, { x: 0.6, y: 4.25, w: 7.0, h: 0.4, fontSize: 16, bold: true, color: C.accent2, margin: 0, isTextBox: true });
  s.addText([
    { text: "Live demo: ", options: { bold: true } },
    { text: "marico-agent.vercel.app", options: { hyperlink: { url: "https://marico-agent.vercel.app" }, color: C.background1 } },
    { text: "   ·   Code: ", options: { bold: true } },
    { text: "github.com/Keshav0141/Marico-Assesment", options: { hyperlink: { url: "https://github.com/Keshav0141/Marico-Assesment" }, color: C.background1 } },
  ], { x: 0.6, y: 4.7, w: 7.6, h: 0.4, fontSize: 13, color: HEX.accent6, margin: 0, isTextBox: true });
  // real call excerpt
  card(s, C, { x: 8.35, y: 0.55, w: 4.4, h: 3.35, fill: C.background1, name: "Call excerpt card" });
  s.addText("Real call · official case data, retailer R039", { x: 8.6, y: 0.7, w: 4.0, h: 0.35, fontSize: 11, bold: true, color: C.accent5, margin: 0, isTextBox: true });
  const conv = [
    ["Agent", "Parachute Coconut Oil 500 ml पिछली बार आपने 16 पीस लिए थे, इस बार कितने पीस चाहिए?", true],
    ["Retailer", "500 ml ke 15 aur 200 ml ke 10 de dijiye.", false],
    ["Retailer", "Haan, 10 litre bhej dena.", false],
    ["Agent", "… और Saffola Gold 1 litre के 10 पैक। कुल राशि ₹5,160 है। क्या यह पक्का कर दें?", true],
  ];
  const runs = [];
  conv.forEach(([who, text, deva], i) => {
    runs.push({ text: who + ": ", options: { bold: true, color: who === "Agent" ? C.accent1 : C.accent4 } });
    runs.push({ text, options: { color: C.text1, fontFace: deva ? DEVA : undefined, breakLine: i < conv.length - 1, paraSpaceAfter: 8 } });
  });
  s.addText(runs, { x: 8.6, y: 1.1, w: 3.95, h: 1.95, fontSize: 13, valign: "top", margin: 0, isTextBox: true });
  s.addText("→ Retailer says yes: order SO-91CE65BECF for ₹5,160 confirmed in the OMS", { x: 8.6, y: 3.1, w: 3.95, h: 0.65, fontSize: 12, bold: true, color: C.accent3, margin: 0, isTextBox: true });
  // stat callouts
  const stats = [["19/19", "call scenarios from the brief pass"], ["10", "Indian languages built in; Hindi, Tamil and English switching tested"],
                 ["9", "hard rules enforced in code, not the prompt"], ["₹0", "to run the prototype (free LLM and voice tiers)"]];
  stats.forEach(([big, small], i) => {
    const x = 0.6 + i * 3.05;
    s.addText(big, { x, y: 5.35, w: 2.8, h: 0.9, fontSize: 44, bold: true, color: C.accent2, margin: 0, fontFace: THEME.headFontFace, isTextBox: true });
    s.addText(small, { x, y: 6.25, w: 2.75, h: 0.75, fontSize: 14, color: C.background1, margin: 0, valign: "top", isTextBox: true });
  });
  s.addNotes("Asha is the AI agent. The excerpt is from a real test call on the free Gemini tier using Marico's synthetic case workbook (retailer R039, Anand Stores, Patna), with the retailer lines taken from the brief's example. The stats come from the automated scenario suite and the code.");

  // ---- 2. Architecture
  pres.addSection({ title: "Architecture" });
  s = pres.addSlide({ masterName: "Content", sectionTitle: "Architecture" });
  s.addText("The LLM talks; only code can change an order", { placeholder: "title" });
  const cols = [
    { head: "1  Decide & dial", x: 0.6, boxes: [
      ["MdSchedule", "Call scheduler", "Due ratio × monthly value, preferred window, skips do-not-call"],
      ["MdPhoneInTalk", "Voice channel", "Browser console today; SIP telephony in production"]] },
    { head: "2  Understand & speak", x: 3.75, boxes: [
      ["MdSettingsVoice", "Speech in / out", "Browser STT, Gemini voice today; streaming Indic STT/TTS next"],
      ["MdPsychology", "Conversation engine", "Gemini Flash-Lite with tool calling; Groq backup; language-switch detector"]] },
    { head: "3  Act with guardrails", x: 6.9, boxes: [
      ["MdRule", "16 tools", "Search, stock, order lines, read-back, confirm, callback, complaint, escalate, DNC, insight"],
      ["MdVerified", "Order state machine", "Identity gate · stock cap · size check · no box guessing · read-back versioning · no discount tool"]] },
    { head: "4  Systems of record", x: 10.05, boxes: [
      ["MdStorage", "Reads", "Retailer master, catalogue, purchase history, distributor stock"],
      ["MdShoppingCart", "Writes", "OMS order JSON, CRM callbacks / complaints / escalations, DNC list, market insights"]] },
  ];
  const colW = 2.68, boxH = 2.1, y0 = 1.95;
  cols.forEach((c, ci) => {
    s.addText(c.head.toUpperCase(), { x: c.x, y: 1.45, w: colW, h: 0.35, fontSize: 12, bold: true, color: C.accent5, charSpacing: 1, margin: 0, isTextBox: true });
    c.boxes.forEach(([ic, h, body], bi) => {
      const y = y0 + bi * (boxH + 0.3);
      card(s, C, { x: c.x, y, w: colW, h: boxH, name: `${h} card` });
      iconCircle(s, C, I[ic], c.x + 0.2, y + 0.2, 0.55, C.accent1, h);
      s.addText(h, { x: c.x + 0.9, y: y + 0.2, w: colW - 1.05, h: 0.55, fontSize: 15, bold: true, color: C.text2, valign: "middle", margin: 0, isTextBox: true });
      s.addText(body, { x: c.x + 0.2, y: y + 0.9, w: colW - 0.4, h: boxH - 1.05, fontSize: 14, color: C.text1, valign: "top", margin: 0, isTextBox: true });
    });
    if (ci < cols.length - 1) arrowRight(s, C, c.x + colW + 0.06, y0 + boxH + 0.0, 0.35, `Arrow ${ci + 1}`);
  });
  s.addNotes("Left to right: the scheduler decides who to call and when; speech is converted to text; the LLM decides what to say and which tool to call; every tool runs through the order state machine, which enforces the business rules; results are written to the systems of record.");

  // ---- 3. Technology stack
  pres.addSection({ title: "Technology stack" });
  s = pres.addSlide({ masterName: "Content", sectionTitle: "Technology stack" });
  s.addText("A free-tier prototype today, a swap-in path to production", { placeholder: "title" });
  const hdr = (t) => ({ text: t, options: { bold: true, color: HEX.lt1, fill: { color: HEX.dk2 }, fontSize: 14 } });
  const rows = [
    ["Voice channel", "Browser voice console (FastAPI + HTML), hands-free turn-taking", "SIP / PSTN telephony with barge-in and voice-activity detection"],
    ["Speech-to-text", "Browser Web Speech API, low-confidence flag passed to the agent", "Streaming Indic STT tuned on brand and SKU vocabulary"],
    ["Text-to-speech", "Device voice, or Gemini TTS natural voice when the device has none", "Neural Indic TTS with one consistent voice per language"],
    ["Language model", "Gemini 3.5 Flash-Lite (free) via OpenAI-compatible API; Groq gpt-oss backup", "Small model for routine turns, larger model for complaints and edge cases"],
    ["Conversation logic", "Prompt for tone and flow; 16 tools; language and intent cues in code", "Same, with versioned prompts and evals in CI"],
    ["Recommendations", "Rules: due SKUs, one-cycle quantity, validated cross-sell", "Rules + learned propensity × margin model"],
    ["Data & integration", "Excel workbook in memory; JSONL order and ticket records", "DMS / OMS / CRM APIs, DNC registry, event bus"],
    ["Quality", "33 offline tests + 19 simulated-retailer scenarios; recorded real calls as fallback", "Scenario suite on every change, weekly call review"],
  ];
  const tbl = [[hdr("Layer"), hdr("Prototype (built, ₹0 to run)"), hdr("Production")]].concat(rows.map((r, i) => r.map((t, j) => ({
    text: t, options: { fontSize: 13, bold: j === 0, color: j === 0 ? HEX.dk2 : HEX.dk1, fill: { color: i % 2 ? HEX.lt1 : HEX.lt2 } } }))));
  s.addTable(tbl, { x: 0.6, y: 1.5, w: 12.1, colW: [2.1, 5.0, 5.0], border: { type: "solid", pt: 0.5, color: "D5E3DD" },
                    valign: "middle", margin: [0.05, 0.1, 0.05, 0.1], rowH: 0.6, objectName: "Stack table" });
  s.addNotes("Every component of the prototype runs on free tiers: Gemini free API key (also used for the natural TTS voice), Groq free key as backup, browser speech recognition. If the free tier is busy, the site plays recorded real calls instead of failing. The provider is a configuration setting, so moving to a paid or self-hosted model needs no code change.");

  // ---- 4. Integrations
  pres.addSection({ title: "Integrations" });
  s = pres.addSlide({ masterName: "Content", sectionTitle: "Integrations" });
  s.addText("Six integrations turn a phone call into a distributor order", { placeholder: "title" });
  const ints = [
    ["MdInventory2", "Distributor stock (DMS)", "Checked before any SKU is offered or added; re-checked at confirmation"],
    ["MdShoppingCart", "Order management (OMS)", "Confirmed order pushed as JSON with a unique order ID"],
    ["MdPeople", "Retailer master / CRM", "Identity, language, calling window, distributor mapping"],
    ["MdSupportAgent", "Sales-rep ticketing", "Callbacks, complaints and escalations with priority"],
    ["MdBlock", "Consent & do-not-call", "DNC flag set on request; dialler never calls flagged outlets"],
    ["MdInsights", "Market intelligence", "Competitor offers and stock-outs captured as records"],
  ];
  ints.forEach(([ic, h, body], i) => {
    const col = i % 2, row = Math.floor(i / 2);
    const x = 0.6 + col * 3.75, y = 1.5 + row * 1.8;
    card(s, C, { x, y, w: 3.55, h: 1.6, name: h + " card" });
    iconCircle(s, C, I[ic], x + 0.2, y + 0.2, 0.5, C.accent1, h);
    s.addText(h, { x: x + 0.85, y: y + 0.2, w: 2.55, h: 0.5, fontSize: 15, bold: true, color: C.text2, valign: "middle", margin: 0, isTextBox: true });
    s.addText(body, { x: x + 0.2, y: y + 0.8, w: 3.15, h: 0.75, fontSize: 13, color: C.text1, valign: "top", margin: 0, isTextBox: true });
  });
  card(s, C, { x: 8.25, y: 1.5, w: 4.45, h: 5.2, fill: C.text1, name: "Order JSON card" });
  s.addText("Order record sent to the OMS", { x: 8.45, y: 1.62, w: 4.1, h: 0.4, fontSize: 14, bold: true, color: C.accent2, margin: 0, isTextBox: true });
  const json = `{
  "order_id": "SO-91CE65BECF",
  "retailer_id": "R039",
  "distributor_id": "D004",
  "channel": "AI_TELECALL",
  "language": "Hindi",
  "lines": [
    {"sku_id": "P001",
     "quantity": 15,
     "unit_price_inr": 176,
     "line_value_inr": 2640},
    {"sku_id": "P002", "quantity": 10},
    {"sku_id": "P006", "quantity": 10}
  ],
  "order_value_inr": 5160,
  "confirmation_status":
    "CONFIRMED_BY_RETAILER",
  "retailer_confirmation_quote":
    "Haan, confirm kar dijiye."
}`;
  s.addText(json, { x: 8.45, y: 2.05, w: 4.1, h: 4.55, fontSize: 11, fontFace: "Courier New", color: "E6F0EC", valign: "top", margin: 0, isTextBox: true });
  s.addNotes("The prototype writes these records to JSONL files that stand in for the OMS and CRM APIs. The JSON shown is from a real test call. In production each becomes an idempotent API call.");

  // ---- 5. Business logic + proof
  pres.addSection({ title: "Logic and validation" });
  s = pres.addSlide({ masterName: "Content", sectionTitle: "Logic and validation" });
  s.addText("Every decision is a rule, and every brief scenario passes", { placeholder: "title" });
  const rules = [
    ["MdSchedule", "When to call", "Once 80% of the usual order cycle has passed. Ranked by overdue × monthly value, inside the preferred window."],
    ["MdRecommend", "What & how much", "Due SKUs first, citing last order. One cycle of demand, kept within 0.8–1.5× of last order and capped at stock."],
    ["MdTrendingUp", "When to cross-sell", "One offer per call, after the main items. Tag checked against history and stock; peer-outlet fallback."],
    ["MdSupportAgent", "When to escalate", "Asks for a person, complaint, discount or credit request, anger, repeated mishearing, unknown query."],
  ];
  rules.forEach(([ic, h, body], i) => {
    const col = i % 2, row = Math.floor(i / 2);
    const x = 0.6 + col * 3.95, y = 1.5 + row * 2.65;
    card(s, C, { x, y, w: 3.75, h: 2.45, name: h + " card" });
    iconCircle(s, C, I[ic], x + 0.2, y + 0.2, 0.55, C.accent1, h);
    s.addText(h, { x: x + 0.9, y: y + 0.2, w: 2.7, h: 0.55, fontSize: 16, bold: true, color: C.text2, valign: "middle", margin: 0, isTextBox: true });
    s.addText(body, { x: x + 0.2, y: y + 0.9, w: 3.35, h: 1.45, fontSize: 14, color: C.text1, valign: "top", margin: 0, isTextBox: true });
  });
  card(s, C, { x: 8.65, y: 1.5, w: 4.05, h: 5.1, fill: C.text2, name: "Validation card" });
  s.addText("19/19", { x: 8.9, y: 1.65, w: 3.6, h: 1.0, fontSize: 54, bold: true, color: C.accent2, margin: 0, fontFace: THEME.headFontFace, isTextBox: true });
  s.addText("brief scenarios pass, played by a simulated retailer and graded in code", { x: 8.9, y: 2.65, w: 3.6, h: 0.75, fontSize: 14, color: C.background1, margin: 0, isTextBox: true });
  s.addText("Caught in testing and fixed", { x: 8.9, y: 3.55, w: 3.6, h: 0.35, fontSize: 13, bold: true, color: HEX.accent6, margin: 0, isTextBox: true });
  const fixed = ["Kept Hindi after a switch to English → language detector",
                 "Promised a callback, never booked it → intent cue + retry",
                 "Read 'don't call again' as wrong person → DNC rule",
                 "Told the owner's son the order history → identity block in code",
                 "Wrote '500 ml' as Saffola Oats 500 g → size check in code"];
  s.addText(fixed.map((t, i) => ({ text: t, options: { bullet: true, breakLine: i < fixed.length - 1, paraSpaceAfter: 4 } })),
            { x: 8.9, y: 3.95, w: 3.6, h: 2.55, fontSize: 12, color: C.background1, valign: "top", margin: 0, isTextBox: true });
  s.addNotes("Scenario results with transcripts are in docs/scenario_results.md in the repository. The rules on the left are implemented in agent/logic.py and agent/session.py.");

  await pres.writeFile({ fileName: file });
  await applyTheme(file, THEME);
}

// ================================================================= SCALABILITY DECK
async function buildScale(file) {
  const { pres, C } = makePres("AI Telecalling Agent - Scalability Approach");
  const I = {};
  for (const n of ["MdTranslate", "MdPublic", "MdChecklist", "MdSpeed", "MdHub"]) I[n] = await iconPng(n);

  // ---- 1. Phased rollout
  pres.addSection({ title: "Rollout" });
  let s = pres.addSlide({ masterName: "Content", sectionTitle: "Rollout" });
  s.addText("Three gated phases from one distributor to 5 lakh outlets", { placeholder: "title" });
  const phases = [
    ["Pilot", "Months 0–3", "1 distributor · 2 languages · ~1,000 outlets",
     ["A person approves every order before release", "Live DMS stock read, OMS write in shadow mode", "Weekly review of call samples"],
     "Gate: order accuracy ≥ 99%, conversion at parity with human telecallers"],
    ["Regional", "Months 3–9", "10 distributors · 5 languages · ~50,000 outlets",
     ["Orders auto-released above a confidence threshold", "Live OMS + CRM ticketing integration", "A/B test scripts and cross-sell"],
     "Gate: escalation rate < 15%, cost per order below the human baseline"],
    ["National", "Months 9–18", "All distributors · 10+ languages · 5 lakh calls a day",
     ["Multi-region telephony, autoscaled agent tier", "Small-model routing, larger model on hard turns", "Human escalation desk with service levels"],
     "Run: daily KPIs by distributor and language"],
  ];
  phases.forEach(([name, when, scope, items, gate], i) => {
    const x = 0.6 + i * 4.15, y = 1.5, w = 3.85, h = 4.85;
    card(s, C, { x, y, w, h, fill: i === 2 ? C.text2 : C.background2, name: name + " card" });
    const dark = i === 2;
    s.addText(`${i + 1}`, { x: x + 0.25, y: y + 0.25, w: 0.6, h: 0.6, fontSize: 28, bold: true, color: C.accent2, margin: 0, isTextBox: true });
    s.addText(name, { x: x + 0.85, y: y + 0.2, w: 2.8, h: 0.45, fontSize: 22, bold: true, color: dark ? C.background1 : C.text2, margin: 0, isTextBox: true });
    s.addText(when, { x: x + 0.85, y: y + 0.62, w: 2.8, h: 0.3, fontSize: 12, color: dark ? HEX.accent6 : C.accent5, margin: 0, isTextBox: true });
    s.addText(scope, { x: x + 0.25, y: y + 1.1, w: w - 0.5, h: 0.75, fontSize: 15, bold: true, color: dark ? C.background1 : C.text1, valign: "top", margin: 0, isTextBox: true });
    s.addText(items.map((t, k) => ({ text: t, options: { bullet: true, breakLine: k < items.length - 1, paraSpaceAfter: 6 } })),
              { x: x + 0.25, y: y + 1.95, w: w - 0.5, h: 1.95, fontSize: 14, color: dark ? C.background1 : C.text1, valign: "top", margin: 0, isTextBox: true });
    s.addText(gate, { x: x + 0.25, y: y + 3.75, w: w - 0.5, h: 0.9, fontSize: 13, italic: true, color: dark ? HEX.accent2 : C.accent3, valign: "top", margin: 0, isTextBox: true });
    if (i < 2) arrowRight(s, C, x + w + 0.02, y + h / 2 - 0.16, 0.26, `Phase arrow ${i + 1}`);
  });
  s.addNotes("Timelines are a proposal. Each phase only starts once the previous phase meets its gate. The pilot keeps a human in the loop on every order to build trust with distributors.");

  // ---- 2. Capacity and cost
  pres.addSection({ title: "Capacity and cost" });
  s = pres.addSlide({ masterName: "Content", sectionTitle: "Capacity and cost" });
  s.addText("5 lakh calls a day is a peak-hour problem", { placeholder: "title" });
  s.addChart(pres.charts.BAR, [{ name: "Share of retailers", labels: ["10–12", "12–14", "15–17", "17–19"], values: [12, 29, 19, 40] }], {
    x: 0.6, y: 1.5, w: 5.6, h: 4.6, barDir: "col", chartColors: [HEX.accent6, HEX.accent6, HEX.accent6, HEX.accent1],
    showTitle: true, title: "Preferred calling window (% of retailers)", titleFontSize: 14, titleColor: HEX.dk1, titleFontFace: "+mn-lt",
    showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: '0"%"', dataLabelFontSize: 13, dataLabelColor: HEX.dk1, dataLabelFontFace: "+mn-lt",
    catAxisLabelColor: "5E6E6C", catAxisLabelFontSize: 13, catAxisLabelFontFace: "+mn-lt", valAxisHidden: true,
    valGridLine: { style: "none" }, catGridLine: { style: "none" }, showLegend: false, objectName: "Calling window chart",
  });
  s.addText("Source: Retailer_Preferences, 100 outlets in the case data", { x: 0.6, y: 6.2, w: 5.6, h: 0.3, fontSize: 10, color: C.accent5, margin: 0, isTextBox: true });
  const st = [
    ["≈ 4,200", "concurrent calls in the 5–7 PM peak", "200,000 calls in 2 hours × 2.5 min; ≈ 6,700 lines with retries"],
    ["≈ 2,600", "concurrent calls if the peak is flattened", "Spread over all 8 window hours; due outlets can move ±1 day"],
    ["58k", "tokens per order call (measured)", "14 model requests for the brief's example order on Gemini Flash-Lite"],
    ["≈ ₹0.5", "AI cost per call at small-model list prices", "vs ≈ ₹12–15 for a human telecaller call (assumption to validate)"],
  ];
  st.forEach(([big, label, sub], i) => {
    const y = 1.5 + i * 1.25;
    s.addText(big, { x: 6.7, y, w: 2.3, h: 0.75, fontSize: 32, bold: true, color: i < 2 ? C.accent1 : C.accent4, margin: 0, valign: "middle", fontFace: THEME.headFontFace, isTextBox: true });
    s.addText(label, { x: 9.1, y, w: 3.6, h: 0.45, fontSize: 15, bold: true, color: C.text1, margin: 0, valign: "top", isTextBox: true });
    s.addText(sub, { x: 9.1, y: y + 0.45, w: 3.6, h: 0.65, fontSize: 12, color: C.accent5, margin: 0, valign: "top", isTextBox: true });
  });
  s.addText("Latency (measured live): 1.5–3 s for most turns on the free tier, slower on cold starts. Target under 1.5 s with streaming speech and a paid tier.",
            { x: 6.7, y: 6.55, w: 6.0, h: 0.4, fontSize: 12, italic: true, color: C.text2, margin: 0, isTextBox: true });
  s.addNotes("Assumptions: average connected call 2.5 minutes; 1.6 dial attempts per connected call; flattened case = 5 lakh calls x 2.5 min spread over the 8 hours of calling windows (10-12, 12-14, 15-17, 17-19); INR 85 per USD; small-model list price about USD 0.10 per million input tokens. Token count is measured from a real prototype call. All cost figures are estimates to be confirmed in the pilot.");

  // ---- 3. Geographies and languages
  pres.addSection({ title: "Geographies and languages" });
  s = pres.addSlide({ masterName: "Content", sectionTitle: "Geographies and languages" });
  s.addText("Languages are config; the pilot proves the payoff", { placeholder: "title" });
  s.addChart(pres.charts.BAR, [{ name: "Retailers", labels: ["Hindi", "Tamil", "Gujarati", "Marathi", "Telugu", "Kannada", "Malayalam", "Bengali", "Odia", "Assamese"],
                                  values: [30, 15, 10, 10, 10, 5, 5, 5, 5, 5] }], {
    x: 0.6, y: 1.5, w: 4.6, h: 5.1, barDir: "bar", chartColors: [HEX.accent1],
    showTitle: true, title: "Retailers by preferred language (sample of 100)", titleFontSize: 13, titleColor: HEX.dk1, titleFontFace: "+mn-lt",
    showValue: true, dataLabelPosition: "outEnd", dataLabelFontSize: 12, dataLabelColor: HEX.dk1, dataLabelFontFace: "+mn-lt",
    catAxisLabelColor: "5E6E6C", catAxisLabelFontSize: 12, catAxisLabelFontFace: "+mn-lt", catAxisOrientation: "maxMin",
    valAxisHidden: true, valGridLine: { style: "none" }, catGridLine: { style: "none" }, showLegend: false, objectName: "Language chart",
  });
  const pillars = [
    ["MdTranslate", "Languages", "Native-script replies and a code-level language-switch check are built in for 10 languages (tested in Hindi, Tamil and English). Each new language adds an STT/TTS voice, a brand and SKU vocabulary list, and a pass of the scenario suite."],
    ["MdPublic", "Geographies and compliance", "Distributor clusters map to regions; a stateless agent tier scales out per region and data stays in India. The scenario suite runs on every change, DNC and consent follow TRAI DLT rules."],
    ["MdChecklist", "Business impact to prove in the pilot", "Every due outlet called in its window and language (31 of 100 today). One cross-sell per call, median ₹468 (~8% of a typical order): +2–3% order value at 25–35% uptake. 43 of 100 outlets have a due item out of stock. ≈ ₹0.5 AI cost per call."],
  ];
  pillars.forEach(([ic, h, body], i) => {
    const y = 1.5 + i * 1.75;
    card(s, C, { x: 5.6, y, w: 7.1, h: 1.55, name: h + " card" });
    iconCircle(s, C, I[ic], 5.8, y + 0.22, 0.6, C.accent1, h);
    s.addText(h, { x: 6.6, y: y + 0.15, w: 5.9, h: 0.4, fontSize: 16, bold: true, color: C.text2, margin: 0, isTextBox: true });
    s.addText(body, { x: 6.6, y: y + 0.55, w: 5.9, h: 0.95, fontSize: 13, color: C.text1, valign: "top", margin: 0, isTextBox: true });
  });
  s.addNotes("The language mix in the sample shows why the agent cannot be Hindi-only: 70% of retailers prefer another language. The provider-agnostic LLM layer lets each region use the model that handles its languages best. Business impact (computed from the case workbook): 31 callable outlets are due today; the agent's cross-sell offer has a median value of INR 468, about 8% of a typical order, so 25-35% uptake adds about 2-3% to order value and one SKU to the outlet's range (10 of 20 today); 43 outlets have a due SKU out of stock at their distributor, which the agent logs as lost demand. Productivity: a telecaller makes about 80-100 calls a day, the agent tier makes thousands at once and people handle only escalations. Conversion is A/B-tested against human telecallers in the pilot.");

  await pres.writeFile({ fileName: file });
  await applyTheme(file, THEME);
}

(async () => {
  await buildSolution("Solution_Presentation.pptx");
  await buildScale("Scalability_Approach.pptx");
  console.log("Wrote Solution_Presentation.pptx and Scalability_Approach.pptx");
})();
