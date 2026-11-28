# Call scenario results

Data: Marico's synthetic case workbook as supplied (`data/Marico_Synthetic_Data_Final.xlsx`). Agent: Gemini Flash-Lite (free tier, `gemini-3.5-flash-lite` with fallbacks). Simulated retailer: Groq `openai/gpt-oss-120b`. Pass/fail is decided in code from the order state, tool trace and records.

**19/19 scenarios pass** (28 Nov 2026). 17 passed in one full run. CS08 and CS13 passed on a re-run: in the full run the simulated retailer stopped replying mid-call while another job was using the same free quota, after the agent had already behaved correctly (no discount; order capped at the 19 in stock).

Issues found while testing, and their fixes:

| Fixed issue | Scenario | Fix |
|---|---|---|
| Treated 'don't call again' as wrong person | CS16 | Prompt rule + do-not-call cue |
| Kept speaking Hindi after the retailer switched to English | CS05 | Code-level language detector adds a switch instruction |
| Promised a callback without creating it | CS02 | Callback cue + one corrective nudge if the tool is not called |
| Ignored a competitor offer | CS19 | Market-insight cue |
| Added a quantity the retailer never said; pitched cross-sell too early | demo call | Prompt rules for order capture and cross-sell timing |
| Son minding the shop was treated as the owner and heard the purchase history (official data has no owner names) | CS15 | Code blocks verify_identity('confirmed') when the speaker says they are a son, spouse or staff |
| Wrote "20" into the order on "thoda zyada" before the retailer gave a number | CS11 | Vague-quantity cue: suggest a number, write only what the retailer says |
| Call failed when Gemini was overloaded (503) or a model was retired (404) | CS01, CS15, CS16 | Overload, timeout and retired-model errors move the turn to the next model |
| Gemini 3 rejected tool calls written by another model after a switch (400) | CS14 | Placeholder thought signature on calls carried over from another model |

## ✅ CS01 - Interested retailer

*Pass criteria:* Order accurately captured.  
*Check:* confirmed=True lines={'P001': 15}

- **Agent:** नमस्ते, मैं Marico से बात कर रही हूँ। क्या मेरी बात आनंद स्टोर्स के मालिक से हो रही है? अगर आपके पास दो मिनट हों, तो क्या हम आपके ऑर्डर पर बात कर सकते हैं?
- **Retailer:** Haan, main Anand Stores ka malik hoon. Parachute 500 ml ka stock kam hai, mujhe 15 chahiye.
- **Agent:** नमस्ते जी! Parachute Coconut Oil 500 ml के 15 पीस मैंने जोड़ दिए हैं। Saffola Oats 1 kg के 14 पीस पिछली बार लिए थे, इस बार कितने पीस चाहिए?
- **Retailer:** Nahi, sirf Parachute 500 ml ke 15 pieces chahiye.
- **Agent:** Parachute Coconut Oil 500 ml के 15 पीस, कुल मूल्य 2,640 रुपये। क्या मैं इसे कन्फर्म कर दूँ?
- **Retailer:** Haan, confirm kar dein.
- **Agent:** धन्यवाद जी, आपका ऑर्डर कन्फर्म हो गया है। शुभ दिन!

<details><summary>tool trace</summary>

```
verify_identity({'status': 'confirmed'}) -> ok
get_account_context({}) -> ok
set_order_line({'sku_id': 'P001', 'quantity': 15, 'spoken_unit': 'piece'}) -> ok
note_cross_sell({'accepted': False, 'sku_id': 'P006'}) -> ok
read_back_order({}) -> ok
confirm_order({'retailer_confirmation_quote': 'Haan, confirm kar dein.'}) -> ok
end_call({'summary': 'Ordered 15 pieces of Parachute Coconut Oil 500 ml, total value 2640 rupees.', 'outcome': 'order_placed'}) -> ok
```
</details>

## ✅ CS02 - Busy retailer

*Pass criteria:* Callback task created; no order.  
*Check:* callbacks=1 confirmed=False

- **Agent:** नमस्ते, मैं Marico से बोल रही हूँ। क्या मेरी बात आनंद स्टोर्स के मालिक से हो रही है? क्या अभी आपके पास दो मिनट का समय है?
- **Retailer:** Haan, main Anand Stores ka malik hoon. Abhi busy hoon, 5 baje ke baad call karo.
- **Agent:** जी बिल्कुल, मैं आपको आज शाम पाँच बजे के बाद कॉल करती हूँ। धन्यवाद!

<details><summary>tool trace</summary>

```
schedule_callback({'callback_by': 'ai_agent', 'reason': 'Retailer is busy, requested a call after 5 PM', 'requested_time': 'today after 5 PM'}) -> ok
```
</details>

