/* Progressive enhancements. Core navigation, search and forms also work without JS. */
"use strict";

document.querySelectorAll(".flash-dismiss").forEach((button) => {
  button.addEventListener("click", () => button.closest(".flash").remove());
});

const menuButton = document.querySelector(".mobile-menu-button");
if (menuButton) {
  menuButton.addEventListener("click", () => {
    const menu = document.getElementById("mobile-nav");
    menu.hidden = !menu.hidden;
    menuButton.setAttribute("aria-expanded", String(!menu.hidden));
  });
}

document.querySelectorAll(".password-toggle").forEach((button) => {
  button.addEventListener("click", () => {
    const input = button.parentElement.querySelector("input");
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    button.setAttribute("aria-pressed", String(show));
    button.setAttribute("aria-label", show ? "Hide password" : "Show password");
  });
});

document.querySelectorAll("img[data-fallback]").forEach((image) => {
  const fallback = () => {
    if (image.dataset.fallback) {
      image.src = image.dataset.fallback;
      delete image.dataset.fallback;
    }
  };
  image.addEventListener("error", fallback);
  if (image.complete && image.naturalWidth === 0) fallback();
});

function svgElement(tag, attributes = {}, text = null) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, value));
  if (text !== null) node.textContent = text;
  return node;
}

function drawPriceHistory(container, currency, factor = 1, digits = 2) {
  container.replaceChildren();
  try {
    const points = JSON.parse(container.dataset.history).filter((point) => Number.isFinite(Number(point.price)))
      .map((point) => ({...point, price: Number(point.price) * factor}));
    if (points.length < 2) return;
    const width = 680, height = 190, left = 130, top = 14, bottom = 32;
    const values = points.map((point) => Number(point.price));
    const low = Math.min(...values), high = Math.max(...values);
    const padding = Math.max((high - low) * 0.15, high * 0.01, 0.5);
    const min = low - padding, max = high + padding;
    const money = new Intl.NumberFormat(undefined, {style: "currency", currency,
      minimumFractionDigits: digits, maximumFractionDigits: digits});
    const x = (index) => left + index * (width - left - 20) / (points.length - 1);
    const y = (value) => top + (max - value) * (height - top - bottom) / (max - min);
    const svg = svgElement("svg", {viewBox: `0 0 ${width} ${height}`, "aria-hidden": "true", class: "history-svg"});
    for (let row = 0; row < 4; row++) {
      const value = min + row * (max - min) / 3;
      svg.append(svgElement("line", {x1: left, x2: width - 20, y1: y(value), y2: y(value), stroke: "#eef0f5"}));
      svg.append(svgElement("text", {x: left - 10, y: y(value) + 4, "text-anchor": "end", fill: "#6b7280", "font-size": 11}, money.format(value)));
    }
    svg.append(svgElement("polyline", {points: values.map((value, index) => `${x(index)},${y(value)}`).join(" "), fill: "none", stroke: "#3730a3", "stroke-width": 2.5, "stroke-linejoin": "round"}));
    points.forEach((point, index) => {
      const dot = svgElement("circle", {cx: x(index), cy: y(Number(point.price)), r: 3.5, fill: "#3730a3"});
      dot.append(svgElement("title", {}, `${(point.recordedAt || "").slice(0, 10)}: ${money.format(Number(point.price))}`));
      svg.append(dot);
      if (index === 0 || index === points.length - 1 || (points.length < 10 && index % 2 === 0)) {
        svg.append(svgElement("text", {x: x(index), y: height - 8, "text-anchor": "middle", fill: "#6b7280", "font-size": 11}, (point.recordedAt || "").slice(5, 10)));
      }
    });
    container.append(svg);
  } catch (_) {
    container.textContent = "The chart is unavailable. Open the price history data below.";
  }
}

document.querySelectorAll(".price-chart").forEach((container) => {
  drawPriceHistory(container, container.dataset.currency || "USD");
});

const voiceButton = document.querySelector(".voice-search");
if (voiceButton) {
  voiceButton.addEventListener("click", () => {
    const status = document.getElementById("voice-status");
    const announce = (message) => { if (status) status.textContent = message; };
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) {
      announce("Voice search is unavailable in this browser. Type your product above.");
      return;
    }
    const recognition = new Recognition();
    recognition.lang = "en-US";
    recognition.interimResults = false;
    recognition.onstart = () => announce("Listening… say a product name.");
    recognition.onerror = () => announce("Voice search could not start. Check microphone permission or type your search.");
    recognition.onresult = (event) => {
      const input = voiceButton.closest("form").querySelector("input[type=search]");
      input.value = event.results[0][0].transcript.slice(0, 200);
      announce("Search captured. Press Search to continue.");
      input.focus();
    };
    try { recognition.start(); } catch (_) { announce("Voice search is unavailable. Please type your search."); }
  });
}

document.querySelectorAll("form[method=post]").forEach((form) => {
  form.addEventListener("submit", () => {
    if (form.checkValidity()) {
      const button = form.querySelector("button[type=submit]");
      if (button) { button.disabled = true; button.setAttribute("aria-busy", "true"); }
    }
  });
});

const targetPrice = document.getElementById("target-price");
const targetError = document.getElementById("target-price-error");
if (targetPrice && targetError) {
  function showPriceError() {
    const validity = targetPrice.validity;
    let message = "";
    if (validity.badInput || validity.valueMissing) {
      message = "Enter a target price, for example 99.00.";
    } else if (validity.rangeUnderflow) {
      message = "Enter a price of at least 0.01.";
    } else if (validity.rangeOverflow) {
      message = "Enter a price of 10,000,000 or less.";
    } else if (validity.stepMismatch) {
      message = "Use at most two decimal places, for example 99.95.";
    }
    targetError.textContent = message;
    targetPrice.setAttribute("aria-invalid", String(!validity.valid));
  }

  targetPrice.addEventListener("invalid", (event) => {
    event.preventDefault();
    showPriceError();
    targetPrice.focus();
  });
  targetPrice.addEventListener("input", () => {
    if (targetError.textContent) showPriceError();
  });
}
