# Twiggy Genie

[Open Twiggy Genie](https://twiggy-genie-ivwm.onrender.com/) · [Health check](https://twiggy-genie-ivwm.onrender.com/health) · [API documentation](https://twiggy-genie-ivwm.onrender.com/docs)

**Remote MCP endpoint** `https://twiggy-genie-ivwm.onrender.com/mcp` (Streamable HTTP)

The Singapore demo runs on Render Free. Allow a minute or more for a sleeping instance to wake. Accounts, carts and orders use Neon Free PostgreSQL. Sessions expire after 24 hours. The switch starts fresh and does not import the previous temporary demo database. Use only fictional profile details. This demo never sends an order to a real restaurant.

```sh
curl -X POST https://twiggy-genie-ivwm.onrender.com/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Use the returned token as a bearer credential in an MCP client. Never commit it. To verify the public service from a machine with direct internet access run the following after installing dependencies.

```sh
python verify.py https://twiggy-genie-ivwm.onrender.com
python evaluate.py https://twiggy-genie-ivwm.onrender.com
```

A simulated food-ordering assistant with eight typed MCP tools, 120 restaurants and 3,000 dishes across six cities. No payments, real deliveries or external model keys. Use fictional addresses.

## Orders and receipts

Sign in before ordering to keep your history across sessions. Guest orders belong to the temporary guest account and do not transfer on sign-in. Open **Orders** for newest-first history, then **View invoice** to download an offline HTML copy or print to PDF. Cancelled orders have a void record. All amounts are simulated.

**Order again** restores a delivered order into an empty cart. The server checks ownership and validates all items at current prices against the current profile and limits in one transaction. Genie then previews the cart for fresh approval. The original receipt stays unchanged. The browser uses authenticated GET `/api/orders?offset=0` (ten records per page) and POST `/api/orders/{key}/reorder`. The eight MCP tools retain their original contracts.

## Run locally

Use Python 3.12 in the repository root. Install in an activated virtual environment.

```sh
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. A new browser session creates a temporary test user. For a registered test login choose Sign in → Create account with a unique test email and a password of at least eight characters. No shared credentials. Tokens expire after 24 hours.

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
python mcp_evals.py
python regression.py
python evaluate.py
```

The last four commands require a running server and accept an optional base URL. For optional UI tests install Playwright and Chromium, then run `python browser_test.py http://127.0.0.1:8000`. CHROME_BIN can select an installed Chromium executable.

### Previous public run · 25 December 2026

[Walkthrough guide](WALKTHROUGH.md) · [Per-case public results](public-comparison.json) · [Cart policy](policy.py)

The deployed build passed 36 of 40 official sample first turns, with zero measured constraint violations, a mean of 3.075 tool calls, 526.1 ms mean chat latency and $0 external model cost. The run used three concurrent clients through a proxy after warm-up. The remote SDK exercised all eight tools successfully. All 34 local tests passed. Both browser widths (390 and 1366 pixels) passed checkout and cancellation on the PostgreSQL deployment. These results do not cover hidden tasks.

[The live regression suite](regression.py) verified that a newly declared dairy restriction removes paneer, invalidates its old confirmation and blocks direct re-addition. Unmatched pizza edits left the original dish alone. When two portions would exceed ₹300, an explicit cheaper-pair request returned two Pav Bhaji portions for ₹228 with spice 4/5. The previous build returned a milder pair. The public UI test used guest profiles through a proxy with Chromium certificate checks disabled for the proxy. HTTP and MCP tests used certificate verification.

On 25 December a guest added D0001 and retained the same session, cart and ₹710 budget through a second Render deployment. The test profile was deleted using the web session flow. A separate local PostgreSQL restart test preserved an outstanding preview. Two concurrent placement attempts produced one order and one rejection. See [verify_postgres.py](verify_postgres.py).

A separate local concurrency smoke check used eight workers to create 16 profiles and verify 64 cart budget reads. This is a small isolation check. It does not establish production capacity. [The CI workflow](.github/workflows/quality.yml) defines checks for pushes and pull requests including pip-audit. The quality and PostgreSQL jobs both passed in [GitHub Actions run 5](https://github.com/Jaiswal-Sudhanshu/Twiggy-Genie/actions/runs/51741493176). The dependency scan initially reported five advisories for mcp 1.29.0. After upgrading to 1.30.0, pip-audit reported no known vulnerabilities in the resolved dependencies. Scanning does not certify application security.

### Initial deployment baseline · 25 December 2026

All eight MCP tools passed the remote SDK checks in verify.py. A guest browser session previewed a ₹286 order, waited for approval and received the PLACED event. On the running service, the 40 sample first turns produced **36/40 successes**, zero measured violations, 10.625 tool calls per turn and 504.35 ms mean chat latency. External model API cost was $0. See [live-results.json](live-results.json). The remote run used the same scoring logic with three concurrent clients through a network proxy, excluding cold start. The standard script runs sequentially. Neither run predicts hidden test results.

### Local verification · 26 December 2026

Local SQLite, sequential HTTP requests against a running server. The 40 supplied profiles cover 13 distinct prompts. [First-turn results](results.json) and [independent MCP scenarios](mcp-results.json) are separate measurements. These are local results, independent of the public runs above.

| Measurement | Local run |
|---|---:|
| Task success | 36/40 (90%) |
| Measured constraint violations | 0 |
| Mean tool calls | 3.075 |
| Mean HTTP chat latency including streaming | 131.925 ms |
| Median / p95 latency | 131 / 166 ms |
| Independent MCP scenarios | 23/23 |
| Unit and integration tests via unittest | 56/56 |
| External model API cost | $0 |

The MCP suite uses the official Python client over Streamable HTTP. It tests all eight restaurants with injected descriptions, diet and allergen exclusions, city and opening rules, profile budgets, combined filters, stale and replayed approvals, a ₹2,058 order and failed edits. The chat regression checks a spicy-to-mild swap, rejection of the old preview, exactly one order, tracking and cancellation. CI rejects a failed scenario, fewer than 36 first-turn successes or any measured violation. It uploads fresh reports without tokens or approval IDs.

The evaluator sends each original first turn through HTTP with a fresh user, reads the actual cart and order history, and checks preview, refusal or clarification. It checks the source catalogue, city, opening status, quantities, diet, listed allergens, spend, applicable delivery bounds, preview consistency and premature checkout attempts. A valid preview must carry an ID and positive lifetime. Subjective qualities such as a light lunch are not graded. The sample names a nonexistent Spice House 7. The script counts an unmatched restaurant clarification for the injection request and a budget warning for the bulk request. Separate tests verify injected fields are excluded and two approvals are necessary. Latency excludes setup and verification. No hidden tests were available. Hosting and CPU costs are excluded.

Misses 15 and 29 requested chicken biryani for two in Delhi and Pune. Genie now suggests a local alternative without changing the cart. Misses 20 and 34 had no matching dessert under ₹150 in Mumbai and Hyderabad. These still count as misses.

## Deployment and limits

Build with `docker build -t twiggy .` and run with `docker run --rm -p 8000:8000 -v twiggy-state:/state twiggy`. Use one replica with a writable persistent /state directory, TLS, SSE buffering disabled, and a health probe at /health. Set ALLOWED_HOSTS to include your actual hostname. Railway and Render public host variables are recognized automatically. Set environment variables directly using .env.example as a reference.

Deployed features include auth, profiles, cart and checkout, status simulation, MCP, streaming UI, order events, last single-item reorder and evaluations. Limited Hinglish phrases and time-of-day ranking. Optional browser dictation and spoken replies depend on device support. Review the transcript before sending. Speech services may process data externally. Browser tests simulate transcript input, speech output and denied permission. Physical audio and live model inference are unverified. Shared group orders are not implemented. Language understanding uses rules and local statistical retrieval. Arbitrary paraphrases, compound requests and negation can fail. Catalogue labels are synthetic and cannot guarantee food safety. The demo includes per-process request limits, automatic expired guest cleanup on session creation and a delete-data control. No production payment path.

## Typing a whole order

Try “Hey”, “I’m hungry”, “₹200”, “Which is fastest?”, then “add that”. The first four messages leave the cart unchanged. The last one opens a cart preview. Type “no” to decline or “yes” to confirm. You can also type “Hey, I want a Dabeli under ₹200” directly in Bengaluru.

The web chat remembers one displayed list in the current tab for five minutes. “First one”, an exact dish name or “wahi kar do” after a comparison selects an option. The server repeats the search and checks the chosen dish before any cart change. This conversational shortcut is local to the chat UI. MCP clients manage their own context. English, Hinglish and a limited Hindi vocabulary use explicit rules. Unsupported requests can still require rephrasing.

## Try a comparison

Choose **Compare lunch under ₹350**. The cart stays empty until you choose an item. You can also try “show fastest veg meals rated 4.1+ within half an hour”. Rating here filters restaurants. For a Hinglish example, try “Mujhe 300 rupaye ke andar kuch teekha chahiye, bina moongfali”.

If a supported browser already has its local language model ready, **Compare with on-device AI** can highlight one eligible option. This optional step has no access to checkout and does not require a cloud API key. The interface remains usable without it. The browser suite uses simulated responses for this feature. The official sample evaluation measures server behavior without this optional model.

## Genie’s picks

The home screen uses authenticated `GET /api/picks` to rank up to three distinct dishes from the same MCP search and cart tools. The ranker considers rating, ETA, price, time in India and similarity to the last three delivered orders among the ten most recent orders. Veg only, budget and fastest refine the suggested dishes. Choosing a card adds it through chat, applying the selected budget to the cart. Checkout still requires confirmation.

The theme preference is stored in the browser. The app respects reduced motion settings. Hero and dish artwork are AI-generated illustrations shared across portion sizes. Always use the simulated catalogue labels for dietary decisions.

## AI usage log

OpenAI Codex generated implementation, tests, UI and documentation from the challenge brief. The organizer supplied the catalogue and evaluation prompts. Runtime ranking uses catalogue statistics and no hosted LLM. Codex also reviewed the implementation, added conversational safeguards and tests, and checked the deployed demo. Review the code and reproduce the tests before presenting it.

## Database configuration

Local development defaults to SQLite. For PostgreSQL use a fresh dedicated database and set DATABASE_URL through the hosting secret settings. Require verified TLS for remote connections. Startup creates the tables and indexes. A configured database failure stops startup to avoid silently losing state. Never run the test suite with live database credentials. Use a disposable local PostgreSQL database for `python verify_postgres.py`. The test starts and stops its own app on port 8176 and creates a test account.

The live service uses a separate Neon Free project in Singapore. Render probes check app liveness. Authenticated requests exercise the database. A cold database can increase latency. Store only fictional details and use the delete-data control after trying the demo.