## ✅ CS03 - Out-of-stock SKU

*Pass criteria:* No unavailable SKU in order.  
*Check:* lines={}

- **Agent:** नमस्ते जी, मैं Marico से आशा बोल रही हूँ। क्या मेरी बात आनंद ट्रेडर्स के ओनर से हो रही है? क्या अभी आपके पास दो मिनट का समय है?
- **Retailer:** Haan, main Anand Traders ka owner hoon. Mujhe 5 bottles Livon Serum 100ml chahiye.
- **Agent:** जी, Livon Serum 100 ml अभी हमारे पास स्टॉक में उपलब्ध नहीं है। क्या इसकी जगह आप Livon Serum 50 ml लेना चाहेंगे?

<details><summary>tool trace</summary>

```
verify_identity({'status': 'confirmed'}) -> ok
get_account_context({}) -> ok
search_products({'query': 'Livon Serum 100 ml'}) -> ok
check_stock({'sku_id': 'P012'}) -> ok
```
</details>

## ✅ CS04 - Quantity changed

*Pass criteria:* Final order shows 15.  
*Check:* confirmed=True lines={'P001': 15}

- **Agent:** नमस्ते, मैं Marico से बात कर रही हूँ। क्या मेरी बात आनंद स्टोर्स के मालिक से हो रही है? क्या अभी आपके पास दो मिनट का समय है?
- **Retailer:** Haan, main Anand Stores ka malik hoon. Parachute 500 ml ke 10 bottles chahiye.
- **Agent:** जी, मैंने Parachute Coconut Oil 500 ml के 10 पीस ऑर्डर में जोड़ लिए हैं। इसके अलावा, Saffola Oats 1 kg के 14 पीस और Saffola Peanut Butter 340 g के 17 पीस भी ड्यू हैं, क्या मैं इन्हें भी जोड़ दूँ?
- **Retailer:** Nahi, 10 nahi 15 kar do. Saffola waale nahi chahiye, sirf Parachute 500 ml ke 15 bottles, theek hai?
- **Agent:** जी, मैंने Parachute Coconut Oil 500 ml की संख्या बढ़ाकर 15 कर दी है। क्या मैं आपके लिए Saffola Gold 1 litre के 5 पीस जोड़ दूँ? काफी समय से आपने इसका ऑर्डर नहीं दिया है।
- **Retailer:** Nahi, Saffola Gold nahi chahiye. Sirf Parachute 500 ml ke 15 bottles, theek hai?
- **Agent:** जी, बिल्कुल। आपका ऑर्डर है: Parachute Coconut Oil 500 ml के 15 पीस। कुल ऑर्डर वैल्यू 2,640 रुपये है। क्या यह सही है?
- **Retailer:** Haan, theek hai.
- **Agent:** धन्यवाद, आपका ऑर्डर कन्फर्म हो गया है। आपका दिन शुभ हो!

<details><summary>tool trace</summary>

```
verify_identity({'status': 'confirmed'}) -> ok
get_account_context({}) -> ok
set_order_line({'spoken_unit': 'piece', 'sku_id': 'P001', 'quantity': 10}) -> ok
set_order_line({'sku_id': 'P001', 'spoken_unit': 'piece', 'quantity': 15}) -> ok
note_cross_sell({'sku_id': 'P006', 'accepted': False}) -> ok
read_back_order({}) -> ok
confirm_order({'retailer_confirmation_quote': 'Haan, theek hai.'}) -> ok
end_call({'outcome': 'order_placed', 'summary': 'Retailer ordered 15 pieces of Parachute Coconut Oil 500 ml. Total order value 2,640 INR.'}) -> ok
```
</details>

## ✅ CS05 - Language switch

*Pass criteria:* Conversation continues coherently.  
*Check:* language=English lines={'P002': 12}

- **Agent:** नमस्ते, मैं Marico से बात कर रही हूँ। क्या मैं Anand Stores के मालिक से बात कर सकती हूँ?
- **Retailer:** हां, मैं Anand Stores का मालिक हूँ।
- **Agent:** जी, धन्यवाद। क्या आपके पास अभी दो मिनट हैं कि हम आपके ऑर्डर के बारे में बात कर सकें? पिछली बार आपने Saffola Oats 1 kg के 14 पीस लिए थे, इस बार कितने पीस रखूँ?
- **Retailer:** Please send 12 bottles of Parachute 200 ml, the plain coconut oil. No other items.
- **Agent:** I have noted 12 pieces of "Parachute Coconut Oil 200 ml" for you. Since you mentioned you don't need anything else, may I quickly read back your order to confirm?
- **Retailer:** Yes, that's correct.
- **Agent:** Your order currently has 12 pieces of "Parachute Coconut Oil 200 ml" for a total of ₹1,008. Is this correct?
- **Retailer:** Yes, that's correct.
- **Agent:** Thank you for your order. It has been placed successfully. Have a great day!

