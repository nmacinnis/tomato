// The rules math the character page shows (static/rules.js).
import assert from "node:assert/strict";
import test from "node:test";

import { load } from "./load.js";

const rules = load("rules.js");

const close = (actual, expected) =>
  assert.ok(Math.abs(actual - expected) < 1e-9, `${actual} ≉ ${expected}`);

test("ability modifiers round down", () => {
  const mods = [1, 8, 9, 10, 11, 15, 20, 30].map(rules.abilityMod);
  assert.deepEqual(mods, [-5, -1, -1, 0, 0, 2, 5, 10]);
  assert.deepEqual([14, 10, 8].map(rules.modifier), ["+2", "+0", "-1"]);
});

test("proficiency bonus rises every four levels", () => {
  const bonuses = [1, 4, 5, 8, 9, 12, 13, 16, 17, 20].map(rules.profBonus);
  assert.deepEqual(bonuses, [2, 2, 3, 3, 4, 4, 5, 5, 6, 6]);
});

// ── Armor Class ─────────────────────────────────────────────────────────────

const chainMail = {
  id: 1,
  name: "Chain Mail",
  equipped: 1,
  sets_base_ac: 1,
  ac_bonus: 16,
};
const shield = { id: 2, name: "Shield", equipped: 1, sets_base_ac: 0, ac_bonus: 2 };
const mageArmor = { id: 3, name: "Mage Armor", ac_bonus: 13 };
const defense = { id: 4, name: "Fighting Style: Defense", ac_bonus: 1 };

function ac({
  items = [],
  baseAcAbility = null,
  acAbilities = [],
  dex = 10,
  flatBonus = 0,
}) {
  const parts = rules.armorClassParts({
    items,
    baseAcAbility,
    acAbilities,
    dex,
    flatBonus,
  });
  return {
    parts: parts.map((p) => `${p.value} ${p.label}`),
    total: rules.armorClass(parts),
  };
}

test("unarmored AC is 10 + DEX", () => {
  assert.deepEqual(ac({ dex: 14 }), { parts: ["12 unarmored"], total: 12 });
  assert.deepEqual(ac({ dex: 8 }), { parts: ["9 unarmored"], total: 9 });
});

test("armor replaces the base, and beats an ability that sets base AC", () => {
  assert.deepEqual(ac({ items: [chainMail], baseAcAbility: mageArmor, dex: 16 }), {
    parts: ["16 Chain Mail"],
    total: 16,
  });
});

test("an active ability that sets base AC replaces 10 + DEX", () => {
  assert.deepEqual(ac({ baseAcAbility: mageArmor, dex: 16 }), {
    parts: ["13 Mage Armor"],
    total: 13,
  });
});

test("other bonuses add on top of the base", () => {
  assert.deepEqual(
    ac({ items: [chainMail, shield], acAbilities: [defense], flatBonus: 1 }),
    {
      parts: ["16 Chain Mail", "2 Shield", "1 Fighting Style: Defense", "1 misc"],
      total: 20,
    }
  );
});

test("only equipped items count, and items without an AC bonus aren't listed", () => {
  const rope = { id: 5, name: "Rope", equipped: 1, ac_bonus: 0 };
  const unequipped = [
    { ...chainMail, equipped: 0 },
    { ...shield, equipped: 0 },
  ];
  assert.deepEqual(ac({ items: [...unequipped, rope], dex: 12 }), {
    parts: ["11 unarmored"],
    total: 11,
  });
});

// ── Attacks, saves, checks ──────────────────────────────────────────────────

const STATS = { str: 8, dex: 16, prof: 2 };

test("finesse weapons use the better of STR and DEX", () => {
  assert.deepEqual(rules.weaponAttack({ finesse: 1, is_melee: 1 }, STATS), {
    toHit: 5,
    damageBonus: 3,
  });
  assert.deepEqual(
    rules.weaponAttack({ finesse: 1, is_melee: 1 }, { ...STATS, str: 18 }),
    {
      toHit: 6,
      damageBonus: 4,
    }
  );
});

test("other melee weapons use STR, ranged weapons DEX", () => {
  assert.deepEqual(rules.weaponAttack({ finesse: 0, is_melee: 1 }, STATS), {
    toHit: 1,
    damageBonus: -1,
  });
  assert.deepEqual(rules.weaponAttack({ finesse: 0, is_melee: 0 }, STATS), {
    toHit: 5,
    damageBonus: 3,
  });
});

