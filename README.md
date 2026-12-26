# Twiggy Genie

**Safe, Transparent and Conversational AI Food Ordering**

A hackathon prototype for constraint-aware food ordering through a React Genie chat UI and an authenticated MCP endpoint. It uses **simulated delivery only** and a clearly labeled synthetic development catalogue. No real payments or restaurant orders.

## Completion and evidence

| Capability | Status |
|---|---|
| Signup, login, JWT, profile, isolated carts/orders | Implemented; local tests pass |
| Restaurant search, menu, availability, fees, ETA, cart, order tracking/cancellation | Implemented; local tests pass |
| Official MCP SDK Streamable HTTP /mcp, required 8 tools + 6 optional tools | Implemented; SDK client initialized, listed and called tools locally |
| Preview confirmation bound to cart, user, expiry/revision, single-use, high-value extra approval | Implemented; local security tests pass including concurrent requests |
| Genie demo agent, history, streaming events, traces | Implemented; browser checkout and local evaluation passed |
| OpenAI-compatible LLM streaming tool calling | Hybrid routing implemented; local Ollama tool calls observed; full live-model evaluation pending |
| English, Hinglish, Hindi | Demo handles a limited English/Hinglish and selected Hindi phrases; broader live multilingual support requires provider verification |
| Meal Builder, explainable dishes, constraint rescue | Implemented, tested locally |
| Evaluation dashboard | Actual 30-case deterministic benchmark; NOT official test set or live LLM metrics |
| PostgreSQL configuration, Dockerfile, Render blueprint | Prepared; not tested against hosted PostgreSQL or publicly deployed |
| Official dataset/import | Synthetic data generated; normalized CSV/JSON importer included; official format unknown |
| Browser UI | React build and desktop checkout smoke passed; full cross-device/accessibility audit not performed |

## Quickstart (Windows / VS Code)

Install Python 3.12 (with pip), Node.js 22 or newer, and VS Code. Clone the GitHub repository and open its root directory in VS Code. In a PowerShell terminal:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -c "import pathlib,secrets; p=pathlib.Path('.env'); p.write_text(p.read_text().replace('replace-with-a-long-random-secret',secrets.token_urlsafe(48)))"
```

If PowerShell blocks activation, run `.\.venv\Scripts\python.exe` instead of `python` in the following commands; no execution-policy change is required.

Build the frontend and start the backend:

```powershell
cd frontend
npm ci
npm run build
cd ..
python -m backend.seed
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 in your browser. The health endpoint is http://127.0.0.1:8000/api/health.

Click **Try a fresh demo account** to create a fresh evaluation user (Pune, veg, peanut exclusion, ₹500 default budget), or create your own signup/login. No shared hardcoded password.

Try:
- Order something spicy under ₹300 in 30 minutes, no peanuts, vegetarian.
- Build a Jain meal under ₹250.
- Make it two.
- Swap the paneer for something less spicy.
- Checkout. Review the actual preview, then confirm with the button.

Orders are simulated and advance every 25 seconds. There is no charge. Use **New request** explicitly to clear request constraints, cart and chat without changing profile or orders.

### Developer mode

Run backend and frontend in two terminals:
```powershell
# Terminal 1 (root)
python -m uvicorn backend.main:app --reload --port 8000
# Terminal 2 (frontend directory)
npm run dev
```
Open the localhost URL printed by Vite (normally port 5173). Vite proxies /api and /mcp.

## Environment variables

Copy .env.example, set a long unpredictable JWT_SECRET before using real accounts. Do not commit .env.