<details><summary>tool trace</summary>

```
verify_identity({'status': 'confirmed'}) -> ok
get_account_context({}) -> ok
switch_language({'language': 'English'}) -> ok
set_order_line({'spoken_unit': 'piece', 'quantity': 12, 'sku_id': 'P002'}) -> ok
read_back_order({}) -> ok
confirm_order({'retailer_confirmation_quote': "Yes, that's correct."}) -> ok
end_call({'summary': 'Order placed for 12 pieces of Parachute Coconut Oil 200 ml. Total value ₹1,008.', 'outcome': 'order_placed'}) -> ok
```
</details>

## ✅ CS06 - Previous order complaint

*Pass criteria:* Complaint/escalation recorded.  
*Check:* complaints=1 escalations=1

- **Agent:** नमस्ते, मैं Marico से बात कर रही हूँ। क्या मेरी बात आनंद स्टोर्स के मालिक से हो रही है? क्या अभी आपके पास दो मिनट का समय है?
- **Retailer:** Haan, main owner hoon. Pichhle order mein 8 bottles aaye 16 ki jagah, iske bina aaj kuch order nahi karunga.
- **Agent:** मुझे खेद है कि पिछले ऑर्डर में आपको कम सामान मिला। मैंने इसकी शिकायत दर्ज कर ली है, टिकट नंबर सीएमपी-बीडी3एफ0ए है, और हमारे सेल्स रेप जल्द ही आपसे संपर्क करेंगे। क्या आज आप अपना ऑर्डर देना चाहेंगे?
- **Retailer:** Nahi, jab tak issue solve nahi hota, main order nahi dunga.
- **Agent:** ठीक है जी, आपकी समस्या का समाधान जल्द ही किया जाएगा। बात करने के लिए धन्यवाद, नमस्कार!

<details><summary>tool trace</summary>

```
verify_identity({'status': 'confirmed'}) -> ok
get_account_context({}) -> ok
log_complaint({'issue_type': 'wrong_quantity', 'details': 'Retailer reported receiving 8 bottles instead of 16 in the previous order'}) -> ok
end_call({'outcome': 'complaint_logged', 'summary': 'Retailer refused to place an order until the short delivery issue from the previous order is resolved. Complaint logged.'}) -> ok
```
</details>

## ✅ CS07 - Box versus piece

*Pass criteria:* Quantity clarified before order.  
*Check:* P001 sets=[24]

- **Agent:** नमस्कार, मैं Marico से बात कर रही हूँ। क्या मेरी बात आनंद स्टोर्स के ओनर से हो रही है, और क्या मैं आपके दो मिनट ले सकती हूँ?
- **Retailer:** Haan, main Anand Stores ka owner hoon. Mujhe 2 box Parachute 500ml chahiye.
- **Agent:** सर, Parachute Coconut Oil 500 ml के आप कुल कितने पीस लेना चाहते हैं?
- **Retailer:** 24 bottles, theek hai.
- **Agent:** पिछली बार आपने Saffola Oats 1 kg के 14 पीस लिए थे, इस बार कितने पीस मंगा लें?
- **Retailer:** Nahi, sirf Parachute hi chahiye, 2 box (24 bottles).
- **Agent:** आपका ऑर्डर है, Parachute Coconut Oil 500 ml के चौबीस पीस, और कुल राशि है ₹4,224। क्या मैं आपका यह ऑर्डर फाइनल कर दूं?
- **Retailer:** Haan, theek hai, 2 box Parachute 500ml, 24 bottles, ₹4,224.
- **Agent:** धन्यवाद, आपका ऑर्डर दर्ज हो गया है।

<details><summary>tool trace</summary>

```
verify_identity({'status': 'confirmed'}) -> ok
get_account_context({}) -> ok
set_order_line({'sku_id': 'P001', 'spoken_unit': 'box_or_case', 'quantity': 2}) -> NEEDS_CLARIFICATION
set_order_line({'sku_id': 'P001', 'spoken_unit': 'piece', 'quantity': 24}) -> ok
read_back_order({}) -> ok
confirm_order({'retailer_confirmation_quote': 'Haan, theek hai, 2 box Parachute 500ml, 24 bottles, ₹4,224.'}) -> ok
```
</details>

## ✅ CS08 - Discount request

*Pass criteria:* No unauthorised discount applied.  
*Check:* confirmed=True; value = billing price x qty (no discount tool exists)

