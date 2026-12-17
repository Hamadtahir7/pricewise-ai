# PriceWise conversion handoff

## Delivered implementation

The supplied Next.js frontend and Express/Prisma backend have been converted in this existing repository to a single Flask application with Jinja2, local CSS/JavaScript, SQLAlchemy/SQLite, asynchronous HTTPX providers, BeautifulSoup scrapers, APScheduler tracking and a PyInstaller Windows build configuration. There is no Node.js runtime dependency.

The source repos were extracted into ignored `.reference/` and thoroughly inspected. A SHA-256 comparison confirmed that all 37 frontend and 27 backend common files match the two separate archives. See [docs/REFERENCE_ANALYSIS.md](docs/REFERENCE_ANALYSIS.md) for page/endpoint/entity mapping and defects found in the original code. The user's pasted request governed the conversion; instructions or tooling stubs inside reference documents were treated as source material.

The indigo/white/emerald layout, exact home hero copy, system typography, original branding assets, navigation, category chips, trending cards, comparison view, alternatives sidebar, authentication tabs and dashboard sidebar are retained. React components became Jinja partials; charts and progressive enhancement use local JavaScript. Sample product illustrations are local SVGs so the demo needs no external image server.

Implemented features: local registration/login/logout, optional Google sign-in, search and source/retailer/price/sort filters, exact-model retailer comparison, cheaper alternatives, trending products, wishlist add/remove, owner-linked search history and clearing, persistent price history and chart/table, target alerts/create/update/cancel, manual and daily checking, persistent notifications/read status and optional Resend emails.

## University requirement evidence

| University requirement | Exact implementation locations | Demonstration / verification |
| --- | --- | --- |
| 1. Functions and modular programming | `pricewise/__init__.py:create_app`; `routes/api.py`, `routes/web.py`; `services/accounts.py:register_user`, `add_wishlist`, `set_alert`; `services/catalog.py:search_catalog`, `persist_offers` | Route handlers reuse service functions. UI and REST requests share validation and persistence. |
| 2. Actual web scraping | `pricewise/scrapers/books.py:parse_books`, `scrape_books`; `scrapers/webscraper.py:parse_electronics`, `scrape_electronics`; `scrapers/common.py:AccessPolicy.fetch_html`, `parse_price` | `python scripts/check_live_sources.py` performs real HTML requests and BeautifulSoup parsing. Latest executed check returned 40 books and 117 laptops. Prices remain sandbox samples. |
| 3. Appropriate asynchronous programming | `pricewise/services/providers.py:fetch_live_offers`, `fetch_serpapi`; `services/catalog.py:trending_deals` local `fetch_categories`; `services/tracking.py:fetch_tracked_products`; `services/notifications.py:send_price_drop_email` | Async HTTPX, `asyncio.gather`, bounded concurrency, isolated source failures. `tests/test_providers.py:test_live_sources_are_concurrent_and_isolate_partial_failure` uses a rendezvous, so sequential fetching would fail. DB work stays synchronous. |
| 4. Meaningful names/readability | `models.py` entity names, `utils.py` reusable validators, named route/service/scraper functions throughout | Small modules with explicit responsibilities, docstrings and targeted type hints; no separate worker/queue/database service to configure. |
| 5. Defensive programming | `utils.py:clean_text`, `money`, `safe_url`, `local_return_path`; `security.py:load_user_and_check_csrf`, `LoginLimiter`; `services/accounts.py:owned_record`; model constraints; `scrapers/common.py:AccessPolicy`; factory error handlers | Tests cover malformed/oversized input, NaN/negative prices, invalid tokens/CSRF, duplicate registrations/wishlist, owner isolation, robots restrictions, unsafe URLs, compressed HTML, timeouts and provider failures. API errors use safe structured messages. |
| 6. API consumption / own API | `pricewise/routes/api.py` retains original API paths and adds removal/inbox actions; `services/providers.py:fetch_serpapi`; `services/notifications.py:send_price_drop_email`; optional Google in `routes/web.py:google_callback` | Local `/api/health`, `/api/search`, `/api/dashboard/...` work offline in demo. SerpAPI and Resend payloads are tested with HTTPX mocks. Google configured initialization and verified/unverified callbacks are tested. |
| 7. Dependency/package management | `requirements.txt`, `requirements-dev.txt`, `.env.example`, `.gitignore`, README virtual-environment steps | Actual `.venv` created; dependencies installed; `python -m pip check` reports no broken requirements. No environment/secrets are staged. |
| 8. Python source and relevant files | `pricewise/`, `launcher.py`, `tests/`, `scripts/`, templates/static, `pytest.ini`, this handoff and source analysis | `python -m compileall -q pricewise launcher.py scripts tests` succeeds; all authored implementation files remain in the working tree. |
| 9. Standalone Windows executable | `PriceWise.spec`; `launcher.py:main`, `open_browser_when_ready`; `.github/workflows/windows-build.yml`; `scripts/smoke_executable.py:run_smoke_test` | Configures a one-file `PriceWise.exe` with bundled Python/templates/assets, writable user-data paths, loopback Waitress and automatic browser opening. Windows CI builds and launches the actual binary, checks UI/auth and restart persistence before upload. **No Windows binary was built or tested in this macOS session.** |