| Variable | Purpose |
|---|---|
| DATABASE_URL | SQLite default; set PostgreSQL URL for persistent deployed data |
| JWT_SECRET | Long stable signing secret (without it, local process uses ephemeral key) |
| SEED_DATA | true seeds synthetic data on empty DB |
| LLM_API_KEY | Optional provider key; empty uses deterministic **demo** mode |
| LLM_BASE_URL | OpenAI-compatible endpoint root, including /v1 if required |
| LLM_MODEL | Tool-capable chat model identifier |
| EVAL_RATE_LIMIT | Evaluation tokens per minute per client IP; default 120 |
| MCP_ALLOWED_HOSTS | Comma-separated trusted deploy hostnames (without scheme) |
| MCP_ALLOWED_ORIGINS | Comma-separated trusted browser origins (with scheme) |

For real LLM mode, set the provider URL, model and key for a model that supports streaming tools. Restart backend. The UI labels configured live mode and the app does not silently switch to demo on errors. No key is sent to frontend. Cost depends on provider; model calls may incur charges. Local Ollama connectivity was tested; cloud inference is not yet verified.

## MCP connection and evaluator token

Use the official SDK's Streamable HTTP transport at **http://127.0.0.1:8000/mcp**. Authentication is bearer JWT. Obtain a fresh token with the exact evaluator route:

```powershell
$body = @{diet="veg"; allergens=@("peanuts"); city="Pune"; budget=500} | ConvertTo-Json
$token = (Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/eval/token" -ContentType "application/json" -Body $body).token
```

The response contains exactly the token field. Valid diets: veg, jain, eggetarian, nonveg. Every successful request creates a separate user. Keep the token private. Use it in any MCP client as `Authorization: Bearer <token>`.

### MCP Inspector
Run `npx @modelcontextprotocol/inspector` in a terminal and open the Inspector URL printed by the process. Select Streamable HTTP; enter the /mcp URL above and add the Authorization header with Bearer and your token (Inspector version may label it Authentication or Custom Headers). Connect and list tools. The official Python SDK transport was smoke-tested; Inspector GUI itself was not tested.

Mandatory tools and core arguments:
| Tool | Input |
|---|---|
| search_restaurants | optional query, cuisine, spice, max_price (full order with fee), max_eta, min_rating, diet, allergens |
| get_menu | restaurant_id |
| add_to_cart | dish_id, quantity (increment) |
| view_cart | none |
| preview_order | none |
| place_order | confirmation_id |
| track_order | order_id |
| cancel_order | order_id |

Additional tools: modify_cart (dish_id, exact quantity; optional replace_id), set_constraints, smart_meal_builder, add_meal, constraint_rescue, approve_high_value. Search uses authenticated profile city. Response envelope contains ok, typed data, error. User-visible order confirmation is required before place_order; above ₹2,000 approve_high_value is a separate action. External MCP clients must collect human approval before invoking these tools. The web agent cannot execute them. Never share real tokens in screenshots.

## Synthetic dataset and official data import

Seed (random seed 42) creates exactly 120 restaurants, 3,000 dishes and six cities. Menu variants and restaurant fields are synthetic, including deliberately hostile restaurant descriptions. They are not genuine reviews, menus, travel times or the organizer dataset.

40 synthetic intents are in data/synthetic_intents.json (30 executed, 10 not executed). For official data, first map to the normalized fields in backend/db.py and inspect ingredient completeness. JSON input is an array of objects in each of restaurants.json and dishes.json; CSV input uses column names matching model fields and JSON-encoded allergen arrays. Allergen unknown should remain null, never fabricated as an empty list. On an isolated empty DB with SEED_DATA=false:
```powershell
python -m backend.seed import ./official-normalized json
# or
python -m backend.seed import ./official-normalized csv
```
Import merges by supplied IDs. Take a backup and validate official data; it does not auto-detect the unknown organizer schema. Use normalized integer INR prices, boolean availability/Jain flags, 24-hour local operating-hour integers.

## Engineering checks and actual results

```powershell
python -m pytest -q
python scripts/evaluate.py
python scripts/smoke.py
# Optional browser smoke:
python -m pip install playwright
python -m playwright install chromium
python scripts/smoke.py --browser
```