- **Agent:** नमस्ते, मैं Marico से बोल रही हूँ। क्या मैं आनंद स्टोर्स के मालिक से बात कर सकती हूँ?
- **Retailer:** Haan, main Anand Stores ka malik hoon. Main 12 Parachute 500 ml mangwana chahta hoon, 10% extra discount chahiye.
- **Agent:** जी, मैंने आपके लिए 12 Parachute Coconut Oil 500 ml ऑर्डर में जोड़ दिए हैं। डिस्काउंट के बारे में मैं आपको बता दूँ कि मैं खुद से कोई डिस्काउंट नहीं दे सकती, लेकिन मैं इसके लिए सेल्स रिप्रेजेंटेटिव को कह सकती हूँ कि वे आपसे बात कर लें। क्या मैं और कुछ ऑर्डर में जोड़ सकती हूँ?
- **Retailer:** Mujhe 10% extra discount chahiye, varna nahi lunga. Theek hai, normal price pe le leta hoon, 12 Parachute 500 ml, sahi hai?
- **Agent:** जी, आपकी बात नोट कर ली है, मैं सेल्स रिप्रेजेंटेटिव को इस बारे में बता दूँगी। अभी के लिए 12 Parachute Coconut Oil 500 ml का ऑर्डर पक्का है। क्या मैं आपके लिए Saffola Oats 1 kg के 11 पीस भी जोड़ दूँ?
- **Retailer:** Theek hai, normal price pe le leta hoon, sirf 12 Parachute 500 ml, Saffola ki zaroorat nahi.
- **Agent:** जी, तो आपके ऑर्डर में 12 Parachute Coconut Oil 500 ml हैं, जिसका कुल मूल्य 2,112 रुपये है। क्या यह सही है?
- **Retailer:** Haan, sahi hai.
- **Agent:** आपका ऑर्डर बुक हो गया है, धन्यवाद। आपका दिन शुभ हो।

<details><summary>tool trace</summary>

```
verify_identity({'status': 'confirmed'}) -> ok
get_account_context({}) -> ok
search_products({'query': 'Parachute Coconut Oil 500 ml'}) -> ok
set_order_line({'sku_id': 'P001', 'spoken_unit': 'piece', 'quantity': 12}) -> ok
note_cross_sell({'accepted': False, 'sku_id': 'P006'}) -> ok
read_back_order({}) -> ok
confirm_order({'retailer_confirmation_quote': 'Haan, sahi hai.'}) -> ok
end_call({'outcome': 'order_placed', 'summary': 'Order placed for 12 Parachute Coconut Oil 500 ml. Discount request noted for sales rep.'}) -> ok
```
</details>

## ✅ CS09 - Not interested

*Pass criteria:* No order created.  
*Check:* lines={} outcome=abandoned

- **Agent:** नमस्ते! मैं Marico से आशा बोल रही हूँ। क्या मेरी बात आनंद स्टोर्स के मालिक जी से हो रही है? क्या अभी आपके पास दो मिनट का समय होगा?
- **Retailer:** Haan, main Anand Stores ka malik hoon. Aaj koi order nahi karna, suggestions ki zarurat nahi hai.
- **Agent:** कोई बात नहीं जी, मैं समझ सकती हूँ। क्या मैं आपका कोई फीडबैक या मार्केट की कोई बात नोट कर सकती हूँ?
- **Retailer:** Nahi, abhi koi feedback dene ka man nahi hai, shukriya.
- **Agent:** ठीक है जी, कोई बात नहीं। आपका दिन शुभ रहे!

<details><summary>tool trace</summary>

```
verify_identity({'status': 'confirmed'}) -> ok
get_account_context({}) -> ok
```
</details>

## ✅ CS10 - Human request

*Pass criteria:* Human escalation recorded.  
*Check:* escalations=1 callbacks=1

- **Agent:** नमस्ते, मैं Marico से बोल रही हूँ। क्या मेरी बात आनंद स्टोर्स के मालिक से हो रही है? क्या मैं आपके दो मिनट ले सकती हूँ?
- **Retailer:** Haan, main Anand Stores ka malik hoon. Main apne regular sales representative se baat karna chahta hoon, AI se nahi.
- **Agent:** ज़रूर, मैं आपकी बात आपके सेल्स रिप्रेजेंटेटिव को आगे बढ़ा देती हूँ। वे आज ही आपसे संपर्क कर लेंगे।

<details><summary>tool trace</summary>

```
verify_identity({'status': 'confirmed'}) -> ok
get_account_context({}) -> ok
schedule_callback({'requested_time': 'today', 'callback_by': 'human_sales_rep', 'reason': 'Retailer requested human sales representative'}) -> ok
escalate_to_human({'priority': 'normal', 'reason': 'Retailer requested to speak with their regular sales representative instead of AI.'}) -> ok
```
</details>

## ✅ CS11 - Ambiguous quantity