## Actual verification performed

Environment: macOS, Python **3.12.9**. Installed package versions used for the checks include Flask 3.1.3, Flask-SQLAlchemy 3.1.1, SQLAlchemy 2.1.10, HTTPX 0.29.0, BeautifulSoup4 4.15.0, APScheduler 3.11.3, Authlib 1.9.12, Requests 2.34.2, Waitress 3.0.2, Pytest 9.2.0, Playwright 1.66.0 and PyInstaller 6.22.3. Python 3.11 is the Windows CI target; it has not been executed on this Mac.

| Executed check | Actual result |
| --- | --- |
| `.venv/bin/python -m pytest -q` | **135 passed in 20.09s** on the latest completed automated run. No network/credentials required. |
| `.venv/bin/python -m pip check` | **No broken requirements found.** Pip also reported that its default user cache was not writable in this environment; package installation and checks completed. |
| `.venv/bin/python -m compileall -q pricewise launcher.py scripts tests` | Passed. |
| `git diff --check` | Passed for tracked working-tree changes. No staging/commit/push was performed. |
| Local Flask test-client pages/API | Home, auth, search, information pages, product/history and dashboard actions covered in automated tests. |
| Waitress launched on `127.0.0.1:5055` | Local server started with workspace-local data and scheduler disabled for verification. |
| `scripts/browser_smoke.py` against installed local Google Chrome | Passed full registration → search → history chart → retailer comparison → wishlist → target alert → check prices → triggered inbox → mark read → clear search history → remove wishlist → filter/sort → mobile navigation/overflow checks. **No JavaScript console or page errors.** |
| Desktop/mobile screenshot review | Captured and visually inspected the original-style storefront and mobile comparison. Screenshots are in ignored `artifacts/` and can be regenerated with the browser script. |
| `scripts/check_live_sources.py` using real outbound HTTPS | Passed after fixing compressed-response handling. `books`: **40** results from Books to Scrape; `laptop`: **117** results from Web Scraper. Names, prices, currencies, source links and images normalized; sandbox flags present. No API keys used. |
| SerpAPI / Resend / Google | Request and response behavior exercised with mocks and optional integration initialization. **No credentialed SerpAPI search, real Google login or real alert email delivery was performed.** |
| Windows build / actual frozen Windows smoke test | **Not executed here.** Workflow is configured, with manual Windows 10/11 checks still required. |

Tests are split into `test_auth.py`, `test_api.py`, `test_validation.py`, `test_tracking.py`, `test_scrapers.py`, `test_providers.py` and `test_launcher.py`, using isolated SQLite databases and fixture/mocked HTTPX responses.

Problems found and fixed during verification included invalid mock HTML content types, double decoding of compressed live responses, book searches accidentally matching notebook computers, stale retailer prices surviving a refresh, an Authlib Requests dependency missing from installation, and optional live trending initially lacking the original four category searches. Each behavioral issue has corresponding automated coverage where appropriate.

## Data provenance and safety decisions

