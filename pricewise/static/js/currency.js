/* Keep retailer amounts intact so switching countries never compounds conversions. */
(() => {
  const strip = document.getElementById("currency-strip");
  if (!strip) return;
  const selector = document.getElementById("display-country");
  const status = document.getElementById("currency-status");
  const credit = document.getElementById("rate-credit");
  const budget = document.getElementById("max-price");
  const budgetCode = document.getElementById("budget-currency");
  const prices = Array.from(document.querySelectorAll("[data-source-currency]"), (element) => ({
    element, code: element.dataset.sourceCurrency, amount: Number(element.dataset.amount),
    original: element.textContent
  }));
  const sources = new Set(prices.map((item) => item.code).filter((code) => ["USD", "GBP"].includes(code)));
  if (!sources.size) sources.add("USD");
  const preference = "pricewise.country";
  try {
    selector.value = localStorage.getItem(preference) || "";
    if (selector.selectedIndex < 0) selector.value = "";
  } catch (_) { /* Preferences are optional in private browsing. */ }
  strip.hidden = false;

  let activeCurrency = "USD";
  function syncBudget() {
    // A filter already applied in a shared link keeps its original unit until cleared.
    if (budget && budgetCode && !budget.value) {
      budgetCode.value = activeCurrency;
      document.getElementById("budget-label").textContent = "(" + activeCurrency + ")";
    }
  }
  if (budget) budget.addEventListener("input", syncBudget);

  function render(currency, factors, digits = 2) {
    const format = new Intl.NumberFormat(undefined, {style: "currency", currency, currencyDisplay: "code",
      minimumFractionDigits: digits, maximumFractionDigits: digits});
    for (const {element, code, amount, original} of prices) {
      element.textContent = original;
      if (code === currency || !factors[code]) continue;
      const source = document.createElement("small");
      source.className = "original-amount";
      source.textContent = original + " " + code;
      element.replaceChildren(format.format(amount * factors[code]), " ", source);
    }
    document.querySelectorAll(".price-chart").forEach((chart) => {
      const code = chart.dataset.currency;
      drawPriceHistory(chart, factors[code] ? currency : code, factors[code] || 1, factors[code] ? digits : 2);
    });
    activeCurrency = currency;
    syncBudget();
  }

  let latest = 0;
  async function update() {
    const requestId = ++latest;
    const params = new URLSearchParams({from: [...sources].join(",")});
    if (selector.value) params.set("country", selector.value);
    else params.set("zone", Intl.DateTimeFormat().resolvedOptions().timeZone || "");
    status.textContent = "Checking currency…";
    try {
      const response = await fetch("/api/display-currency?" + params);
      if (!response.ok) throw new Error("Currency lookup unavailable");
      const {name, currency, factors, date, digits} = await response.json();
      if (requestId !== latest) return;
      if (!selector.value) selector.options[0].textContent = "Automatic · " + name + " (" + currency + ")";
      if ([...sources].some((code) => !factors[code])) throw new Error("Missing conversion");
      const converted = [...sources].some((code) => code !== currency);
      render(currency, factors, digits);
      credit.hidden = !converted;
      status.textContent = converted
        ? currency + " estimates at " + date + " rates. Retailers charge the original amount."
        : "Prices shown in " + currency + ".";
    } catch (_) {
      if (requestId !== latest) return;
      render("USD", {});
      credit.hidden = true;
      status.textContent = "Conversion unavailable. Showing original retailer prices.";
    }
  }
  selector.addEventListener("change", () => {
    try {
      if (selector.value) localStorage.setItem(preference, selector.value);
      else localStorage.removeItem(preference);
    } catch (_) { /* The selection still works for this page. */ }
    update();
  });
  update();
})();