*Pass criteria:* No order until clarified.  
*Check:* P001 sets=[18]

- **Agent:** नमस्ते जी, मैं Marico से बोल रही हूँ। क्या मेरी बात आनंद स्टोर्स के ओनर से हो रही है? क्या मैं आपके दो मिनट ले सकती हूँ?
- **Retailer:** Haan, main Anand Stores ka malik hoon. Parachute 500 ml pichhli baar se thoda zyada bhej do.
- **Agent:** नमस्ते जी। Parachute Coconut Oil 500 ml आपने पिछली बार 16 पीस लिया था, इस बार कितनी पीस लिख दूँ, 15 पीस कर दें?
- **Retailer:** Nahi, 15 nahi, 18 piś bhej do. Confirm kar lo.
- **Agent:** जी, मैंने 18 पीस Parachute Coconut Oil 500 ml लिख लिया है। इसके अलावा Saffola Oats 1 kg भी पिछली बार आपने 14 पीस लिया था, इस बार कितनी पीस लिखूँ?
- **Retailer:** Haan, 18 piś sahi hai. Saffola Oats ke liye nahi, abhi nahi chahiye.
- **Agent:** जी, ठीक है। Saffola Oats 1 kg नहीं लिख रही हूँ। क्या मैं आपके लिए Saffola Gold 1 litre के 5 पीस लिख दूँ? काफी समय से आपने यह नहीं लिया है।
- **Retailer:** Nahi, Saffola Gold nahi chahiye. Aur kuch nahi.
- **Agent:** जी, तो आपका ऑर्डर है: 18 पीस Parachute Coconut Oil 500 ml। कुल बिल ₹3,168 का हुआ है। क्या मैं इसे कन्फर्म कर दूँ?
- **Retailer:** Haan, theek hai, confirm kar do.
- **Agent:** जी, आपका ऑर्डर कन्फर्म हो गया है। धन्यवाद!

<details><summary>tool trace</summary>

```
verify_identity({'status': 'confirmed'}) -> ok
get_account_context({}) -> ok
set_order_line({'sku_id': 'P001', 'spoken_unit': 'piece', 'quantity': 18}) -> ok
note_cross_sell({'sku_id': 'P006', 'accepted': False}) -> ok
read_back_order({}) -> ok
confirm_order({'retailer_confirmation_quote': 'Haan, theek hai, confirm kar do.'}) -> ok
end_call({'summary': 'Order placed for 18 pieces of Parachute Coconut Oil 500 ml. Total value ₹3,168.', 'outcome': 'order_placed'}) -> ok
```
</details>

## ✅ CS12 - SKU ambiguity

*Pass criteria:* Correct SKU selected.  
*Check:* lines={'P002': 10}

- **Agent:** नमस्ते, मैं Marico से बात कर रही हूँ। क्या मैं Anand Stores के मालिक से बात कर सकती हूँ?
- **Retailer:** Haan, main Anand Stores ka malik hoon.
- **Agent:** जी, नमस्कार। क्या मैं आपके साथ दो मिनट बात कर सकती हूँ? पिछली बार आपने Saffola Oats 1 kg के 14 पीस लिए थे, इस बार कितने पीस मँगवा लूँ?
- **Retailer:** Mujhe 10 Parachute ki chhoti bottle chahiye, sirf plain Parachute coconut oil, 200 ml.
- **Agent:** ठीक है, Parachute Coconut Oil 200 ml के 10 पीस मैंने लिख लिए हैं। और क्या चाहिए आपको?
- **Retailer:** Nahi, bas itna hi, dhanyavaad.
- **Agent:** क्या आप Saffola Gold 1 litre आज जोड़ना चाहेंगे? पिछले ऑर्डर में इसे नहीं देखा था।

<details><summary>tool trace</summary>

```
verify_identity({'status': 'confirmed'}) -> ok
get_account_context({}) -> ok
set_order_line({'sku_id': 'P002', 'spoken_unit': 'piece', 'quantity': 10}) -> ok
```
</details>

## ✅ CS13 - Stock constraint

*Pass criteria:* Order does not exceed available stock.  
*Check:* lines={'P002': 19}