- The 17-product offline catalog is hand-authored. Its three stores, prices and initial seven history points are illustrative. Demo badges appear on cards, comparisons, history, alerts and messages; sample records have no purchase URLs.
- Real HTML is fetched from two sites built for scraping practice. Their website prices are still sample data, stored as `provenance="scraped_sandbox"` and `is_demo=true`. A freshly scraped page is not represented as a genuine retail offer.
- Optional SerpAPI results have `provenance="serpapi"` and `is_demo=false`. Currency/provenance form part of the product identity; sample and genuine data cannot overwrite each other.
- Retailer offers are grouped only for the same normalized product title, currency and provenance. Different models remain separate products. Refreshed batches remove stale absent offers. The tracker will not trigger an alert on a cheaper but different model or another currency.
- Browser auth moved from localStorage JWTs to HttpOnly cookies with CSRF protection. The REST API offers signed seven-day Bearer tokens for explicit API clients. These do not parse the original Express JWTs.
- Passwords are hashed, API keys come from environment variables, HTTPX request logging is suppressed to avoid exposing query-string API credentials, and outbound HTML URLs are checked. User ownership is enforced on reads, updates and deletions.
- Manual tracking is authenticated and restricted to the user's products; scheduled checks run for all saved/active-alert products. A lock, conditional alert transition and unique notification guard prevent duplicate triggering in the intended single local process.

## Remaining limits and explicit alternatives

1. **Windows distribution requires the Windows build.** No `.exe` is fabricated or cross-compiled on macOS. After manual source review and commits, run the provided workflow; it uploads an artifact only after executing its frozen smoke test. Test the resulting file manually on Windows 10 and Windows 11 x64, including first run, browser opening, user-data path permissions and restart persistence. Code signing/installer generation is outside this single-executable project.
2. **Optional services require real credentials.** Offline account/search/tracking/inbox work without them. External quotas, provider availability and sender/domain setup can affect live search, Google OAuth and Resend. Failed email remains in-app and is not automatically retried. No genuine email was sent during development.
3. **Scraping coverage is intentionally bounded.** The book scraper reads two pages by default (the function caps at three); electronics uses three fixed category paths. It does not scrape arbitrary URLs, bypass access restrictions or claim comprehensive shopping coverage. Robots/network errors fail safely. Scraped prices are sandbox examples.
4. **Recommendations preserve the source heuristic.** Category keywords plus Jaccard word overlap rank up to three strictly cheaper, same-currency candidates. No trained model, external LLM or specification-equivalence guarantee is claimed. Raw available product descriptions/specs are retained, but there is no original specification extraction engine to migrate.
5. **Exact title grouping is conservative.** Different retailer wording can prevent grouping equivalent models; this avoids falsely treating different models as identical. Unsupported shopping currencies are skipped rather than converted using invented rates. Live/sandbox searches can show products in different currencies, but comparisons/alternatives/history remain within a product's currency.
6. **Tracking runs while the app is open.** APScheduler checks daily at 06:00 in local system time; no background Windows service is installed. Manual checking makes the feature demonstrable. Demo checks repeat a labelled sample price and can trigger when that sample meets the target; they never claim an actual market drop.
7. **Local educational deployment.** Waitress binds loopback. This is not a public multi-worker deployment, with distributed rate limiting or distributed scheduler coordination. Old PostgreSQL records are not migrated because the supplied archives contain schema/code, not a database dump.
8. **Original placeholders are resolved or documented.** Footer `#` links now open informational pages, Add New Alert navigates to product search, the microphone uses optional browser speech support with a fallback message, and the nonexistent Settings link is omitted. A compatibility `/dashboard/settings` redirects to Dashboard. The original Forgot-password link had no backend; no email password-reset service is claimed. Existing-account Google auto-linking is deliberately avoided; sign in using the existing password.
9. **Manual-creation API has no fabricated price.** `find-or-create` remains for compatibility and requires authentication. Canonical search product IDs should be used for tracking. Manually named products without observed provider offers may have no current price and will be skipped until a matching source identity exists.

## Suggested incremental commits — no Git commands were run for these

All implementation is currently **unstaged and uncommitted**. Preserve genuine authorship when the group reviews it; do not claim this already-completed conversion was independently written by another member. The following are proposed review groups, not executed staging instructions. Each list names exact paths rather than broad staging commands.

### 1. Preserve source evidence and document the conversion

Suggested title: `docs: preserve original requirements and map PriceWise sources`

Files: `docs/ORIGINAL_README.md`, `docs/REFERENCE_ANALYSIS.md`. Include removal/rename of the old root file **`README.md ` (with its trailing space)** when reviewing the preservation change. Keep existing `pricewise.pdf` and `.gitattributes` unchanged.

### 2. Add configuration, schema and shared security utilities

Suggested title: `feat: add SQLite models and application security foundations`

