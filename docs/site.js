"use strict";

// No requests or storage. The walkthrough uses only the two sample strings below.
const $ = (selector) => document.querySelector(selector);
const svgNS = "http://www.w3.org/2000/svg";
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

// Each family of paths twists around the same three anchors. Generate once so
// the browser can retain the vector drawing when the viewport changes.
function drawRibbons() {
  const paths = document.createDocumentFragment();
  for (let i = 0; i <= 60; i++) {
    const t = i / 30 - 1;
    const bend = Math.sin(Math.PI * t);
    const edge = 170 + 107 * t;
    const a = 170 + 38 * bend;
    const b = 170 - 34 * bend;
    const line = document.createElementNS(svgNS, "path");
    const d = [
      "M 0", edge - 13,
      "C 172", 20 - 114 * t, 209, 266 + 56 * t, 360, a,
      "C 498", 45 + 110 * t, 580, 284 - 150 * t, 720, 170 + 14 * bend,
      "C 859", 49 + 152 * t, 926, 302 - 127 * t, 1080, b,
      "C 1242", 64 - 113 * t, 1306, 285 + 107 * t, 1440, 337 - edge,
    ];
    line.setAttribute("d", d.map(n => typeof n === "number" ? n.toFixed(1) : n).join(" "));
    line.setAttribute("stroke-opacity", (0.20 + 0.22 * Math.abs(t)).toFixed(2));
    line.setAttribute("stroke-width", i % 6 === 0 ? "1.2" : ".78");
    paths.append(line);
  }
  $("#ribbons").replaceChildren(paths);
}

function setupNav() {
  const menu = $(".menu");
  const nav = $("nav");
  const links = [...nav.querySelectorAll("a")];
  const sections = links.map(link => $(link.hash));
  function toggle(open) {
    menu.setAttribute("aria-expanded", String(open));
    nav.classList.toggle("open", open);
  }
  menu.hidden = false;
  menu.addEventListener("click", () => {
    const open = !nav.classList.contains("open");
    toggle(open);
    if (open) links[0].focus({preventScroll: true});
  });
  document.addEventListener("click", event => {
    if (!menu.contains(event.target)) toggle(false);
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && nav.classList.contains("open")) {
      toggle(false);
      menu.focus();
    }
  });
  document.addEventListener("focusin", event => {
    if (!event.target.closest("header")) toggle(false);
  });
  const update = () => {
    const anchor = window.innerHeight * 0.32;
    let active = 0;
    sections.forEach((section, index) => {
      if (section.getBoundingClientRect().top <= anchor) active = index;
    });
    if (window.scrollY + window.innerHeight >= document.body.offsetHeight - 3) {
      active = sections.length - 1;
    }
    links.forEach((link, i) => {
      if (i === active) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
  };
  update();
  window.addEventListener("scroll", update, {passive: true});
  window.addEventListener("resize", update);
}

function setupDemo() {
  const claude = {name: "Claude Code", src: "claude.svg",
    sample: "The settings screen is ready for review. All 12 tests pass."};
  const codex = {name: "Codex", src: "codex.svg",
    sample: "The layout now fits narrow screens. The mobile tests pass."};
  let from = claude;
  let to = codex;
  let step = 0;
  const next = $("#demo-next");
  const reverse = $("#reverse");
  const card = $(".note");
  const stages = [...document.querySelectorAll(".stages li")];
  function show() {
    const states = [
      ["Draft note", "send_note", from.sample, "Send sample note"],
      ["Next prompt", "1 unread", to.name + " sees a count of 1 and sequence 1. The note is still closed.", "Open inbox"],
      [to.name + " inbox", "inbox", from.sample, "Confirm receipt"],
      ["Received", "outbox", from.name + " can see the receipt. No reply or action was triggered.", "Replay"],
    ];
    const [label, operation, text, button] = states[step];
    $("#from-img").src = from.src;
    $("#to-img").src = to.src;
    $("#from-name").textContent = from.name;
    $("#to-name").textContent = to.name;
    $("#demo-label").textContent = label;
    $("#demo-op").textContent = operation;
    $("#demo-text").textContent = text;
    card.dataset.state = step;
    next.querySelector("span").textContent = button;
    next.querySelector("use").setAttribute("href", step === 3 ? "#replay" : "#arrow");
    reverse.hidden = step === 1 || step === 2;
    stages.forEach((el,i) => el.classList.toggle("active", i === Math.min(2, step)));
    if (!reducedMotion.matches && card.animate) {
      card.animate([{transform: "translateY(4px)",opacity: 0.58},{transform: "none",opacity: 1}],
        {duration: 310, easing: "ease-out"});
    }
  }
  next.hidden = reverse.hidden = false;
  next.addEventListener("click", () => {step = (step + 1) % 4; show()});
  reverse.addEventListener("click", () => {
    [from,to] = [to,from];
    step = 0;
    show();
  });
}

function setupCommands() {
  const option = $("#notices");
  const install = $("#install-code");
  const base = install.textContent;
  const refresh = () => {
    install.textContent = option.checked ? base.replace("install.py", "install.py --notices") : base;
    $(".notice-hint").hidden = !option.checked;
  };
  $(".switch").hidden = false;
  option.addEventListener("change", refresh);
  refresh();

  const feedback = $("#feedback");
  let feedbackTimer;
  function toast(text) {
    clearTimeout(feedbackTimer);
    feedback.textContent = text;
    feedbackTimer = setTimeout(() => {feedback.textContent = ""}, 2700);
  }
  document.querySelectorAll(".terminal").forEach(box => {
    const code = box.querySelector("code");
    const label = box.querySelector("span")?.textContent ||
      box.closest("article")?.querySelector("h3")?.textContent || "stop commands";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "copy";
    button.setAttribute("aria-label", "Copy " + label);
    button.title = "Copy";
    const icon = document.createElementNS(svgNS, "svg");
    const use = document.createElementNS(svgNS, "use");
    icon.setAttribute("aria-hidden", "true");
    use.setAttribute("href", "#copy");
    icon.append(use);
    button.append(icon);
    box.append(button);
    let timer;
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(code.textContent);
        button.classList.add("copied");
        use.setAttribute("href", "#check");
        toast("Copied to clipboard");
        clearTimeout(timer);
        timer = setTimeout(() => {
          button.classList.remove("copied");
          use.setAttribute("href", "#copy");
        }, 1800);
      } catch {
        const range = document.createRange();
        range.selectNodeContents(code);
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        toast("Text selected. Use your device’s Copy command.");
      }
    });
  });
}

drawRibbons();
setupNav();
setupDemo();
setupCommands();
