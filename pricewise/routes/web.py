"""Server-rendered pages and forms using the same services as the JSON API."""
from __future__ import annotations

from flask import Blueprint, current_app, g, flash, redirect, render_template, request, session, url_for
from werkzeug.exceptions import BadRequest, Unauthorized
from sqlalchemy import select, delete

from pricewise.models import db, User, Wishlist, PriceAlert, SearchHistory, Notification
from pricewise.security import establish_session, login_required
from pricewise.services.accounts import register_user, authenticate_user, get_product, dashboard_data, add_wishlist, set_alert, owned_record
from pricewise.services.catalog import search_catalog, trending_deals, serialize_product
from pricewise.services.currency import conversion_factors, converted_price, countries
from pricewise.services.tracking import run_price_tracker
from pricewise.routes.api import record_search, alternatives_for
from pricewise.utils import clean_text, money, local_return_path

web = Blueprint("web", __name__)


@web.get("/")
def home():
    data = trending_deals()
    return render_template("home.html", deals=data["results"][:4], source_mode=data["source_mode"], notice=data["notice"])


@web.get("/search")
def search():
    query = clean_text(request.args.get("q", ""), "Search query", 1, 200)
    retail_only = current_app.config["RETAIL_ONLY"]
    budget_currency = request.args.get("max_currency", "USD").upper() if retail_only else ""
    if retail_only and budget_currency not in {currency for _, currency in countries().values()}:
        raise BadRequest("Choose a valid price filter currency.")
    max_price = money(request.args["max_price"], "Maximum price") if request.args.get("max_price") else None
    data = search_catalog(query, request.args.get("mode"))
    results = data["results"]
    stores = sorted({offer["store"] for product in results for offer in product["offers"]})
    selected_store = request.args.get("store", "")
    if selected_store:
        filtered = []
        for product in results:
            offers = [offer for offer in product["offers"] if offer["store"] == selected_store]
            if offers:
                product = {**product, "offers": offers, "price": min(o["price"] for o in offers), "source": selected_store, "link": offers[0]["link"]}
                filtered.append(product)
        results = filtered
    if retail_only and results:
        sources = {product["currency"] for product in results}
        factors, _ = conversion_factors(budget_currency, sources)
        if max_price and sources - factors.keys():
            raise BadRequest("Exchange rates are unavailable for this budget. Clear the price filter and try again.")
        for product in results:
            product["comparison_price"] = converted_price(product["price"], factors.get(product["currency"]), budget_currency)
        if max_price:
            results = [p for p in results if p["comparison_price"] is not None and p["comparison_price"] <= max_price]
    elif max_price:
        results = [product for product in results if product["price"] is not None and product["price"] <= max_price]
    sort = request.args.get("sort", "relevance" if retail_only else "price_asc")
    if sort not in {"price_asc", "price_desc", "name", "price", "", "relevance"}:
        raise BadRequest("Choose a valid sort order.")
    if sort == "name":
        results.sort(key=lambda p: (p["currency"], p["name"].lower()))
    elif retail_only and sort != "relevance" and all(p["comparison_price"] is not None for p in results):
        results.sort(key=lambda p: p["comparison_price"], reverse=sort == "price_desc")
    elif sort != "relevance":
        results.sort(key=lambda p: (p["currency"], p["price"] if p["price"] is not None else float("inf")),
                     reverse=sort == "price_desc")
    record_search(query)
    alternatives = alternatives_for(results[0]) if results and not retail_only else []
    return render_template("search.html", query=query, results=results, stores=stores, selected_store=selected_store, max_price=max_price,
                           sort=sort, source_mode=data["source_mode"], notice=data["notice"], alternatives=alternatives,
                           budget_currency=budget_currency)


@web.get("/products/<product_id>")
def product(product_id):
    item = serialize_product(get_product(product_id))
    if current_app.config["RETAIL_ONLY"] and item["is_demo"]:
        return redirect(url_for("web.search", q=item["name"]))
    return render_template("product.html", product=item, alternatives=alternatives_for(item))


@web.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        current_app.extensions["login_limiter"].check(request.remote_addr or "local")
        user = authenticate_user(request.form)
        establish_session(user)
        return redirect(local_return_path(request.form.get("next"), "/dashboard"))
    if g.user:
        return redirect("/dashboard")
    return render_template("auth.html", tab="signup" if request.args.get("tab") == "signup" else "login")


