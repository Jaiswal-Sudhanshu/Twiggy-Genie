# How Twiggy Genie works

```mermaid
flowchart TD
  A[Browser] -->|Chat and SSE| B[FastAPI and Genie]
  C[MCP client] -->|Bearer and Streamable HTTP| D[FastMCP]
  B -->|In-process call_tool| D
  D --> E[Commerce rules]
  E --> F[(Neon PostgreSQL or local SQLite)]
  E --> G[Catalogue index]
  G --> H[TF-IDF ranking]
  H --> B
```

## Data and ownership

Users hold an optional email and salted scrypt hash, profile JSON, cart quantities keyed by dish ID, active preview token, expiry and second-confirmation flag. Sessions store token digests, owners and expiry. Orders store a random identifier, owner, creation time, cancellation flag and immutable receipt. All order reads filter on both owner and id. Catalogue maps use the original IDs. Restaurant descriptions never enter search, ranking or tool responses.

## Catalogue and cart checks

Both read tools use the same account and conversation constraints. A dish must fit the budget and ETA on its own so a user can still compare replacements. The write path recomputes the entire proposed cart, including quantities, before accepting a mutation. The evaluator reads the original JSON separately so a server-side price or diet error cannot also change its reference data.

## Decisions worth demonstrating

1. A request-scoped identity comes from the bearer token. Search and menu calls restrict candidates to the user's city and diet. ETA adds preparation to estimated straight-line travel at 24 km/h. Coordinates override city centres. Address text is a label without geocoding.
2. Genie extracts slots and asks a question if the referent or dish is ambiguous. The ranker scores eligible dishes using TF-IDF cosine similarity, rating, price, ETA and a small meal-time adjustment in India time. It cannot authorize checkout. Search now batches matching dishes and the agent rechecks one menu.
3. Preview issues a random confirmation for five minutes. The database transaction checks owner, expiry, current item eligibility and budget. Edits, replacement previews and profile updates invalidate the old key. Placement consumes the key atomically with order creation. A second approval adds friction above ₹2,000. External clients must collect actual human consent themselves.
4. The simulator derives status from elapsed time in 15-second steps. SSE publishes state changes. SQLite serializes writes, simplifying races at the cost of throughput. One persistent instance is appropriate for this demo.

## Walkthrough exercise

Reproduce case 15, inspect the empty cart, and explain why the alternative never gets added automatically. Then try D0001 with a ₹5,000 budget, preview, change quantity, and replay the first ID. Inspect the rejection before getting a new preview. Show how the same checks apply in both chat and the remote SDK client.

## Cart policy and trust boundaries

The language module extracts quantities, delivery windows and exclusions. The values in policy.Limits merge by taking minimum price and time bounds and the union of exclusions. The server stores these limits with the cart and rechecks them under the same transaction on edits, previews and placement. Emptying or placing a cart clears its spend and time bounds. Diet and allergy exclusions survive both events. Saving the profile resets the cart and conversation restrictions. A failed change does not write a different cart. The search tool optionally returns eligible dishes in a single response. Genie rechecks the selected menu before mutating the cart.

Web requests now use an HttpOnly SameSite Strict cookie, a custom request header and same-origin fetch checks. MCP always needs a bearer token. A bounded in-process sliding window throttles high-volume callers. It is per observed network peer, so shared proxies can share quotas. This is a single-worker demo. Session expiry is checked on access, and later session creation removes expired guest records. Deleting demo data from the UI removes the account, sessions and orders from the application database. Infrastructure logs are separate.

The live service uses Neon PostgreSQL. [storage.py](storage.py) uses a bounded pool of up to five connections. Each authenticated transaction locks the current user row before reading or changing their cart. Competing placements serialize on that row, so the second sees a consumed confirmation. Timestamp columns use double precision for fractional Unix seconds. SQLite remains the default for local development. The production URL is stored only in Render settings.

## Failure to demonstrate

Set a ₹1,000 profile budget and request “spicy veg under ₹300”. Previously “make it two” checked only the profile. The ₹286 example could reach ₹572. Now the cart retains ₹300 and the assistant offers a cheaper pair. The edit never places an order. Try the plus button as a separate test. Tests also cover stale previews, double approval, duplicate placement and profile restrictions.


## Conversation safety

[allergies.py](allergies.py) maps common declarations to catalogue labels. Where explicit ingredient names conflict with incomplete labels, the stricter exclusion wins. An unrecognised medical restriction can pause checkout. These are limited rules for synthetic data and can miss unfamiliar phrases, especially mixed restrictions. They do not establish real food safety.

Before routing an intent, apply_restrictions merges new safety limits, removes conflicting lines and cancels stale approval inside one database transaction. [edits.py](edits.py) checks the source dish before a replacement is ranked. A cheaper pair preserves the requested hot or mild range. [regression.py](regression.py) exercises these paths over HTTP including attempts to reuse a previous preview.

Startup checks the database schema. To allow idle compute to suspend, repeated PostgreSQL liveness probes check only the application. The UI also supports optional browser speech services. Dictation requires explicit activation and leaves text in the composer for review. Audio handling depends on the browser provider.

## Suggestions and optional local AI

The comparison path produces up to three distinct dishes after the same eligibility checks used by ordinary chat. The browser may offer local AI when its LanguageModel API reports an already available model. The user explicitly starts comparison. Only the request and selected dish attributes go into the local prompt. Restaurant descriptions, authentication tokens and checkout IDs are excluded. The output must be a single valid option index. Invalid responses or timeouts leave the list available.

A highlighted item has no authority. A click submits the original request and the chosen ID, then the server recomputes eligibility and checks the selected menu. The same cart transaction checks price and restrictions. The remaining approval steps are unchanged. External MCP clients can use their own language models through the existing eight tools.