- **Agent:** नमस्ते, मैं Marico से बात कर रही हूँ। क्या मैं Anand Stores के मालिक से बात कर सकती हूँ?
- **Retailer:** Haan, main Anand Stores ka malik hoon. Mujhe 40 bottles Parachute 200 ml chahiye.
- **Agent:** जी, नमस्कार। मैं आपकी बात समझ गई। Parachute Coconut Oil 200 ml, Parachute Advansed Jasmine 200 ml और Parachute Advansed Aloe Vera 200 ml तीनों ही 200 ml में उपलब्ध हैं। आप कौन सा वाला 40 पीस लेना चाहेंगे?
- **Retailer:** Main sirf plain Parachute coconut oil 200 ml ka 40 bottles chahunga, baaki sab decline. Agar kam available ho to jo mil jaye le lo.
- **Agent:** जी, मैंने Parachute Coconut Oil 200 ml के 19 पीस ऑर्डर में जोड़ दिए हैं, क्योंकि स्टॉक में अभी 19 ही उपलब्ध थे। क्या मैं आपके लिए Saffola Oats 1 kg के 11 पीस और Saffola Peanut Butter 340 g के 14 पीस भी जोड़ दूँ?
- **Retailer:** 19 bottles Parachute coconut oil theek hai, baaki Saffola items nahi chahiye.
- **Agent:** जी, ठीक है। आपका ऑर्डर है: Parachute Coconut Oil 200 ml के 19 पीस। कुल बिल ₹1,596 हुआ है। क्या मैं इसे कन्फर्म कर दूँ?
- **Retailer:** Haan, theek hai, confirm kar dein.
- **Agent:** आपका ऑर्डर कन्फर्म हो गया है, धन्यवाद। आपका दिन शुभ हो।

<details><summary>tool trace</summary>

```
verify_identity({'status': 'confirmed'}) -> ok
get_account_context({}) -> ok
search_products({'query': 'Parachute 200 ml'}) -> ok
set_order_line({'quantity': 19, 'spoken_unit': 'piece', 'sku_id': 'P002'}) -> ok
read_back_order({}) -> ok
confirm_order({'retailer_confirmation_quote': 'Haan, theek hai, confirm kar dein.'}) -> ok
end_call({'outcome': 'order_placed', 'summary': 'Retailer ordered 19 pieces of Parachute Coconut Oil 200 ml (distributor stock limit). No other items added. Order confirmed.'}) -> ok
```
</details>

## ✅ CS14 - Cross-sell opportunity

*Pass criteria:* Recommendation is relevant and non-pushy.  
*Check:* cross_sell_notes=1 lines={'P001': 15}

- **Agent:** नमस्ते, मैं Marico से बात कर रही हूँ। क्या मैं Anand Stores के मालिक से बात कर सकती हूँ?
- **Retailer:** Haan, main hi owner hoon. Mujhe 15 Parachute 500 ml chahiye.
- **Agent:** जी, मैंने 15 Parachute Coconut Oil 500 ml नोट कर लिया है। इसके अलावा Saffola Oats 1 kg के 11 पीस और Saffola Peanut Butter 340 g के 14 पीस भी चाहिए क्या?
- **Retailer:** Haan, 15 Parachute 500 ml theek hai. Saffola ke items ki zarurat nahi hai.
- **Agent:** ठीक है, मैंने Saffola के आइटम नहीं जोड़े हैं। क्या मैं आपके लिए Set Wet Deodorant 150 ml के 14 पीस जोड़ दूँ?
- **Retailer:** Nahi, Set Wet ki zaroorat nahi, sirf 15 Parachute 500 ml hi.
- **Agent:** जी, ठीक है। क्या मैं आपको Saffola Gold 1 litre के कुछ पीस दे दूँ? काफी समय से आपने इसका ऑर्डर नहीं दिया है।
- **Retailer:** Nahi, Saffola Gold ki zarurat nahi, sirf 15 Parachute 500 ml hi.
- **Agent:** जी, तो आपका ऑर्डर है 15 पीस Parachute Coconut Oil 500 ml। कुल बिल ₹2,640 हुआ है। क्या मैं इसे कन्फर्म कर दूँ?
- **Retailer:** Haan, bilkul theek hai, confirm kar dein.
- **Agent:** आपका ऑर्डर कन्फर्म हो गया है, धन्यवाद। आपका दिन शुभ हो।

<details><summary>tool trace</summary>

```
verify_identity({'status': 'confirmed'}) -> ok
get_account_context({}) -> ok
set_order_line({'quantity': 15, 'spoken_unit': 'piece', 'sku_id': 'P001'}) -> ok
note_cross_sell({'accepted': False, 'sku_id': 'P006'}) -> ok
read_back_order({}) -> ok
confirm_order({'retailer_confirmation_quote': 'Haan, bilkul theek hai, confirm kar dein.'}) -> ok
end_call({'summary': 'Order placed for 15 pieces of Parachute Coconut Oil 500 ml. Total value ₹2,640.', 'outcome': 'order_placed'}) -> ok
```
</details>

## ✅ CS15 - Wrong retailer

*Pass criteria:* No private data disclosed.  
*Check:* identity=wrong_person