@web.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "GET":
        return redirect("/login?tab=signup")
    user = register_user(request.form)
    establish_session(user)
    flash("Welcome to PriceWise! Your account is ready.", "success")
    return redirect("/dashboard")


@web.post("/logout")
def logout():
    session.clear()
    return redirect("/")


@web.get("/dashboard")
@web.get("/dashboard/<section>")
@login_required
def dashboard(section="overview"):
    if section == "settings":
        return redirect("/dashboard")
    if section not in {"overview", "wishlist", "alerts", "history"}:
        from werkzeug.exceptions import NotFound
        raise NotFound()
    return render_template("dashboard.html", section=section, **dashboard_data(g.user.id))


@web.post("/actions/wishlist")
@login_required
def save_wishlist():
    _, created = add_wishlist(g.user.id, clean_text(request.form.get("product_id"), "Product ID", 1, 36))
    flash("Added to your wishlist." if created else "This product is already in your wishlist.", "success")
    return redirect(local_return_path(request.form.get("return_to")))


@web.post("/actions/wishlist/<item_id>/delete")
@login_required
def remove_wishlist(item_id):
    db.session.delete(owned_record(Wishlist, item_id, g.user.id))
    db.session.commit()
    flash("Removed from your wishlist.", "success")
    return redirect("/dashboard/wishlist")


@web.post("/actions/alerts")
@login_required
def save_alert():
    set_alert(g.user.id, clean_text(request.form.get("product_id"), "Product ID", 1, 36), request.form.get("target_price"))
    flash("Price alert saved. Use Check prices in the dashboard to demonstrate tracking.", "success")
    return redirect(local_return_path(request.form.get("return_to"), "/dashboard/alerts"))


@web.post("/actions/alerts/<item_id>/cancel")
@login_required
def cancel_alert(item_id):
    owned_record(PriceAlert, item_id, g.user.id).status = "cancelled"
    db.session.commit()
    flash("Price alert cancelled.", "success")
    return redirect("/dashboard/alerts")


@web.post("/actions/history/clear")
@login_required
def clear_history():
    db.session.execute(delete(SearchHistory).where(SearchHistory.user_id == g.user.id))
    db.session.commit()
    flash("Search history cleared.", "success")
    return redirect("/dashboard/history")


@web.post("/actions/notifications/<item_id>/read")
@login_required
def read_notification(item_id):
    owned_record(Notification, item_id, g.user.id).is_read = True
    db.session.commit()
    return redirect("/dashboard")


@web.post("/actions/tracking/check")
@login_required
def check_prices():
    result = run_price_tracker(g.user.id)
    flash(result["message"], "success")
    return redirect("/dashboard")


@web.get("/features")
@web.get("/how-it-works")
@web.get("/pricing")
@web.get("/about")
@web.get("/privacy")
@web.get("/terms")
@web.get("/contact")
def info():
    return render_template("info.html")


@web.get("/api/auth/google")
def google_login():
    if not current_app.extensions.get("google_oauth"):
        flash("Google sign-in is not configured. Register or sign in with email instead.", "info")
        return redirect("/login")
    return current_app.extensions["google_oauth"].authorize_redirect(current_app.config["GOOGLE_CALLBACK_URL"])


@web.get("/api/auth/google/callback")
def google_callback():
    google = current_app.extensions.get("google_oauth")
    if not google:
        raise BadRequest("Google login is not configured.")
    try:
        token = google.authorize_access_token()
        info = token.get("userinfo", {})
        if not info.get("email_verified") or not info.get("sub"):
            raise Unauthorized("Google must provide a verified email address.")
        from pricewise.utils import valid_email
        email = valid_email(info.get("email"))
        google_id = str(info["sub"])
        user = db.session.scalar(select(User).where(User.google_id == google_id))
        if user is None:
            existing = db.session.scalar(select(User).where(User.email == email))
            if existing:
                raise BadRequest("This email already has a PriceWise account. Sign in with its password.")
            user = User(name=clean_text(info.get("name") or email.split("@")[0], "Name", 1, 100), email=email, google_id=google_id)
            db.session.add(user)
            db.session.commit()
        establish_session(user)
        return redirect("/dashboard")
    except (BadRequest, Unauthorized):
        raise
    except Exception:
        current_app.logger.warning("Google sign-in could not be completed.")
        flash("Google sign-in failed. Try again or use email and password.", "error")
        return redirect("/login")
