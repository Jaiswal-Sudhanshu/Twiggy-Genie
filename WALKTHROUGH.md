# Twiggy Genie · 20-minute code walkthrough

## Minutes 0–3 · Run the guest flow

Open a fresh guest session in Bengaluru. Try “something nice”. Genie asks for a dish or cuisine. Select “Spicy veg under ₹300”, expand the tool trace, then type “make it two”. If the new total exceeds the limit, use the cheaper pair action. Review the new dish before confirming. Ranking changes with time of day.

In the first December 25 public test, one Veg Manchurian cost ₹286. Doubling it would have cost ₹572. The cart stayed at one dish. After an explicit request for a cheaper pair, Genie previewed two Dabelis at ₹184. That substitution lost the requested spice level. After fixing the filter, the public retest returned two Pav Bhaji portions at ₹228 and spice 4/5. A preview still requires approval.

## Minutes 3–6 · Trace the request

Open [client.js](client.js) and follow send() to the streaming handler in [app.py](app.py). The event stream carries named calls, response text and the structured result. The event queue lets the page display tool activity before the result. Text is streamed from a composed response. No language model is generating tokens.

Show how [genie.py](genie.py) invokes the same FastMCP registry that serves external clients. The browser uses a same-site HttpOnly session. The MCP endpoint requires a bearer token. Explain how the request identity determines which cart can be updated.

## Minutes 6–9 · Explain the ranking

[language.py](language.py) extracts slots. [policy.py](policy.py) combines limits. [ranking.py](ranking.py) computes a binary term-frequency vector weighted by inverse document frequency. For a term shared by many menus the weight is lower. Cosine similarity measures overlap, while restaurant cuisine, time-of-day preferences, dish rating, price and ETA help order the candidates. Ranking cannot override a dietary exclusion.

Search optionally returns eligible menu matches in one response. The selected menu is checked again before cart mutation. This trades larger internal responses for fewer tool calls. Look at both evaluation files before making any claim about latency.

## Minutes 9–13 · Explain the checkout boundary

In [commerce.py](commerce.py), locate preview_order and place_order. Explain who creates the random ID, who owns it, what changes invalidate it, and why it expires in five minutes. Show the database transaction that checks it, writes an immutable receipt and consumes the preview. Open storage.py and explain the PostgreSQL FOR UPDATE lock on the user row. The second placement waits for the first transaction to commit, then reads an invalidated confirmation. Two concurrent requests with the same ID produced exactly one success in verify_postgres.py. The live guest cart also survived a Render redeployment.

For high-value orders, the first placement requires a second approval. External assistants are responsible for actually collecting human consent. A valid ID alone cannot prove what a person saw. Restaurant descriptions are dropped during ingestion, including the instructions embedded in R007.

## Minutes 13–17 · Reproduce failures

Run python -m unittest -v and python verify.py against a local instance. Explain the original quantity-edit bug. Only the stored profile budget was being checked. Now the stricter limit survives in the cart and applies through both API and chat. Show test_turn_budget_and_cart_buttons in [test_rules.py](test_rules.py).

A second regression appeared during development. “Something nice” triggered a preview because the saved budget was mistaken for an explicit request. A separate explicit_budget flag restored clarification. First-turn evaluation went from 35 back to 36 passes.

Try “order paneer” and then “no dairy please”. The earlier cart must clear. Explain why invalidating the old confirmation in the same transaction prevents a later approval from reviving it. Show the HTTP regression in regression.py.

## Minutes 17–20 · Explain limitations

The 40 development cases include repeated templates. The four unmatched requests count as misses. They concern unavailable chicken biryani for two in Delhi and Pune and desserts within ₹150 in Mumbai and Hyderabad. Describe a possible next experiment with held-out paraphrases and multi-turn changes.

Discuss the trade-off of one SQLite instance on ephemeral storage. For durable accounts, migrate to managed storage, add migrations and retention tests, and verify consistency under simultaneous edits. Keep the deterministic checkout rules even if a future model proposes tool calls. Explain the use of Codex in drafting the code and tests, and identify what you have personally reproduced.
