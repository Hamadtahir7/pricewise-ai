# PriceWise AI — Python conversion

A Flask/Jinja2 conversion of the supplied PriceWise Next.js and Express repositories. Search products, compare offers for the same model, discover cheaper alternatives, save a wishlist, view price history and create target-price alerts. One Python process serves the whole application; SQLite needs no database server, and no Node.js server is used.

Software Construction and Development university project by **Hamad Tahir, Abdussalam and Muhammad Awais**. The original [project PDF](pricewise.pdf) and [original README](docs/ORIGINAL_README.md) are preserved. See [reference analysis](docs/REFERENCE_ANALYSIS.md) for the source-to-Python conversion map, and [HANDOFF.md](HANDOFF.md) for evaluation evidence, limitations and suggested commits.

## Run locally

Use Python 3.11 or newer. From this repository on macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python launcher.py
```

On Windows PowerShell:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python launcher.py
```

If PowerShell blocks activation, use `.venv\Scripts\python.exe` directly in place of `python`; activation is optional. The launcher initializes SQLite, binds to `http://127.0.0.1:5000` and opens the default browser after a health check. Stop the server with Ctrl+C. For a different port or no browser:

```bash
python launcher.py --port 5055 --no-browser
```

**No account or password is pre-created.** Choose Sign Up to create a local account. No API keys, Google account, email service or internet connection are required for the default demo. Installing Python packages initially requires internet or a pre-populated package cache; the packaged Windows app will include them.

## Demonstrate the project

1. Open the home page and its four trending sample cards.
2. Create a local account. Search `Sony WH-1000XM5` to view three sample retailer prices, the lowest-price highlight, sample history chart and cheaper headphones ranked by the original similarity algorithm.
3. Save the product with the heart button. Set a target of **280 USD**; the sample price is **279.99 USD**.
4. Open Dashboard → Price Alerts → **Check tracked prices now**. A clearly labelled demo notification appears, and the alert becomes Triggered. Check again to show duplicate notifications are prevented.
5. View Wishlist and Search History. Remove a product, clear history and mark the notification read.
6. Restart the application and sign in again to show SQLite persistence.
7. Separately demonstrate genuine scraping with the command below or search `books` / `laptop` and select **Live search**.

Demo checks repeat the current sample price. They do not invent fresh live prices or send demo emails. Set a target below the sample price to demonstrate an alert remaining active. Tracking also runs daily at **06:00 in the computer's local timezone** while the application is running; missed checks are not performed while it is closed.

## Three data modes

| Mode | Behavior |
| --- | --- |
| `demo` (default) | Offline catalog with 24 sample products, including seven iPhone models. Each has three sample stores and seven illustrative history points. Prices are labelled as samples. Demo browsing and tracking make no external requests. |
| `live` | Concurrent optional SerpAPI and real HTML scraping. No fallback to the offline catalog. Failure or no matching products is explained. |
| `auto` | Attempts live sources first; if none return matches, explicitly announces the fallback to demo prices. |

Set `PRICEWISE_MODE` in `.env` for the application default. The search filter also supports a mode for an individual search. Product records keep their provenance when opened later or tracked; demo records never become live records.

For retail-only search, set `PRICEWISE_MODE=live`, `PRICEWISE_SCRAPING_ENABLED=0` and a private `SERPAPI_KEY`, then restart. Search and trending use Google Shopping US even if an old link requests demo or automatic mode. Missing listings and provider failures are shown without substituting sample prices. Search results follow provider order by default. Open a listing for its comparison and price history.

### Local currency in retail-only mode

Install the updated requirements and restart. The country selector uses a saved browser choice first, followed by an optional proxy country header, the browser time zone, the region in the browser language, and finally the United States. Choose Automatic to clear a saved choice. Only set `PRICEWISE_COUNTRY_HEADER` behind a trusted proxy that overwrites that header on every request and prevents direct access to the app.

