// Shared mutable state (accessible as globals across all character-*.js files)
let char = null;
let currentItems = [];
let superiorityDie = null;
let secondWind = null;
let sorceryPoints = null;
let innateSorcery = null;
let spellSlotsL1 = null;
let spellSlotsL2 = null;
// Map of spell slot level (1-9) → ability object, populated by loadAbilities
const spellSlots = {};
let currentAbilities = [];
let abilityAcBonus = 0;
let abilityAcBreakdown = [];
let abilityBaseAcAbility = null; // active ability that sets base AC (e.g. Mage Armor)
let itemSaveParts = [];
let abilitySaveParts = [];

// ── Toast ───────────────────────────────────────────────────────────────────

function showToast(msg, type = "error") {
  const toast = document.createElement("div");
  toast.className = `toast toast-${type}`;
  toast.textContent = msg;
  document.body.appendChild(toast);
  setTimeout(() => toast.remove(), 3000);
}

// ── Fetch helper ────────────────────────────────────────────────────────────
// Auto-stringifies object bodies, sets Content-Type, shows toast on failure.
// Returns the Response on success, or null on failure.

async function apiFetch(url, opts = {}, errorMsg = "Request failed.") {
  const init = { ...opts };
  if (init.body !== undefined && typeof init.body !== "string") {
    init.body = JSON.stringify(init.body);
    init.headers = { "Content-Type": "application/json", ...(init.headers || {}) };
  }
  const res = await fetch(url, init);
  if (!res.ok) {
    showToast(errorMsg);
    return null;
  }
  return res;
}

// ── Sheet-owned fields ──────────────────────────────────────────────────────

// Does the Sheet own this Character field? Seeding overwrites it, so the API refuses it.
function sheetOwns(field) {
  return (char.sheet_fields || []).includes(field);
}

// What the table may change on an ability or item the Sheet describes: its Play
// state, plus flavor, which is the UI's own. The API refuses the rest.
const SHEET_ROW_EDITABLE = new Set(["uses_remaining", "active", "quantity", "equipped", "flavor"]);

// Editing a row the Sheet describes: hide and disable every field the table
// can't change. Disabled fields are left out of the form's data.
function lockSheetFields(form, row) {
  const locked = !!row && !row.player_added;
  for (const el of form.elements) {
    if (!el.name || el.type === "hidden") continue;
    const lock = locked && !SHEET_ROW_EDITABLE.has(el.name);
    el.disabled = lock;
    const label = el.closest("label");
    if (label) label.hidden = lock;
  }
  form.querySelector(".sheet-row-note").hidden = !locked;
  return locked;
}

// ── Character patch ─────────────────────────────────────────────────────────

async function patchChar(fields) {
  const res = await apiFetch(
    `/api/characters/${CHARACTER_ID}`,
    { method: "PUT", body: fields },
    "Failed to save — check your connection."
  );
  if (!res) return;
  Object.assign(char, fields);
}

// ── Alignment abbreviation ───────────────────────────────────────────────────

const ALIGNMENT_ABBR = {
  "lawful good": "LG",
  "neutral good": "NG",
  "chaotic good": "CG",
  "lawful neutral": "LN",
  "true neutral": "N",
  "chaotic neutral": "CN",
  "lawful evil": "LE",
  "neutral evil": "NE",
  "chaotic evil": "CE",
  unaligned: "U",
};

function abbreviateAlignment(a) {
  return ALIGNMENT_ABBR[a.toLowerCase().trim()] ?? a;
}

// ── Shared utilities ────────────────────────────────────────────────────────

function profBonus(level) {
  return Math.floor((level - 1) / 4) + 2;
}

// ── Dice SVG icons ──────────────────────────────────────────────────────────
// d4  — triangle
// d6  — rounded square
// d8  — symmetric diamond (octahedron front view)
// d10 — asymmetric kite   (equator sits at ~70% height)
// d12 — pentagon with an inner face
// d20 — hexagon with its front triangle