test("a magic bonus adds to both attack and damage", () => {
  assert.deepEqual(rules.weaponAttack({ is_melee: 0, magic_bonus: 1 }, STATS), {
    toHit: 6,
    damageBonus: 4,
  });
  assert.deepEqual(rules.weaponAttack({ is_melee: 0, magic_bonus: null }, STATS), {
    toHit: 5,
    damageBonus: 3,
  });
});

test("saving throws add proficiency only when proficient, and item/ability bonuses always", () => {
  assert.equal(rules.savingThrow(14, false, 3), 2);
  assert.equal(rules.savingThrow(14, true, 3), 5);
  assert.equal(rules.savingThrow(14, false, 3, 1), 3);
  assert.equal(rules.savingThrow(8, true, 2, 1), 2);
});

test("skill checks and passive Perception", () => {
  assert.equal(rules.skillCheck(16, true, 2), 5);
  assert.equal(rules.skillCheck(16, false, 2), 3);
  assert.equal(rules.passivePerception(16, true, 2), 15);
  assert.equal(rules.passivePerception(10, false, 4), 10);
});

test("maneuver save DC is 8 + proficiency + the better of STR and DEX", () => {
  assert.equal(rules.maneuverSaveDc(16, 12, 4), 15);
  assert.equal(rules.maneuverSaveDc(8, 18, 4), 16);
});

test("spell save DC and spell attack bonus", () => {
  assert.equal(rules.spellSaveDc(19, 2), 14);
  assert.equal(rules.spellSaveDc(19, 2, 1), 15); // Innate Sorcery
  assert.equal(rules.spellAttackBonus(19, 2), 6);
  assert.equal(rules.signed(rules.spellAttackBonus(8, 2)), "+1");
});

// ── Death saves ─────────────────────────────────────────────────────────────

test("three successes or three failures settle it", () => {
  assert.equal(rules.deathSurvival(3, 0, 0, false), 1);
  assert.equal(rules.deathSurvival(0, 3, 0, false), 0);
});

test("the last roll: 10 or higher saves", () => {
  close(rules.deathSurvival(2, 2, 0, false), 11 / 20);
});

test("a natural 1 counts as two failures", () => {
  // 10–20 lives; 2–9 leaves (2, 2); a 1 dies outright.
  close(rules.deathSurvival(2, 1, 0, false), 11 / 20 + (8 / 20) * (11 / 20));
});

test("advantage keeps the higher of two rolls", () => {
  close(rules.deathSurvival(2, 2, 0, true), 1 - (9 / 20) ** 2);
});

test("a save bonus lowers the roll needed, but a 1 still fails", () => {
  close(rules.deathSurvival(2, 2, 5, false), 16 / 20);
  close(rules.deathSurvival(2, 2, 50, false), 19 / 20);
});

// ── Spell dice ──────────────────────────────────────────────────────────────

const FIRE_BOLT = JSON.stringify([["1d10", "fire"]]);

test("cantrip dice scale at character levels 5, 11 and 17", () => {
  const counts = [1, 4, 5, 10, 11, 16, 17, 20].map(
    (lvl) => rules.spellDiceSets(FIRE_BOLT, 1, lvl)[0].count
  );
  assert.deepEqual(counts, [1, 1, 2, 2, 3, 3, 4, 4]);
});

test("other spells' dice don't scale with level", () => {
  assert.deepEqual(rules.spellDiceSets(FIRE_BOLT, 0, 20), [
    { count: 1, die: "d10", label: "fire" },
  ]);
});

test("each set of dice is kept, and bad dice are dropped", () => {
  const dice = JSON.stringify([
    ["2d6", "fire"],
    ["d8", "bad"],
    ["1d4", "cold"],
  ]);
  assert.deepEqual(
    rules.spellDiceSets(dice, 0, 1).map((s) => `${s.count}${s.die} ${s.label}`),
    ["2d6 fire", "1d4 cold"]
  );
});

test("no dice, or unreadable dice, give no sets", () => {
  assert.deepEqual(rules.spellDiceSets("", 1, 5), []);
  assert.deepEqual(rules.spellDiceSets(null, 1, 5), []);
  assert.deepEqual(rules.spellDiceSets("not json", 1, 5), []);
});
