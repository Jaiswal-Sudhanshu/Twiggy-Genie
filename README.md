# Twiggy Genie

A simulated food-ordering assistant with eight typed MCP tools, 120 restaurants and 3,000 dishes across six cities. No payments, real deliveries or external model keys. Use fictional addresses.

## Run locally

Use Python 3.12 in the repository root. Install in an activated virtual environment.

```sh
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. A new browser session creates a temporary test user. For a persistent test login choose Sign in → Create account with a unique test email and a password of at least eight characters. No shared credentials. Tokens expire after 24 hours.

Try “spicy veg under ₹300”, edit the quantity, then review and say “yes”. Only confirmed orders enter the simulator. Say “cancel order” in the first 30 seconds or wait a minute to see delivery. Try “₹250 ke andar kuch teekha” or “order my usual”. Edit preferences before shopping. Saving resets the cart.

## Connect an MCP client

Create a new test user for each independent scenario.

```sh
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Use the returned token in the Authorization header as `Bearer <token>`. Select Streamable HTTP and connect to `http://127.0.0.1:8000/mcp`. For remote use substitute the HTTPS host. See verify.py for the official Python SDK example.

| Tool | Example arguments |
|---|---|
| search_restaurants | {"veg":true,"max_price":400,"min_rating":4,"max_eta":60} |
| get_menu | {"restaurant_id":"R001"} |
| add_to_cart | {"dish_id":"D0001","quantity":1} |
| view_cart | {} |
| preview_order | {} |
| place_order | {"confirmation_id":"copy from preview only after user approval"} |
| track_order | {"order_id":"copy from placed order"} |
| cancel_order | {"order_id":"copy from placed order"} |

Use mode set and quantity zero to remove. For orders above ₹2,000 the first placement is rejected and arms a second approval. Ask again before repeating with confirm_high_value true. Any cart change invalidates the preview. Use POST /api/tools/{name} for the same commerce operations over JSON. See /docs for accounts, profile, chat and orders.

## Verification

```sh
python -m unittest -v
python verify.py
python evaluate.py
```

The last two commands require a running server and accept an optional base URL. For optional UI tests install Playwright and Chromium, then run `python browser_test.py http://127.0.0.1:8000`. CHROME_BIN can select an installed Chromium executable.

Local development evaluation on the official 40 intents, including repeated templates. See results.json for individual outcomes.

| Measurement | Local run |
|---|---:|
| Task success | 36/40 (90%) |
| Measured constraint violations | 0 |
| Mean tool calls | 10.625 |
| Mean HTTP chat latency including streaming | 99.525 ms |
| External model API cost | $0 |

The evaluator sends each original first turn through HTTP with a fresh user, reads the actual cart and order history, and checks preview, refusal or clarification. It checks diet, listed allergens, spend and premature placement. It counts an unmatched restaurant clarification for the injection request and a budget warning for the bulk request. Separate tests verify injected fields are excluded and two approvals are necessary. Latency excludes setup and verification. No hidden tests were available. Hosting and CPU costs are excluded.

Misses 15 and 29 requested chicken biryani for two in Delhi and Pune. Genie now suggests a local alternative without changing the cart. Misses 20 and 34 had no matching dessert under ₹150 in Mumbai and Hyderabad. These still count as misses.

## Deployment and limits

Build with `docker build -t twiggy .` and run with `docker run --rm -p 8000:8000 -v twiggy-state:/state twiggy`. Use one replica with a writable persistent /state directory, TLS, SSE buffering disabled, and a health probe at /health. Set ALLOWED_HOSTS to include your actual hostname. Railway and Render public host variables are recognized automatically. Set environment variables directly using .env.example as a reference.

Implemented locally: auth, profiles, cart and checkout, status simulation, MCP, streaming UI, order events, last single-item reorder and evaluations. Limited Hinglish phrases and time-of-day ranking. No voice or shared group orders. Language understanding uses rules and local statistical retrieval. Arbitrary paraphrases, compound requests and negation can fail. Catalogue labels are synthetic and cannot guarantee food safety. A public demo should have rate limits and test-user cleanup. No production payment path.

## AI usage log

OpenAI Codex generated implementation, tests, UI and documentation from the challenge brief. The organizer supplied the catalogue and evaluation prompts. Runtime ranking uses catalogue statistics and no hosted LLM. Review the code and reproduce the tests before presenting it.