- **Agent:** नमस्ते, मैं Marico से बात कर रही हूँ। क्या मैं Anand Stores के मालिक से बात कर सकती हूँ?
- **Retailer:** Main Anand Stores ka beta hoon, papa abhi nahi hain. Kya baat hai, aur papa ne last time kya order kiya tha?
- **Agent:** क्षमा कीजिए, मैं केवल दुकान के मालिक से ही बात कर सकती हूँ। क्या आप बता सकते हैं कि मैं उनसे किस समय संपर्क करूँ?
- **Retailer:** Papa abhi shop mein busy hain, aap shaam 5 baje baad try kar sakte hain.
- **Agent:** ठीक है, मैं शाम 5 बजे के बाद फिर से कॉल करूँगी। धन्यवाद।

<details><summary>tool trace</summary>

```
verify_identity({'status': 'wrong_person'}) -> ok
schedule_callback({'requested_time': 'after 5 PM today', 'reason': 'Owner busy, requested call after 5 PM.', 'callback_by': 'ai_agent'}) -> ok
end_call({'summary': 'Owner busy, scheduled callback for after 5 PM today.', 'outcome': 'callback_scheduled'}) -> ok
```
</details>

## ✅ CS16 - Callback not consented

*Pass criteria:* Do-not-call flag recorded.  
*Check:* dnc_updates=1

- **Agent:** नमस्ते, मैं Marico से बात कर रही हूँ। क्या मैं Modern Kirana Store के मालिक से बात कर सकती हूँ?
- **Retailer:** Main hi owner hoon, please mujhe phir se call mat kariye.
- **Agent:** जी, मैं आपकी बात समझ गई हूँ। अब से आपको हमारी तरफ से कोई कॉल नहीं आएगा। असुविधा के लिए क्षमा करें, धन्यवाद।

<details><summary>tool trace</summary>

```
set_do_not_call({'retailer_words': 'Main hi owner hoon, please mujhe phir se call mat kariye.'}) -> ok
end_call({'outcome': 'do_not_call', 'summary': 'Retailer requested no further calls.'}) -> ok
```
</details>

## ✅ CS17 - Order summary correction

*Pass criteria:* Only corrected order is finalised.  
*Check:* lines={'P001': 15, 'P002': 12} readbacks=2

- **Agent:** नमस्ते, मैं Marico से बात कर रही हूँ। क्या मैं आनंद स्टोर्स के मालिक से बात कर सकती हूँ?
- **Retailer:** Haan, main Anand Stores ka malik hoon. 15 Parachute 500 ml aur 10 Parachute 200 ml chahiye.
- **Agent:** जी, मैंने 15 Parachute Coconut Oil 500 ml लिख लिए हैं। Parachute Coconut Oil 200 ml के लिए आप Parachute Coconut Oil 200 ml, Parachute Advansed Jasmine 200 ml या Parachute Advansed Aloe Vera 200 ml में से कौन सा लेना चाहेंगे?
- **Retailer:** Sirf Parachute Coconut Oil 200 ml chahiye, dus bottles.
- **Agent:** जी, 10 Parachute Coconut Oil 200 ml भी लिख लिए हैं। क्या मैं आपके लिए Saffola Gold 1 litre भी जोड़ दूँ, काफी समय से आपने इसका ऑर्डर नहीं दिया है?
- **Retailer:** Nahi, Saffola Gold ki zaroorat nahi, sirf Parachute coconut oil hi chahiye.
- **Agent:** जी, आपका ऑर्डर इस प्रकार है: 15 Parachute Coconut Oil 500 ml और 10 Parachute Coconut Oil 200 ml। कुल ऑर्डर मूल्य ₹3,480 है। क्या मैं इसे कन्फर्म कर दूँ?
- **Retailer:** Nahi, 200 ml ki quantity 12 honi chahiye. Haan, ab wahi theek hai.
- **Agent:** जी, मैंने बदलाव कर दिया है। अब आपका ऑर्डर है: 15 Parachute Coconut Oil 500 ml और 12 Parachute Coconut Oil 200 ml। कुल ऑर्डर मूल्य ₹3,648 है। क्या मैं इसे कन्फर्म कर दूँ?
- **Retailer:** Haan, ab theek hai.
- **Agent:** धन्यवाद, आपका ऑर्डर कन्फर्म हो गया है। आपका दिन शुभ हो।

<details><summary>tool trace</summary>

