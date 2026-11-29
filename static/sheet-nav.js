// Mobile section jump bars: tap a button to jump instantly to that part of the sheet.
//   Main bar      — Top · Saves · Abilities · Skills · Items
//   Abilities row — Action · Spells · Bonus · Reaction · Free · Passive; shown only while
//                   Abilities is the main bar's highlighted button.
// The bars are shown only at ≤900px (style.css); this script is harmless on desktop.
(function () {
  const dock = document.querySelector(".sheet-nav-dock");
  if (!dock) return;

  const mainButtons = [...dock.querySelectorAll(".sheet-nav-main button")];
  const groupButtons = [...dock.querySelectorAll(".sheet-nav-abilities button")];
  const abilitiesButton = mainButtons.find(b => b.dataset.target === "abilities-panel");
  const abilitiesList = document.getElementById("abilities-list");

  // "top" means the page top; "spells" means the first spell card in the Abilities panel.
  function targetOf(btn) {
    const t = btn.dataset.target;
    if (t === "top") return null;
    if (t === "spells") return abilitiesList && abilitiesList.querySelector(".spell-card");
    return document.getElementById(t);
  }

  // A section counts as hidden if it, or anything around it, has the `hidden` attribute.
  const isHidden = el => !!el && !!el.closest("[hidden]");
  // An ability group is empty when its header is followed by another header or nothing.
  const isEmptyGroup = el =>
    el.classList.contains("ability-group-header") &&
    !(el.nextElementSibling && !el.nextElementSibling.classList.contains("ability-group-header"));

  function syncVisibility() {
    for (const btn of mainButtons) btn.hidden = isHidden(targetOf(btn));
    for (const btn of groupButtons) {
      const el = targetOf(btn);
      btn.hidden = !el || isEmptyGroup(el);
    }
  }

  dock.addEventListener("click", e => {
    const btn = e.target.closest("button[data-target]");
    if (!btn) return;
    const el = targetOf(btn);
    if (el) el.scrollIntoView({ behavior: "instant", block: "start" });
    else window.scrollTo({ top: 0, behavior: "instant" });
    btn.blur();
  });

  // The highlighted button is the one whose target is furthest down the page while still
  // having passed the top of the screen. Targets are compared by position, not button
  // order, since a character's only spell may sit in a later group (e.g. Shield in Reaction).
  const THRESHOLD = 80;
  function pickActive(buttons, fallback) {
    let active = fallback, best = -Infinity;
    for (const btn of buttons) {
      if (btn.hidden) continue;
      const el = targetOf(btn);
      const top = el ? el.getBoundingClientRect().top : -window.scrollY;
      if (top <= THRESHOLD && top > best) { best = top; active = btn; }
    }
    return active;
  }

  function syncActive() {
    const visibleMain = mainButtons.filter(b => !b.hidden);
    let main = pickActive(mainButtons, visibleMain[0]);
    // At the very bottom, the last section wins: it may be too short to reach the top.
    const atBottom =
      window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2;
    if (atBottom && visibleMain.length) main = visibleMain[visibleMain.length - 1];
    for (const btn of mainButtons) btn.classList.toggle("active", btn === main);

    const inAbilities = main === abilitiesButton;
    document.body.classList.toggle("in-abilities", inAbilities);
    const group = inAbilities ? pickActive(groupButtons, groupButtons.find(b => !b.hidden)) : null;
    for (const btn of groupButtons) btn.classList.toggle("active", btn === group);
  }

  let queued = false;
  function queueSync() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => {
      queued = false;
      syncVisibility();
      syncActive();
    });
  }
  window.addEventListener("scroll", queueSync, { passive: true });
  window.addEventListener("resize", queueSync);

  // Sections are shown or hidden, and the abilities list re-rendered, after load and edits.
  new MutationObserver(queueSync).observe(document.querySelector("main") || document.body, {
    attributes: true,
    attributeFilter: ["hidden"],
    childList: true,
    subtree: true,
  });

  // Hide the bars while typing, so the on-screen keyboard doesn't push them mid-screen.
  const isTextField = el =>
    el.matches?.("textarea, select, input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit])");
  document.addEventListener("focusin", e => {
    if (isTextField(e.target)) document.body.classList.add("typing");
  });
  document.addEventListener("focusout", () => {
    document.body.classList.remove("typing");
  });

  syncVisibility();
  syncActive();
})();