function dieSvg(type) {
  const base = `fill="none" xmlns="http://www.w3.org/2000/svg" width="18" height="20" aria-hidden="true"`;
  const thin = `stroke="currentColor" stroke-width="1" stroke-linejoin="round" stroke-linecap="round"`;
  const thick = `stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"`;
  if (type === "dot")
    return `<svg viewBox="0 0 16 16" ${base}><circle cx="8" cy="8" r="5.5" stroke="currentColor" stroke-width="1.5"/></svg>`;
  if (type === "d4")
    return `<svg viewBox="0 0 16 16" ${base}>
    <polygon points="8,1.5 15,14.5 1,14.5" ${thick}/>
    <line x1="8" y1="1.5" x2="8" y2="14.5" ${thin}/>
  </svg>`;
  if (type === "d6")
    return `<svg viewBox="0 0 16 16" ${base}>
    <rect x="1.5" y="1.5" width="13" height="13" rx="2.5" stroke="currentColor" stroke-width="1.5"/>
  </svg>`;
  if (type === "d8")
    return `<svg viewBox="0 0 16 18" ${base}>
    <polygon points="8,1 15,9 8,17 1,9" ${thick}/>
    <line x1="1" y1="9" x2="15" y2="9" ${thin}/>
    <line x1="8" y1="1" x2="8"  y2="17" ${thin}/>
  </svg>`;
  if (type === "d12")
    return `<svg viewBox="0 0 16 16" ${base}>
    <polygon points="8,1 14.7,5.9 12.1,13.8 3.9,13.8 1.3,5.9" ${thick}/>
    <polygon points="8,4.6 11.3,7 10,10.9 6,10.9 4.7,7" ${thin}/>
  </svg>`;
  if (type === "d20")
    return `<svg viewBox="0 0 16 18" ${base}>
    <polygon points="8,1 14.5,4.75 14.5,12.25 8,16 1.5,12.25 1.5,4.75" ${thick}/>
    <polygon points="8,4.5 12,11.5 4,11.5" ${thin}/>
  </svg>`;
  return `<svg viewBox="0 0 16 18" ${base}>
    <polygon points="8,1 15,13 8,17 1,13" ${thick}/>
    <line x1="1" y1="13" x2="15" y2="13" ${thin}/>
    <line x1="8" y1="1"  x2="8"  y2="17" ${thin}/>
  </svg>`;
}

// ── Spell dice badge ────────────────────────────────────────────────────────
// A spell's `dice` (spells.py, JSON [[dice, label], ...]) as one die icon per
// die, sets separated by a gap. A cantrip with `cantrip_scaling` multiplies its
// dice at character levels 5, 11 and 17. Each badge carries a full row and a
// compact one (one icon + count per set); fitDiceBadges picks between them.

function spellDiceSets(diceJson, cantripScaling, level) {
  let sets;
  try {
    sets = JSON.parse(diceJson || "[]");
  } catch {
    return [];
  }
  const tier = cantripScaling ? 1 + [5, 11, 17].filter((l) => (level || 1) >= l).length : 1;
  return sets
    .map(([dice, label]) => {
      const m = /^(\d+)(d\d+)$/.exec(dice);
      return m ? { count: Number(m[1]) * tier, die: m[2], label } : null;
    })
    .filter(Boolean);
}

function diceBadgeHtml(diceJson, cantripScaling, level) {
  const sets = spellDiceSets(diceJson, cantripScaling, level);
  if (!sets.length) return "";
  const title = escHtml(sets.map((s) => `${s.count}${s.die} ${s.label}`).join(" · "));
  const full = sets
    .map((s) => `<span class="dice-set">${dieSvg(s.die).repeat(s.count)}</span>`)
    .join("");
  const compact = sets
    .map((s) => `<span class="dice-set">${dieSvg(s.die)}<span class="dice-count">${s.count}</span></span>`)
    .join("");
  return `<span class="dice-badge" role="img" title="${title}" aria-label="${title}">` +
    `<span class="dice-full">${full}</span><span class="dice-compact">${compact}</span></span>`;
}

// Show each badge's full row unless it makes its line wrap (the line it sits on
// grows taller than with the compact row); then show the compact row.
function fitDiceBadge(badge) {
  const line = badge.parentElement;
  badge.classList.remove("compact");
  const fullHeight = line.offsetHeight;
  if (!fullHeight) return; // not laid out (hidden); the observer refits when shown
  badge.classList.add("compact");
  if (line.offsetHeight >= fullHeight) badge.classList.remove("compact");
}

const diceBadgeObserver =
  typeof ResizeObserver === "function"
    ? new ResizeObserver((entries) =>
        entries.forEach((e) => e.target.querySelectorAll(".dice-badge").forEach(fitDiceBadge))
      )
    : null;

// Fit every dice badge under `root`, and refit when its line changes size.
function fitDiceBadges(root) {
  diceBadgeObserver?.disconnect();
  root.querySelectorAll(".dice-badge").forEach((badge) => {
    fitDiceBadge(badge);
    diceBadgeObserver?.observe(badge.parentElement);
  });
}

// ── Rules text ──────────────────────────────────────────────────────────────
// A spell's Rules text (spells.py) → HTML. Escapes first, then renders the
// small markdown subset spells.py uses: blank-line paragraphs, "- " list
// items, **bold**.

function renderRulesText(md) {
  const inline = (s) => escHtml(s).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  return String(md)
    .split(/\n\s*\n/)
    .map((block) => {
      const lines = block.split("\n");
      if (lines.every((l) => l.startsWith("- "))) {
        return `<ul>${lines.map((l) => `<li>${inline(l.slice(2))}</li>`).join("")}</ul>`;
      }
      return `<p>${inline(block)}</p>`;
    })
    .join("");
}
