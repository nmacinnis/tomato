// D&D rules math the character page shows. Every function here is pure: it
// takes what it needs as arguments and never reads page globals or the DOM, so
// tests/js can check it. Keep rules math here, not in render functions.
// Loaded as a classic script in the page; tests/js/load.js loads it in Node.

function abilityMod(score) {
  return Math.floor((score - 10) / 2);
}

function signed(n) {
  return n >= 0 ? `+${n}` : `${n}`;
}

// An ability score's modifier, signed for display: 14 → "+2", 8 → "-1".
function modifier(score) {
  return signed(abilityMod(score));
}

function profBonus(level) {
  return Math.floor((level - 1) / 4) + 2;
}

// ── Armor Class ─────────────────────────────────────────────────────────────

// AC as the parts that add up to it: one base, then every other bonus.
// The base is equipped armor, else an active ability that sets base AC (Mage
// Armor), else 10 + DEX. `acAbilities` are abilities whose ac_bonus always
// applies; `flatBonus` is the Character's misc bonus.
function armorClassParts({ items, baseAcAbility, acAbilities, dex, flatBonus }) {
  const equipped = items.filter((i) => i.equipped);
  const armor = equipped.find((i) => i.sets_base_ac);
  const parts = [];
  if (armor)
    parts.push({
      value: armor.ac_bonus,
      label: armor.name,
      type: "item",
      id: armor.id,
    });
  else if (baseAcAbility)
    parts.push({
      value: baseAcAbility.ac_bonus,
      label: baseAcAbility.name,
      type: "ability",
      id: baseAcAbility.id,
    });
  else parts.push({ value: 10 + abilityMod(dex), label: "unarmored", type: null });
  equipped
    .filter((i) => !i.sets_base_ac && i.ac_bonus)
    .forEach((i) =>
      parts.push({ value: i.ac_bonus, label: i.name, type: "item", id: i.id })
    );
  acAbilities.forEach((a) =>
    parts.push({ value: a.ac_bonus, label: a.name, type: "ability", id: a.id })
  );
  if (flatBonus) parts.push({ value: flatBonus, label: "misc", type: null });
  return parts;
}

function armorClass(parts) {
  return parts.reduce((sum, p) => sum + p.value, 0);
}

// ── Attacks, saves, checks ──────────────────────────────────────────────────

// A weapon attack: finesse weapons use the better of STR and DEX, other melee
// weapons STR, ranged weapons DEX. A magic bonus adds to both rolls.
function weaponAttack(weapon, { str, dex, prof }) {
  const strMod = abilityMod(str);
  const dexMod = abilityMod(dex);
  const mod = weapon.finesse
    ? Math.max(strMod, dexMod)
    : weapon.is_melee
      ? strMod
      : dexMod;
  const magic = weapon.magic_bonus || 0;
  return { toHit: mod + prof + magic, damageBonus: mod + magic };
}

// `bonus` is what items and abilities add to every saving throw.
function savingThrow(score, proficient, prof, bonus = 0) {
  return abilityMod(score) + (proficient ? prof : 0) + bonus;
}

function skillCheck(score, proficient, prof) {
  return abilityMod(score) + (proficient ? prof : 0);
}

function passivePerception(wis, proficient, prof) {
  return 10 + skillCheck(wis, proficient, prof);
}

// Battle Master maneuvers: 8 + proficiency + STR or DEX, whichever is higher.
function maneuverSaveDc(str, dex, prof) {
  return 8 + prof + Math.max(abilityMod(str), abilityMod(dex));
}

// `bonus` is e.g. Innate Sorcery's +1 while it's active.
function spellSaveDc(castingScore, prof, bonus = 0) {
  return 8 + prof + abilityMod(castingScore) + bonus;
}

function spellAttackBonus(castingScore, prof) {
  return prof + abilityMod(castingScore);
}

// ── Death saves ─────────────────────────────────────────────────────────────

// Chance of surviving from `successes` and `failures` death saves: a 20
// revives, a 1 counts as two failures, `saveBonus` lowers the roll needed
// (10, never below 2), and advantage rolls twice and keeps the higher.
function deathSurvival(successes, failures, saveBonus, hasAdvantage) {
  const threshold = Math.min(20, Math.max(2, 10 - saveBonus));
  const failBase = (threshold - 1) / 20;
  let p20, pS, pF, pF2;
  if (hasAdvantage) {
    p20 = 1 - Math.pow(19 / 20, 2);
    pS = Math.pow(19 / 20, 2) - Math.pow(failBase, 2);
    pF2 = Math.pow(1 / 20, 2);
    pF = Math.pow(failBase, 2) - pF2;
  } else {
    p20 = 1 / 20;
    pS = (19 - threshold + 1) / 20;
    pF2 = 1 / 20;
    pF = (threshold - 2) / 20;
  }
  const memo = {};
  function P(sv, fl) {
    if (sv >= 3) return 1;
    if (fl >= 3) return 0;
    const key = sv * 4 + fl;
    if (key in memo) return memo[key];
    return (memo[key] =
      p20 + pS * P(sv + 1, fl) + pF * P(sv, fl + 1) + pF2 * P(sv, fl + 2));
  }
  return P(successes, failures);
}

// ── Spell dice ──────────────────────────────────────────────────────────────

// A spell's `dice` (spells.py, JSON [[dice, label], ...]) as sets of
// {count, die, label}. A cantrip with `cantripScaling` multiplies its dice at
// character levels 5, 11 and 17. Bad JSON or dice give no sets.
function spellDiceSets(diceJson, cantripScaling, level) {
  let sets;
  try {
    sets = JSON.parse(diceJson || "[]");
  } catch {
    return [];
  }
  const tier = cantripScaling
    ? 1 + [5, 11, 17].filter((l) => (level || 1) >= l).length
    : 1;
  return sets
    .map(([dice, label]) => {
      const m = /^(\d+)(d\d+)$/.exec(dice);
      return m ? { count: Number(m[1]) * tier, die: m[2], label } : null;
    })
    .filter(Boolean);
}