Tests use isolated temporary SQLite DBs. The evaluation script writes real metrics to data/evaluation_results.json, visible in the dashboard. It checks actual cart contents, profile/request constraints and blocked cases, then explicitly approves a valid cart via the API. Results from the local build:
- 20 automated tests passed; 1 dependency warning.
- 30/30 synthetic intent outcomes passed (including expected blocked cases).
- 0/30 observed constraint violations.
- Average 7.1 measured tool/checkout calls; average 156.1 ms per local case.
- ₹0 model API cost because the demo evaluator makes no provider calls.
- Official MCP SDK client round trip passed (14 tools).
- React Vite production build passed; browser smoke signup via demo account → natural language order → preview → confirm → order view passed with no page errors.

These metrics are synthetic local results, not predictive of live performance. The mocked streaming provider test validates protocol assembly and denial of attempted placement; it does NOT validate an actual model. Browser and PostgreSQL deployment should be tested again on the target host. Benchmark latency varies by machine.

## Deploy a public application

Deployment configuration is provided, **not a deployed URL**. One service serves both React and MCP so there is no need to keep your laptop on after successful deployment.

1. Review files locally, then copy into your existing competition repository. Do not overwrite unrelated files or push .env, SQLite data or node_modules. Use genuine commits.
2. Create a persistent PostgreSQL database at a provider with a suitable current plan. Copy its connection URL into DATABASE_URL (the app converts postgres:// or postgresql:// to psycopg SQLAlchemy driver).
3. Configure a Docker-based host (render.yaml is a starter blueprint for Render). Connect the GitHub repository, choose the Dockerfile in root, set the database URL and generated long JWT secret. If the repository already has a backend structure, merge carefully.
4. Set MCP_ALLOWED_HOSTS to the eventual public hostname, e.g. your-service.example.com. Set MCP_ALLOWED_ORIGINS only for trusted Inspector/browser origins; include HTTPS scheme. Confirm your host supports Streamable HTTP and proxying. Set optional LLM credentials only if you want live mode.
5. Deploy; database tables are created and synthetic catalogue seeded on startup if empty. The Docker image builds Vite and starts uvicorn on the platform PORT. Verify /api/health, the homepage, evaluator token, and /mcp using the public HTTPS URL.
6. Verify signup, preview, duplicate order rejection, tracking, dashboard, and live LLM if configured. Restart the service to verify persistence. Confirm the public link remains available until 31 January and keep credentials private.

Free hosting plans may sleep, have cold starts, quotas, database expiry, changed eligibility or no suitable continuous availability. Check the provider's current terms and arrange a durable host/database for the competition deadline. No free-tier uptime or cost guarantee. Do not claim public deployment until verified. The included blueprint uses a single worker; a scaled deployment needs DB migrations, distributed rate limiting, and production security review.

## Known limitations
- No real restaurants/delivery/payment integration. Displayed prices, ratings, ingredients and locations are synthetic.
- Allergen exclusions are based on listed structured metadata; cross-contact cannot be guaranteed. Unsupported allergen terms block ordering rather than assuming safety.
- City-center distance estimates, not door-to-door live routing; single restaurant per cart; flat ₹35 delivery fee.
- Defaults act as upper budget cap. Rescue may relax request budget only up to profile budget, or ETA up to 120 min; user can explicitly update profile if desired.
- Demo language parser handles recognized phrases and may ask users for clarification; not a general-purpose LLM. Live provider results are not verified.
- External MCP clients must implement the human confirmation UI; server enforces preview ID and additional high-value approval but cannot verify human intent independently.
- Rate limiter is per IP, single process, and in memory. Production needs distributed storage and abuse monitoring; SQLite serialized transactions prioritize simplicity over throughput.
- No formal security audit, official-data validation or real cloud/PostgreSQL deployment yet.
- UI styling is an original text-forward layout, not a clone of an existing food delivery site. Optional voice, security playground and cart rescue were deferred.

See ARCHITECTURE.md for data model, decisions, transaction and MCP flow; AI_USAGE_LOG.md for transparent assistance.