Listings still come from Google Shopping US. JavaScript displays estimates alongside the original price using [ExchangeRate-API](https://www.exchangerate-api.com/docs/free). The server caches daily rates and stops using data older than 48 hours. It sends no visitor location or search terms to the rate provider. Without JavaScript or a usable rate the site shows original amounts. History uses the same snapshot for all points. Budgets include their currency in the search URL. Existing filters keep that currency when shared. Alerts, retailer checkout, stored prices and the product API use original currencies.

### Educational HTML scraping

The sandbox uses **HTTPX + BeautifulSoup** independently of SerpAPI.

- [Books to Scrape](https://books.toscrape.com/): at most two catalog pages by default; search `books` or a title on those pages.
- [Web Scraper's educational e-commerce site](https://webscraper.io/test-sites/e-commerce/allinone/computers/laptops): bounded fixed categories for laptops, tablets and phones.

Both sites are scraping sandboxes. Their fetched prices are labelled **scraped sandbox samples**, not real retailer offers. Requests check robots rules, respect crawl pacing, refuse redirects/off-site fetch targets, use timeouts and limit response sizes. The application does not bypass site restrictions. Ordinary sandbox searches do not cover the entire web or all 1,000 book titles.

```bash
python scripts/check_live_sources.py
```

This command performs actual internet requests and reports counts, a normalized example and any source failures. Deterministic unit tests use HTML fixtures and HTTPX mock transports instead.

### Reading search results

Check each offer's source when a search mixes educational examples and retail prices. A successful network request alone does not make a price a retail offer.

| Source | Price type | Currency | Stored provenance |
| --- | --- | --- | --- |
| Offline catalog | Hand-authored sample | USD | `demo` |
| Books to Scrape | Educational sample fetched from HTML | GBP | `scraped_sandbox` |
| Web Scraper electronics | Educational sample fetched from HTML | USD | `scraped_sandbox` |
| Google Shopping through SerpAPI | Retail offer returned by the provider | USD or GBP | `serpapi` |

The HTML scrapers skip prices that explicitly contradict the site's currency. For example, a book marked `$12` is skipped instead of being recorded as £12. Neither scraper converts currencies.

For SerpAPI, a displayed price and an extracted amount must agree when both are supplied. For example, a result showing `$129.99` with an extracted value of `12.99` is skipped to avoid recording a false price drop. A single valid price field is sufficient.

During a live search or tracking refresh, PriceWise keeps the lowest listed price from each retailer for the same product title, currency and source type. For example, if one store lists the same model for $90 and $75, PriceWise keeps the $75 listing and its link, regardless of result order. When prices tie, a listing with a usable link wins over one without a link. Each refresh starts fresh, so an old discount cannot override today's higher price.

For HTML searches, terms containing digits must match whole words. A search for `Galaxy S2` excludes `Galaxy S20`. Words without digits still allow prefix matches. Spacing or punctuation differences in model numbers can prevent a match.

If a later book page fails after an earlier page returned matches, the search keeps those matches and reports the failed page in the API's `warnings` list. A missing title in that response may be on an unread page. If no matches were collected before the failure, the other providers can still return their results.

The scrapers read fixed catalog pages before filtering by your query. A page with no readable listings produces a source warning, even if the site returned HTTP 200. A readable page with no matching products produces an empty result without that warning.

## Optional integrations

Copy `.env.example` to `.env` and supply only the integrations you need. Never commit `.env`.

- **SerpAPI:** set `SERPAPI_KEY` for the `google_shopping` API integration. US/English searches accept a single positive amount in USD (`$`/`USD`) or GBP (`£`/`GBP`). Currency codes are case-insensitive. Unlabelled amounts default to USD. No currency conversion is performed. Unsupported or conflicting labels, ranges and unreadable displayed prices are skipped even when a numeric `extracted_price` is present. Live trending fetches four category queries concurrently. APIs may have quotas or charge fees.
- **Google login:** set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `GOOGLE_CALLBACK_URL`. Register the callback exactly with Google, normally `http://127.0.0.1:5000/api/auth/google/callback`. Changing the server port requires changing both callback settings. The login button appears only when credentials are configured. OpenID Connect verifies the identity/email. Existing local accounts are not automatically linked to a Google account.
- **Email alerts:** set `RESEND_API_KEY` and `EMAIL_FROM` to a sender authorized by your Resend account. Non-demo triggered alerts call Resend using HTTPX. A durable in-app notification remains available even if delivery fails; its API `email_status` shows `sent`, `failed` or `disabled`. There is no automatic retry queue.

Passwords use Werkzeug's salted password hashing. Browser login uses signed HttpOnly/SameSite cookies and CSRF tokens. The REST API also supports seven-day signed Bearer tokens; these are Python application tokens, not the old Express JWT format. HTML output escapes user/provider text and rejects executable outbound links.

## Data and settings

SQLite, the generated session key and rotating application logs live in:

- Windows: `%LOCALAPPDATA%\PriceWise`
- macOS: `~/Library/Application Support/PriceWise`
- Linux: `$XDG_DATA_HOME/pricewise`, or `~/.local/share/pricewise`

Set `PRICEWISE_DATA_DIR` to override this path, for example `.data` for a workspace-local development database. The app creates the directory and schema on startup. The executable never writes into its temporary extraction directory. The source `.env` is read from the repository; the executable reads an optional `.env` alongside `PriceWise.exe`.

Other settings in `.env.example`: `PRICEWISE_SCHEDULER_ENABLED`, `PRICEWISE_SCRAPING_ENABLED`, `HTTP_TIMEOUT`, `PRICEWISE_PORT`, `PRICEWISE_OPEN_BROWSER` and optional `PRICEWISE_SECRET_KEY`. If no key is supplied, a random one is generated once and saved locally. Back up `pricewise.db` while the application is closed; retain `session.key` if existing sessions must survive a restart. Removing the data folder resets all local accounts and records.

## REST API

Original relevant API paths are retained. JSON errors use a suitable HTTP status and `{ "error": { "code": "...", "message": "..." }, "message": "..." }`. Invalid input returns 400, authentication failures 401, missing owner-scoped records 404 and duplicate/conflicting registrations 409.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Health and default data mode |
| GET | `/api/auth/csrf` | Obtain a CSRF token and session cookie |
| POST | `/api/auth/signup`, `/api/auth/login`, `/api/auth/logout` | Account access |
| GET | `/api/auth/me` | Current user's profile |
| GET | `/api/auth/google`, `/api/auth/google/callback` | Optional Google sign-in |
| GET | `/api/search?q=...&mode=demo` | Product search, data provenance and notices |
| GET | `/api/products/trending` | Trending product array |
| GET | `/api/products/<id>` | Product, offers, provenance and history |
| GET | `/api/products/<id>/history` | Chronological price observations |
| GET | `/api/products/price-history?name=...` | Original name-based history compatibility endpoint |
| GET | `/api/products/alternatives?title=...&price=...&currency=USD` | Up to three cheaper same-currency alternatives |
| POST | `/api/products/find-or-create` | Authenticated compatibility endpoint; prefer product IDs returned by search |
| GET/POST | `/api/dashboard/wishlist` | Owner wishlist; POST `productId` |
| DELETE | `/api/dashboard/wishlist/<id>` | Remove owner's wishlist record |
| GET/POST | `/api/dashboard/alerts` | Owner alerts; POST `productId`, `targetPrice` |
| DELETE | `/api/dashboard/alerts/<id>` | Cancel owner's alert |
| GET/DELETE | `/api/dashboard/search-history` | Owner history / clear it |
| GET | `/api/dashboard/notifications` | Persistent inbox with email delivery status |
| PATCH | `/api/dashboard/notifications/<id>` | Mark owner's notification read |
| POST | `/api/dashboard/run-price-tracker` | Check only current user's saved/alerted products |

For cookie-authenticated writes, fetch `/api/auth/csrf`, retain the cookie, and send `X-CSRF-Token`. Signup/login rotate the session and return the new CSRF token. A verified `Authorization: Bearer <token>` header authenticates non-browser API writes without CSRF. POST bodies are JSON objects, apart from the separate HTML form routes.

Example in Python after starting the app:

```python
import httpx

with httpx.Client(base_url="http://127.0.0.1:5000") as client:
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    response = client.post("/api/auth/login",
        json={"email": "your-local-account@example.com", "password": "your-password"},
        headers={"X-CSRF-Token": csrf})
    response.raise_for_status()
    headers = {"Authorization": "Bearer " + response.json()["token"]}
    products = client.get("/api/search", params={"q": "headphones", "mode": "demo"}).json()["results"]
    saved = client.post("/api/dashboard/wishlist",
        json={"productId": products[0]["id"]}, headers=headers)
    print(saved.status_code, saved.json())
```

## Test and inspect

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m pip check
```

Tests cover authentication, CSRF, API validation, owner isolation, persistence, search/filter behavior, actual HTML parsers, robots restrictions, compressed responses, async concurrency, failures, wishlist, tracking, notification delivery and launcher behavior. They need no credentials or external network. Exact executed results and environment are recorded in [HANDOFF.md](HANDOFF.md).

With the server running, optionally exercise the complete UI using installed Google Chrome:

```bash
python scripts/browser_smoke.py --url http://127.0.0.1:5000
```

This creates a test account in the selected local database and saves desktop/mobile screenshots under ignored `artifacts/`. Alternatively, run `python -m playwright install chromium`, then supply its executable using `--browser-path`. Screenshots, virtual environments, reference repositories, databases, caches, secrets and build output are excluded by `.gitignore`.

## Windows executable

`PriceWise.spec` produces a **single-file `PriceWise.exe`** containing Python, templates, static files and dependencies. It targets Windows 10/11 x64. PyInstaller must run on Windows to produce the Windows executable.

On a Windows x64 machine:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m PyInstaller --clean --noconfirm PriceWise.spec
python scripts/smoke_executable.py dist/PriceWise.exe
```

The GitHub Actions workflow `.github/workflows/windows-build.yml` performs these steps on a Windows runner. It starts the **actual frozen executable**, checks bundled UI/assets, creates an account, restarts the executable and verifies database persistence before uploading the artifact. After you manually review and commit the work, run the workflow from GitHub Actions and download `PriceWise-Windows-x64`. Double-click the extracted `.exe`; Python does not need to be installed separately.

**This macOS session has not built or tested a Windows executable.** The workflow and smoke test are provided; Windows 10 and 11 manual verification remains necessary. The current Git repository and history are preserved, with all conversion changes left unstaged and uncommitted.

## Structure

```text
pricewise/
  __init__.py          # factory, schema setup, errors, security headers
  config.py           # environment settings and writable paths
  models.py           # eight converted entities plus Notification
  security.py         # authentication, CSRF, login attempt limit
  utils.py            # reusable validation
  routes/             # Jinja pages/forms and JSON API
  services/           # catalog, accounts, providers, recommendations, tracker, email
  scrapers/           # independent HTML parsers and access policy
  templates/          # original UI converted to Jinja
  static/             # local CSS, JS, branding and offline illustrations
tests/                # isolated SQLite and HTTPX fixture tests
scripts/              # browser, real scraping and frozen-executable checks
docs/                 # original README and source analysis
launcher.py           # local Waitress server and browser launcher
PriceWise.spec        # Windows packaging
.github/workflows/    # Windows build and executable smoke test
```

Recommendations deliberately preserve the source's category/word-overlap heuristic. The PriceWise AI brand does not imply a new trained ML model. Model identity is conservatively based on normalized title, currency and provenance; sellers with differently worded titles may appear as separate products.
