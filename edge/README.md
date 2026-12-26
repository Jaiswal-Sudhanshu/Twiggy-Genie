# Cloudflare preview

This branch serves the public interface from Workers Static Assets. Dynamic requests go to the existing Render service and use the same Neon database. Each hostname has its own browser session. Use fictional data. Render can still sleep, so benchmark the first API request separately from the HTML. The preview is temporary until claimed. Never put a claim URL or credentials in source control.

From the repository root with Node 24 and Wrangler 4.177.0, run the following to validate the bundle.

```sh
node edge/build.mjs
npx wrangler@4.177.0 deploy --dry-run
```

To test locally start the Python server with `python -m uvicorn app:app --port 8199` using a fresh SQLite database, then run `npx wrangler@4.177.0 dev --port 8787 --var LOCAL_TEST:yes`. Use http://127.0.0.1:8787 as the argument to verify.py, mcp_evals.py, regression.py, browser_test.py and evaluate.py. Without the local flag the proxy targets Render.

For a permanent deployment use the Workers Free account and verify the worker name before deploying. Recheck /health, /api/eval/token and /mcp on the final hostname. API requests use no-store. The proxy forwards streaming bodies once with no automatic retries for order placement.
