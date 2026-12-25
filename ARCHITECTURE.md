# How Twiggy Genie works

```mermaid
flowchart TD
  A[Browser] -->|Chat and SSE| B[FastAPI and Genie]
  C[MCP client] -->|Bearer and Streamable HTTP| D[FastMCP]
  B -->|In-process call_tool| D
  D --> E[Commerce rules]
  E --> F[(SQLite)]
  E --> G[Catalogue index]
  G --> H[TF-IDF ranking]
  H --> B
```

## Data and ownership

Users hold an optional email and salted scrypt hash, profile JSON, cart quantities keyed by dish ID, active preview token, expiry and second-confirmation flag. Sessions store token digests, owners and expiry. Orders store a random identifier, owner, creation time, cancellation flag and immutable receipt. All order reads filter on both owner and id. Catalogue maps use the original IDs. Restaurant descriptions never enter search, ranking or tool responses.

## Decisions worth demonstrating

1. A request-scoped identity comes from the bearer token. Search and menu calls restrict candidates to the user's city and diet. ETA adds preparation to estimated straight-line travel at 24 km/h. Coordinates override city centres. Address text is a label without geocoding.
2. Genie extracts slots and asks a question if the referent or dish is ambiguous. The ranker scores eligible dishes using TF-IDF cosine similarity, rating, price, ETA and a small meal-time adjustment in India time. It cannot authorize checkout. Search may inspect many menus. Batching is a future optimization.
3. Preview issues a random confirmation for five minutes. The database transaction checks owner, expiry, current item eligibility and budget. Edits, replacement previews and profile updates invalidate the old key. Placement consumes the key atomically with order creation. A second approval adds friction above ₹2,000. External clients must collect actual human consent themselves.
4. The simulator derives status from elapsed time in 15-second steps. SSE publishes state changes. SQLite serializes writes, simplifying races at the cost of throughput. One persistent instance is appropriate for this demo.

## Walkthrough exercise

Reproduce case 15, inspect the empty cart, and explain why the alternative never gets added automatically. Then try D0001 with a ₹5,000 budget, preview, change quantity, and replay the first ID. Inspect the rejection before getting a new preview. Show how the same checks apply in both chat and the remote SDK client.
