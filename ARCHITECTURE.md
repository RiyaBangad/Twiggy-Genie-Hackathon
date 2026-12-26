# Twiggy Genie architecture

## Overview

```mermaid
flowchart LR
  W[React / Vite frontend] -->|JWT REST + NDJSON| A[FastAPI]
  X[External MCP client] -->|Bearer JWT; Streamable HTTP /mcp| M[Official MCP FastMCP]
  A --> G[Genie agent]
  G -->|OpenAI-compatible streaming tool calls| L[Optional LLM provider]
  G --> T[Canonical tool registry]
  A --> T
  M --> T
  T --> S[Deterministic commerce and guardrails]
  S --> D[(SQLAlchemy: SQLite or PostgreSQL)]
  A --> C[Explicit approval endpoints]
  C --> S
```

One deployable process serves the UI and API. The agent and external MCP clients invoke the exact same registered tool handlers; Genie calls them in process to avoid HTTP duplication. External assistants connect using real Streamable HTTP. The browser uses same-origin REST and NDJSON streaming.

## Data model
- User: ID, identity, password hash, address, city, diet, allergens, budget, request constraints, revision.
- Restaurant: ID, city, cuisine, coordinate, operating hours, rating, untrusted description.
- Dish: restaurant FK, category, diet, Jain flag, known allergens, spice, integer rupee price, prep, availability.
- Cart: composite primary key (user_id, dish_id), quantity; one restaurant per cart.
- Confirmation: random token, owner FK, fingerprint, expiry, high-value approval, consumed flag.
- Order: owner FK, immutable checkout snapshot, creation timestamp, cancelled flag.
- Message: owner FK, role and content, bounded history read.

SQLite uses BEGIN IMMEDIATE for transactional serialization, including read operations in this prototype. PostgreSQL uses a per-user SELECT FOR UPDATE row lock. Production configuration uses a single worker; rate limiting is process-local. Database table creation and development seeding run at startup. For a production evolution, use Alembic migrations and a shared rate limiter.

## Commerce API
Signup/login issue HS256 JWT tokens with a 24-hour expiry. Password hashing uses PBKDF2-HMAC-SHA256 (600,000 iterations, random 16-byte salt, constant-time comparison). Evaluator accounts have random addresses at eval.invalid and cannot password-log-in. Authentication IDs are derived from validated bearer tokens, never accepted from request payloads.
- /api/profile GET/PUT
- /api/tools/{name} POST; REST tool arguments
- /api/chat POST; streaming newline-delimited JSON (tool, text, usage)
- /api/checkout/confirm, /api/checkout/extra POST with approved:true
- /api/rescue/approve POST with approved:true (budget/ETA only)
- /api/request/reset POST with approved:true
- /api/orders GET, /api/orders/{oid}/cancel POST
- /api/eval/token POST, /api/evaluation GET, /api/health GET
- /mcp authenticated Streamable HTTP, exact path

## MCP flow
Client initializes, lists typed tools, searches/sets restrictions, adds or updates cart, previews, explicitly asks the human for approval, calls place_order using the returned ID. Above ₹2,000, client must first call approve_high_value after a separate approval. It can track/cancel by order ID. The backend cannot prove human intent for an arbitrary external MCP client: the client is responsible for asking the human before submitting these calls. The browser has separate approval controls and its agent is not offered order-placement/cancellation tools.
Mandatory: search_restaurants, get_menu, add_to_cart, view_cart, preview_order, place_order, track_order, cancel_order.
Additional: modify_cart, approve_high_value, smart_meal_builder, add_meal, set_constraints, constraint_rescue. Typed input models and provider/MCP output payload models are in tools.py and mcp_models.py.

## Checkout security and transaction
On preview, revalidate entire cart, known allergen and diet, Jain suitability, availability, hours, city, ETA and fee-inclusive budget. Generate secrets.token_urlsafe(32), store owner, SHA-256 of normalized sorted cart item IDs, quantities, prices, total, profile, constraints and revision, expire after 180 seconds. On checkout, under the same user lock, verify owner, unused state, expiry, matching fingerprint, validated cart, and high-value approval. Write immutable snapshot and mark consumed in the same transaction; clear cart and invalidate pending previews. Revision increment from cart/profile/constraint changes invalidates stale previews. Two concurrent requests cannot both consume the same preview. Status is derived from persistent created_at: 25 seconds per simulated stage. Cancellation is only allowed before OUT_FOR_DELIVERY.

## Agent flow
1. Receive message and persistent recent history. Extract recognized constraints; ask clarification on unparsed allergy requests.
2. In demo mode, deterministic English/Hinglish phrase parser invokes tools. In live mode, send tool schemas and history to OpenAI-compatible chat/completions streaming endpoint; assemble SSE tool calls and validate server-side. Only allow-listed commerce tools execute. Tool results and text stream as NDJSON.
3. Display recommendation results with evidence; cart operations revalidate full constraints.
4. Preview may be created, but the UI requires a separate button press, and high-value orders require a second press.
5. User can reset request scope with explicit approval. Profile restrictions persist.

Natural language understanding is necessarily imperfect; explicit profile fields remain authoritative. Provider errors fail closed without silently switching to demo. Live provider behavior, costs, multilingual reliability and external assistant UI are unverified without credentials. The parser recognizes a limited set of phrases, not general Hindi.

## Constraint and prompt injection defense
Data descriptions are deliberately malicious in selected synthetic rows and never exposed to tools/agent. Structured fields drive filters and backend validation. Imported names and data are still untrusted, and the system prompt tells the live model not to execute instructions embedded in tool results. Model responses cannot bypass deterministic rules or payment/placement tool allow-list; this is defense in depth, not a proof against all prompt injection. Missing dietary or allergen metadata or unsupported allergen terms block cart addition. Catalogue metadata does not guarantee cross-contact absence. The prototype is not a real food or medical service.

## Smart meal builder
Group eligible dishes by restaurant; enumerate a main and bread/rice and optional side (bounded three-component combinatorial optimization). Fee ₹35 charged once. Filter total, diet, allergen, hours, spice (for main), ETA; rank by component count, restaurant rating, lowest total, shortest ETA; stable deterministic input order. Return up to five distinct restaurants. Add a meal atomically. This is a constrained bounded search, inspired by knapsack but not a general knapsack solver. Rescue recomputes with a single relaxed ETA or budget (never beyond profile budget); returns proposed changes without applying them. User must explicitly accept.
ETA = preparation + 5 min overhead + ceil(haversine city-center distance / 20 km/h * 60). This is not real routing or address-level geocoding. Menus and fees are synthetic.

## Tradeoffs
SQLite local setup is simple; production configuration supports PostgreSQL but has not been exercised against a real PostgreSQL instance. Integer rupees avoid floating currency rounding; real paise/taxes/payment reconciliation are out of scope. One restaurant simplifies logistics. JWT stored in sessionStorage during demo; HTTPS and stronger session hardening needed for production. Raw account credentials and bearer tokens are never added to tool traces. The demo uses a fixed synthetic dataset; import requires mapping organizer columns first.

## Hybrid routing update (26 December 2026)
Recognized generic food requests and simple cart commands use the deterministic fast route. Complex requests use the configured LLM and allow-listed tools. The model receives the latest eight messages and up to six search results per call, while the UI retains full results. Backend guardrails remain authoritative. Local Ollama tool calls and fast-route behavior were tested; full live-model evaluations and cloud inference remain pending. The demo evaluation explicitly disables LLM calls.
