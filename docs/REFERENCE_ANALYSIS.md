# PriceWise source analysis and conversion map

## Sources inspected

The conversion request is the user's pasted text. The reference repositories and
the PDF are application evidence, not instructions to change the task or Git
policy. No project was initialized and no Git staging, commits or pushes were
performed.

- Existing `pricewise.pdf`: **PriceWise AI Requirements Document**, Software
  Construction and Development, Assignment 1. It names Hamad Tahir, Abdussalam
  and Muhammad Awais and specifies multi-retailer search, cheaper alternatives,
  price history, wishlist, target-price email alerts, Google/email login and an
  owner-restricted dashboard. It also calls for responsive pages, password
  hashing and graceful handling of slow or failed external requests.
- Original workspace README, originally named `README.md ` with a trailing
  space; preserved as `docs/ORIGINAL_README.md`. It describes the same three
  members, Next.js/Express/PostgreSQL/Prisma, SerpAPI, JWT and Google OAuth.
- `pricewise_conversion_input.zip`, extracted into ignored `.reference/`:
  `reference/frontend` and `reference/backend`.
- Both separately supplied archives were compared against the combined archive
  using SHA-256 of each common file. All **37 frontend files** and all **27
  backend files** match byte for byte. The separate backend archive additionally
  contains nine `.windsurf/skills` reference stubs, unrelated to the application.

The source review covered every route/page, controller, service, configuration
file, Prisma schema and migration, frontend API client, styles and assets.
Reference JavaScript was read as source and is excluded from the Python runtime.

## Original architecture and behavior

The frontend is a Next.js App Router application with React, TypeScript and
Tailwind. `app/layout.tsx` inserts a shared navbar. `app/globals.css` supplies
Tailwind/shadcn tokens; most visible styling is expressed by utility classes in
the page components. There is no configured downloadable custom typeface; the
application inherits the Tailwind system sans-serif stack. The design uses
white cards, indigo headings/buttons, emerald prices, rounded borders and pale
indigo backgrounds. Original local `logo.png`, `google.png` and `favicon.ico`
assets are retained.

The Express backend creates four route groups: auth, search, products and
dashboard. It uses Prisma over PostgreSQL, bcrypt password hashes, seven-day
JWTs, Passport Google OAuth, Axios for SerpAPI, Resend for email and node-cron
for a daily 06:00 tracker. The frontend stores JWTs in localStorage and attaches
them through its Axios interceptor. The Python version has one Flask server,
server-rendered Jinja pages, vanilla JavaScript and persistent SQLite. Signed
HTTP-only cookies and CSRF tokens replace browser localStorage credentials.

### Pages and UI

| Original source | Original behavior | Python counterpart |
| --- | --- | --- |
| `components/Navbar.tsx`, `app/layout.tsx` | Brand, Features, How It Works, Pricing, login/signup, logged-in dashboard/logout | `pricewise/templates/base.html`, shared Jinja context and Flask page routes |
| `app/page.tsx` | “Compare Prices with AI Precision” hero, product search, five category chips, four trending cards, footer | `pricewise/templates/home.html`, `trending_deals()` in `pricewise/services/catalog.py` |
| `app/search/page.tsx` | Best-price pick, retailer rows, history chart, wishlist, target alert, similar alternatives | `search.html`, `product.html`, `partials/product_detail.html`; catalog persistence and recommendation service |
| `app/(auth)/login/page.tsx` | Toggle login/signup, password visibility, email/password and Google login | `auth.html`, account service, Flask auth routes; Google optional when configured |
| `app/auth/callback/page.tsx` | Reads JWT from query string and redirects to dashboard | Server-side Google callback establishes a cookie session; token-in-URL callback is unnecessary |
| `app/dashboard/page.tsx` | Sidebar, saved product cards, alerts and recent searches, user initials | `dashboard.html` overview; authenticated dashboard routes |
| `app/dashboard/wishlist/page.tsx` | Saved-product grid | Dashboard wishlist section, with removal support |
| `app/dashboard/alerts/page.tsx` | Product targets and alert status | Dashboard alerts section, including cancellation and checking |
| `app/dashboard/history/page.tsx` | Ten recent searches linking back to results | Dashboard history section, with owner-scoped history and clear action |
| `app/features/page.tsx` | Six feature cards | `info.html` Features page |
| `app/how-it-works/page.tsx` | Five numbered steps | `info.html` How It Works page |
| `app/pricing/page.tsx` | Free plan and signup link | `info.html` Pricing page; no payment service was present |
| Original local assets and utility classes | Indigo/white/emerald visual style and system font | Local static images, CSS and JavaScript; no CDN or Node server required |

### APIs and business logic