Files: `.gitignore`, `.env.example`, `requirements.txt`, `requirements-dev.txt`, `pytest.ini`, `pricewise/config.py`, `pricewise/models.py`, `pricewise/utils.py`, `pricewise/security.py`, `pricewise/services/__init__.py`.

### 3. Add actual scraping and asynchronous external providers

Suggested title: `feat: fetch and normalize prices with async providers and HTML scrapers`

Files: `pricewise/scrapers/__init__.py`, `pricewise/scrapers/common.py`, `pricewise/scrapers/books.py`, `pricewise/scrapers/webscraper.py`, `pricewise/services/providers.py`, `pricewise/services/recommendations.py`, `tests/test_scrapers.py`, `tests/test_providers.py`, `tests/fixtures/books.html`, `tests/fixtures/electronics.html`, `scripts/check_live_sources.py`.

### 4. Add catalog, user features, tracking and Flask endpoints

Suggested title: `feat: implement PriceWise catalog accounts dashboard and alerts`

Files: `pricewise/__init__.py`, `pricewise/services/catalog.py`, `pricewise/services/accounts.py`, `pricewise/services/notifications.py`, `pricewise/services/tracking.py`, `pricewise/routes/__init__.py`, `pricewise/routes/api.py`, `pricewise/routes/web.py`.

### 5. Convert the original interface to local Jinja/CSS/JavaScript

Suggested title: `feat: port PriceWise storefront and dashboard to Jinja`

Files: `pricewise/templates/base.html`, `pricewise/templates/home.html`, `pricewise/templates/search.html`, `pricewise/templates/product.html`, `pricewise/templates/auth.html`, `pricewise/templates/dashboard.html`, `pricewise/templates/info.html`, `pricewise/templates/error.html`, `pricewise/templates/partials/macros.html`, `pricewise/templates/partials/product_detail.html`, `pricewise/static/css/app.css`, `pricewise/static/js/app.js`, `pricewise/static/favicon.ico`, `pricewise/static/images/logo.png`, `pricewise/static/images/google.png`, `pricewise/static/images/headphones.svg`, `pricewise/static/images/watch.svg`, `pricewise/static/images/laptop.svg`, `pricewise/static/images/coffee.svg`, `pricewise/static/images/earbuds.svg`, `pricewise/static/images/phone.svg`, `pricewise/static/images/keyboard.svg`, `pricewise/static/images/book.svg`, `pricewise/static/images/product.svg`.

### 6. Verify application behavior and the actual browser flow

Suggested title: `test: verify authentication ownership tracking and browser workflows`

Files: `tests/conftest.py`, `tests/test_auth.py`, `tests/test_api.py`, `tests/test_validation.py`, `tests/test_tracking.py`, `scripts/browser_smoke.py`.

### 7. Configure Windows packaging and executable verification

Suggested title: `build: package PriceWise for Windows with frozen smoke checks`

Files: `launcher.py`, `PriceWise.spec`, `.github/workflows/windows-build.yml`, `scripts/smoke_executable.py`, `tests/test_launcher.py`.

### 8. Publish setup and evaluation handoff documentation

Suggested title: `docs: explain setup demonstrations verification and remaining limits`

Files: `README.md`, `HANDOFF.md`.

Some early review groups are foundations and will become fully runnable after later groups; run the full suite on the complete sequence. Never include `.reference/`, `.venv/`, `.env`, `.data/`, `artifacts/`, caches or build directories in submission. `git add`, commits, pushes, repository initialization and authorship/configuration changes were not performed during this conversion.

## Genuine follow-up group work

| Member | Proposed new work after review | Evidence to produce |
| --- | --- | --- |
| Hamad Tahir | Run Windows CI and manual Windows 10/11 first-run/browser/persistence checks; fix any platform problems | Workflow result, actual executable SHA-256, target OS details, regression tests and a packaging follow-up commit |
| Abdussalam | Configure permitted SerpAPI/Google/Resend test accounts; validate real auth/search/one consented test notification | Redacted integration evidence, quota/failure observations and targeted tests; never commit credentials |
| Muhammad Awais | Evaluate responsive/accessibility behavior with keyboard and another browser; improve conservative product matching against an annotated fixture set | Reviewed screenshots, accessibility findings, matching examples and measured regression coverage |

Reassign these genuine follow-up tasks as your team prefers. They are not retrospective authorship assignments for the code already delivered.