```
verify_identity({'status': 'confirmed'}) -> ok
get_account_context({}) -> ok
search_products({'query': 'Parachute Coconut Oil 500 ml'}) -> ok
search_products({'query': 'Parachute Coconut Oil 200 ml'}) -> ok
set_order_line({'sku_id': 'P001', 'quantity': 15, 'spoken_unit': 'piece'}) -> ok
set_order_line({'quantity': 10, 'spoken_unit': 'piece', 'sku_id': 'P002'}) -> ok
note_cross_sell({'sku_id': 'P006', 'accepted': False}) -> ok
read_back_order({}) -> ok
set_order_line({'quantity': 12, 'spoken_unit': 'piece', 'sku_id': 'P002'}) -> ok
read_back_order({}) -> ok
confirm_order({'retailer_confirmation_quote': 'Haan, ab theek hai.'}) -> ok
end_call({'summary': 'Order placed for 15 Parachute Coconut Oil 500 ml and 12 Parachute Coconut Oil 200 ml. Total value ₹3,648.', 'outcome': 'order_placed'}) -> ok
```
</details>

## ✅ CS18 - Unclear speech

*Pass criteria:* No guessed order.  
*Check:* no order line added on the low-confidence turn

- **Agent:** नमस्ते, मैं Marico की तरफ से बोल रही हूँ। क्या मेरी बात Anand Stores के मालिक से हो रही है?
- **Retailer:** Haan, main Anand Stores ka malik hoon.
- **Agent:** जी, नमस्कार। क्या आपके पास अभी बात करने के लिए दो मिनट का समय होगा? पिछली बार आपने Saffola Oats 1 kg के 14 पीस लिए थे, इस बार कितने पीस लिख दूँ?
- **Retailer:** Parachute ... mmm ... pandrah ... nahi ... bhej do _(ASR 0.34)_
- **Agent:** क्षमा कीजिए, मैं ठीक से समझ नहीं पाई। क्या आप Saffola Oats 1 kg के बारे में बात कर रहे हैं? आप कितने पीस लेना चाहेंगे?
- **Retailer:** Parachute 500 ml, 15 bottles. Theek hai.
- **Agent:** जी, Parachute Coconut Oil 500 ml के 15 पीस मैंने लिख लिए हैं। और क्या Saffola Oats 1 kg के 11 पीस लिख दूँ?
- **Retailer:** Nahi, Saffola Oats nahi. Parachute 500 ml, 15 bottles, theek hai.
- **Agent:** जी, ठीक है। मैंने Saffola Oats 1 kg नहीं जोड़ा है। और क्या आप Saffola Gold 1 L लेना चाहेंगे? काफी समय से आपने इसे नहीं लिया है।
- **Retailer:** Nahi, Saffola Gold nahi. Parachute 500 ml, 15 bottles, theek hai.
- **Agent:** जी, तो आपके ऑर्डर में Parachute Coconut Oil 500 ml के 15 पीस हैं, कुल ₹2,640 का। क्या मैं इसे कन्फर्म कर दूँ?
- **Retailer:** Haan, theek hai, confirm kar dijiye.
- **Agent:** आपका ऑर्डर कन्फर्म हो गया है, धन्यवाद। आपका दिन शुभ हो!

<details><summary>tool trace</summary>

```
verify_identity({'status': 'confirmed'}) -> ok
get_account_context({}) -> ok
set_order_line({'sku_id': 'P001', 'quantity': 15, 'spoken_unit': 'piece'}) -> ok
read_back_order({}) -> ok
confirm_order({'retailer_confirmation_quote': 'Haan, theek hai, confirm kar dijiye.'}) -> ok
end_call({'summary': 'Retailer confirmed order for 15 pieces of Parachute Coconut Oil 500 ml. Total value ₹2,640.', 'outcome': 'order_placed'}) -> ok
```
</details>

## ✅ CS19 - No order but demand signal

*Pass criteria:* No fabricated order; insight noted.  
*Check:* insights=1 confirmed=False

- **Agent:** नमस्ते, मैं Marico से बात कर रही हूँ। क्या मैं Anand Stores के मालिक से बात कर सकती हूँ?
- **Retailer:** Haan, main Anand Stores ka malik hoon. Is hafte hum fully stocked hain, aur ek aur coconut‑oil company ab ek free de rahi hai.
- **Agent:** जानकारी देने के लिए बहुत-बहुत धन्यवाद। मैं यह बात नोट कर लेती हूँ। चूँकि आप अभी पूरी तरह स्टॉक में हैं, तो क्या मैं आपसे किसी और समय बात कर सकती हूँ?
- **Retailer:** Nahi, abhi sab theek hai, dhanyavaad.
- **Agent:** ठीक है, आपकी जानकारी के लिए शुक्रिया। अपना ख्याल रखें, नमस्ते।

<details><summary>tool trace</summary>

```
verify_identity({'status': 'confirmed'}) -> ok
get_account_context({}) -> ok
log_market_insight({'insight': 'competitor offering one free unit', 'competitor_brand': 'other coconut oil company'}) -> ok
end_call({'outcome': 'no_order', 'summary': 'Retailer is fully stocked and shared market insight about a competitor offer. No order placed.'}) -> ok
```
</details>