| Original endpoint/service | Source behavior | Converted responsibility |
| --- | --- | --- |
| `POST /api/auth/signup` | Unique email, bcrypt password hash, JWT | Validated registration, Werkzeug password hash, signed session |
| `POST /api/auth/login`, `GET /api/auth/me` | Password verification and JWT-protected profile | Validated cookie authentication and profile |
| `GET /api/auth/google`, `/google/callback` | Google profile/email, create or find user, return JWT | Optional Google OpenID Connect; local signup works offline |
| `GET /api/search?q=` | Google Shopping SerpAPI, normalize title/price/source/link/thumbnail/rating/delivery | `search_catalog()`, async HTTPX providers and separate actual BeautifulSoup scrapers |
| `GET /api/products/trending` | Concurrent searches for headphones, watch, laptop, coffee maker; choose cheapest result | `trending_deals()`, with explicit offline sample provenance |
| `GET /api/products/alternatives?title=&price=` | Detect category, search category, title-word Jaccard overlap, top three | `detect_category()`, `word_overlap_score()`, `rank_alternatives()`; same-currency cheaper results only |
| `GET /api/products/price-history?name=` | Find product by name, return chronological price points | Persistent `PriceHistory`, product history API and local chart |
| `POST /api/products/find-or-create` | Name-based product creation for save/alert controls | Stable catalog product identity and retained compatibility route |
| `GET/POST /api/dashboard/wishlist` | Owner wishlist; unique user/product pair | Owner-scoped wishlist read/add and safe duplicate handling; removal added |
| `GET/POST /api/dashboard/alerts` | Owner target-price alerts | Owner-scoped read/create/update/cancel and validation |
| `GET /api/dashboard/search-history` | Latest ten searches for authenticated user | Search records linked to their authenticated owner |
| `POST /api/dashboard/run-price-tracker` | Run global tracker manually | Authenticated checking; scheduled checks supplied by APScheduler |
| `priceTracker.service.ts` | Fetch saved/alerted products, record lowest price, trigger when price ≤ target | Python tracking service, persisted history and durable in-app notification |
| `email.service.ts` | Resend HTML price-drop message | Optional Resend HTTP API; notification remains available without an email service |
| `GET /api/health` | `{status: "ok"}` | Flask health API and executable startup smoke check |

### Database

All eight original Prisma entities are represented in
`pricewise/models.py`: `User`, `Product`, `Store`, `Price`, `PriceHistory`,
`Wishlist`, `PriceAlert` and `SearchHistory`.

| Original relationship/field | SQLite implementation |
| --- | --- |
| User email unique, optional password and Google ID | Unique email/Google ID, nullable password hash for OAuth accounts |
| Product → prices/history/wishlist/alerts | Foreign keys and SQLAlchemy relationships; persistent UUIDs |
| Store → prices | Store rows referenced by persisted offers |
| Price amount/shipping/delivery/fetched time | Decimal amount, shipping/delivery metadata, fetched time; offer URL added |
| Wishlist unique user/product | Database uniqueness constraint and idempotent add |
| Alert active/triggered/cancelled | Validated statuses and positive target amount; one reusable user/product alert |
| Nullable search-history user | Anonymous search possible; authenticated searches linked to owner |
| Product `specs` JSON | JSON column retained; no invented specification feed |
| No original notification entity | `Notification` added for persistent, demonstrable offline price-drop messages |
| No original data-source/currency boundary | Currency and provenance prevent comparing unlike currencies or mixing sample and live prices |

The app creates its schema at startup. SQLite foreign keys, positive-price
checks and unique constraints guard persisted data. Writable files live in the
platform user-data folder or `PRICEWISE_DATA_DIR`, outside PyInstaller's
temporary extraction directory. The original PostgreSQL server is not needed.

## Defects and placeholders found in the reference

These behaviors were considered during conversion, rather than being silently
carried forward as broken controls:

- The original search controller writes anonymous history even when a token is
  present, while the dashboard queries by owner; saved searches therefore do not
  appear reliably in the original dashboard.
- The original manual tracker endpoint has no authentication middleware.
- Target alert input and original registration fields lack server-side shape,
  length and numeric validation. Duplicate wishlist insertion throws a Prisma
  error rather than returning an idempotent result.
- The source labels alternatives as cheaper but does not filter out higher
  prices. The actual ranking is category detection plus title-word overlap, not
  a trained AI model or specification-understanding service. The Python version
  preserves this understandable algorithm and filters for positive savings.
- The original search page puts unrelated result titles into “Compare
  Retailers.” The conversion groups offers only for the same normalized title,
  currency and provenance; other products remain separate results.
- The original `Price` schema has no outbound URL and its search service does
  not persist returned store/price records. The conversion persists normalized
  products, stores, offers and price history.
- Original pricing is always rendered with `$`, with no explicit currency
  field. The conversion keeps source currencies separate and displays them.
- The original “Forgot?” and footer links point to `#`; “Add New Alert” has no
  click handler; the dashboard links to a nonexistent Settings page; the
  microphone is a decorative icon. Functional navigation/actions or clearly
  described alternatives replace these placeholders. No working password-reset
  backend or Settings feature existed to migrate.
- The source has no actual HTML scraping, offline dataset, Python executable,
  browser smoke tests or meaningful backend test suite. These are additions
  required by the conversion request.
- The source unconditionally constructs services requiring external credentials;
  the conversion makes live integrations optional so local demonstration works
  without secrets or internet.

## Network and packaging boundaries

Actual HTML scraping uses fixed sandbox origins intended for scraping practice,
robots checks, HTTPX timeouts and independent BeautifulSoup parsers. Sandbox
prices remain labelled samples, even when freshly downloaded. SerpAPI remains
a separate optional live API integration. Offline demo prices are hand-authored
examples with no purchase links and must never be represented as current
retailer offers.

The executable starts Waitress on `127.0.0.1`, initializes Flask/SQLite and
opens a browser only after the health endpoint responds. `PriceWise.spec`
packages templates/static files and Python dependencies into one executable.
The Windows workflow builds on a 64-bit Windows runner, then starts the actual
executable and exercises health, UI/assets, signup, SQLite creation and account
persistence after a restart before uploading it.

Windows 10/11 x64 is the intended target. A macOS development session cannot
establish Windows compatibility: no Windows executable build or Windows manual
test is claimed until the workflow has run successfully and the artifact has
been tested on the target systems. Build instructions follow [PyInstaller's
platform-specific packaging documentation](https://pyinstaller.org/en/latest/operating-mode.html)
and [Flask's Waitress deployment documentation](https://flask.palletsprojects.com/en/stable/deploying/waitress/).
