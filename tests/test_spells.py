"""Spells: a Sheet names a spell; its Rules text and card details come from spells.py."""

import json
import re
import sqlite3

import pytest

import database
from characters import seed, sheets
from spells import SPELLS


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE", str(tmp_path / "test.db"))
    database.init_db()
    c = sqlite3.connect(database.DATABASE)
    c.row_factory = sqlite3.Row
    yield c
    c.close()


CHARACTER = {"name": "Testa", "race": "Human", "class": "Wizard", "level": 3, "max_hp": 18}


def ability(conn, name):
    return conn.execute("SELECT * FROM abilities WHERE name=?", (name,)).fetchone()


def test_every_sheet_spell_is_in_the_spell_list():
    # Sheets validate every level on load, so this fails for an unknown spell in
    # the base Sheet or in any LEVELS block.
    named = [
        entry["spell"]
        for sheet in sheets().values()
        for entry in [*sheet.abilities, *(a for b in sheet.levels.values() for a in b.get("abilities", ()))]
        if "spell" in entry
    ]
    assert named, "expected the real Sheets to name some spells"
    assert set(named) <= SPELLS.keys()


def test_seeding_fills_rules_text_and_card_details_from_the_spell_list(conn):
    seed(
        conn,
        character=CHARACTER,
        abilities=[{"name": "Spell: Shield (1st)", "spell": "Shield", "type": "reaction", "description": "Summary"}],
    )

    a = ability(conn, "Spell: Shield (1st)")
    assert a["description"] == "Summary"
    assert a["rules_text"] == SPELLS["Shield"]["rules_text"]
    assert a["rules_source"] == "PHB 2024, p. 316 · SRD 5.2"
    assert (a["spell_range"], a["components"], a["duration"]) == ("Self", "V, S", "1 round")
    assert (a["concentration"], a["spell_level"]) == (0, 1)


def test_seeding_overwrites_drifted_spell_details(conn):
    entry = {"name": "Cantrip: Mage Hand", "spell": "Mage Hand", "type": "action"}
    seed(conn, character=CHARACTER, abilities=[entry])
    conn.execute("UPDATE abilities SET concentration=1, rules_text='old'")
    conn.commit()

    seed(conn, character=CHARACTER, abilities=[entry])

    a = ability(conn, "Cantrip: Mage Hand")
    assert (a["concentration"], a["rules_text"]) == (0, SPELLS["Mage Hand"]["rules_text"])


def test_sheet_may_override_spell_level_only():
    with pytest.raises(ValueError, match="come from spells.py"):
        sheets_with(
            {"name": "Spell: Shield (1st)", "spell": "Shield", "spell_range": "Self (homebrew)"},
        )
    _, abilities, _ = sheets_with({"name": "Goodberry", "spell": "Goodberry", "spell_level": None}).at(3)
    assert abilities[0]["spell_level"] is None
    assert abilities[0]["rules_text"] == SPELLS["Goodberry"]["rules_text"]


def test_unknown_spell_is_rejected():
    with pytest.raises(ValueError, match="isn't in spells.py"):
        sheets_with({"name": "Spell: Wish (9th)", "spell": "Wish"})


def test_non_spell_abilities_have_no_rules_text(conn):
    seed(conn, character=CHARACTER, abilities=[{"name": "Arcane Recovery", "description": "Regain slots."}])
    assert ability(conn, "Arcane Recovery")["rules_text"] == ""


@pytest.mark.parametrize("name", sorted(SPELLS))
def test_every_spell_has_rules_text_or_a_link_but_not_both(name):
    spell = SPELLS[name]
    assert bool(spell.get("rules_text")) != bool(spell.get("rules_url"))
    # Only SRD 5.2 wording (CC-BY-4.0) may be stored; everything else is linked to.
    assert bool(spell.get("rules_text")) == spell["rules_source"].endswith("· SRD 5.2")
    if "rules_url" in spell:
        assert spell["rules_url"].startswith("https://5e.tools/spells.html#")


def test_seeding_stores_a_link_for_non_srd_spells(conn):
    seed(conn, character=CHARACTER, abilities=[{"name": "Cantrip: Friends", "spell": "Friends", "type": "action"}])

    a = ability(conn, "Cantrip: Friends")
    assert (a["rules_text"], a["rules_url"]) == ("", "https://5e.tools/spells.html#friends_xphb")


@pytest.mark.parametrize("name", sorted(n for n, s in SPELLS.items() if "rules_text" in s))
def test_rules_text_uses_only_the_supported_markdown(name):
    # The UI (renderRulesText in static/character-utils.js) renders blank-line
    # paragraphs, blocks made only of "- " items, and **bold**. Nothing else.
    text = SPELLS[name]["rules_text"]
    assert "{@" not in text, "5e.tools markup left in"
    assert text.startswith("**Casting Time:** ")
    for block in text.split("\n\n"):
        assert block.strip(), "empty paragraph"
        lines = block.split("\n")
        if len(lines) > 1:
            assert all(line.startswith("- ") for line in lines), f"multi-line block that isn't a list: {block!r}"
        assert block.count("**") % 2 == 0, f"unbalanced bold: {block!r}"
        assert not re.search(r"(?<!\*)\*(?!\*)|_\w", block), f"unsupported emphasis: {block!r}"


# ── Dice ──────────────────────────────────────────────────────────────────────

# Checked by hand against each spell's 5e.tools page (2024 PHB where it's in it):
# the caster's dice for the main effect at base level. Spells not listed roll none.
EXPECTED_DICE = {
    "Arms of Hadar": [("2d6", "Necrotic")],
    "Catapult": [("3d8", "Bludgeoning")],
    "Dissonant Whispers": [("3d6", "Psychic")],
    "Guidance": [("1d4", "to the ability check")],
    "Hunger of Hadar": [("2d6", "Cold"), ("4d6", "Acid")],
    "Maximilian's Earthen Grasp": [("2d6", "Bludgeoning")],
    "Mind Sliver": [("1d6", "Psychic")],  # not the 1d4 the target loses off its save
    "Sorcerous Burst": [("1d8", "damage of a type you choose")],
    "Wither and Bloom": [("2d6", "Necrotic")],  # not the Hit Die an ally spends
}
SCALING_CANTRIPS = {"Mind Sliver", "Sorcerous Burst"}


def test_every_spell_has_its_hand_checked_dice():
    assert {n: s["dice"] for n, s in SPELLS.items() if "dice" in s} == EXPECTED_DICE
    assert {n for n, s in SPELLS.items() if s.get("cantrip_scaling")} == SCALING_CANTRIPS
    for name in SCALING_CANTRIPS:
        assert SPELLS[name]["spell_level"] == 0


@pytest.mark.parametrize("name", sorted(n for n, s in SPELLS.items() if "rules_text" in s))
def test_srd_spell_dice_match_its_rules_text(name):
    # Base-level paragraphs only: upcast and cantrip-upgrade dice don't count.
    text = SPELLS[name]["rules_text"]
    base = "\n\n".join(
        b for b in text.split("\n\n") if not b.startswith(("**Using a Higher-Level", "**Cantrip Upgrade"))
    )
    damage = re.findall(r"\b(\d+d\d+) (\w+) damage", base)
    dice = SPELLS[name].get("dice", [])
    for roll, kind in damage:
        assert (roll, kind) in dice or (roll, "damage of a type you choose") in dice, f"{roll} {kind} missing"
    for roll, _label in dice:
        assert re.search(rf"\b{roll}\b", base), f"{roll} isn't in the Rules text"


def test_seeding_stores_a_spells_dice(conn):
    seed(
        conn,
        character=CHARACTER,
        abilities=[
            {"name": "Psionic: Hunger of Hadar (3rd)", "spell": "Hunger of Hadar", "type": "action"},
            {"name": "Cantrip: Mind Sliver", "spell": "Mind Sliver", "type": "action"},
            {"name": "Spell: Shield (1st)", "spell": "Shield", "type": "reaction"},
        ],
    )

    hunger, sliver, shield = (
        ability(conn, n) for n in ("Psionic: Hunger of Hadar (3rd)", "Cantrip: Mind Sliver", "Spell: Shield (1st)")
    )
    assert json.loads(hunger["dice"]) == [["2d6", "Cold"], ["4d6", "Acid"]]
    assert (hunger["cantrip_scaling"], sliver["cantrip_scaling"]) == (0, 1)
    assert json.loads(sliver["dice"]) == [["1d6", "Psychic"]]
    assert (shield["dice"], shield["cantrip_scaling"]) == ("", 0)


def test_sheet_cant_set_a_spells_dice():
    with pytest.raises(ValueError, match="come from spells.py"):
        sheets_with({"name": "Cantrip: Mind Sliver", "spell": "Mind Sliver", "dice": "[]"})


# ── Save / attack ─────────────────────────────────────────────────────────────

# Checked by hand against each spell's 5e.tools page (2024 PHB where it's in it).
# Spells not listed force no save and make no attack roll.
EXPECTED_SAVES = {
    "Arms of Hadar": "Strength",
    "Calm Emotions": "Charisma",
    "Catapult": "Dexterity",
    "Charm Person": "Wisdom",
    "Counterspell": "Constitution",
    "Detect Thoughts": "Wisdom",  # only to probe deeper
    "Dissonant Whispers": "Wisdom",
    "Friends": "Wisdom",
    "Hunger of Hadar": "Dexterity",
    "Levitate": "Constitution",  # only an unwilling target
    "Maximilian's Earthen Grasp": "Strength",
    "Mind Sliver": "Intelligence",
    "Slow": "Wisdom",  # not the Dexterity saving throw penalty it gives
    "Wither and Bloom": "Constitution",
}
EXPECTED_ATTACKS = {"Sorcerous Burst": "Ranged"}


def test_every_spell_has_its_hand_checked_save_or_attack():
    assert {n: s["save"] for n, s in SPELLS.items() if "save" in s} == EXPECTED_SAVES
    assert {n: s["attack"] for n, s in SPELLS.items() if "attack" in s} == EXPECTED_ATTACKS
    assert not EXPECTED_SAVES.keys() & EXPECTED_ATTACKS.keys(), "a spell has a save or an attack, not both"


@pytest.mark.parametrize("name", sorted(n for n, s in SPELLS.items() if "rules_text" in s))
def test_srd_spell_save_or_attack_matches_its_rules_text(name):
    text = SPELLS[name]["rules_text"]
    # "makes a Wisdom saving throw", "succeed on a Constitution saving throw", …;
    # leaves out penalties like Slow's "-2 penalty to AC and Dexterity saving throws".
    forced = set(re.findall(r"(?:make|makes|succeed on|succeeds on) an? (\w+) saving throw", text))
    spell = SPELLS[name]
    assert forced == ({spell["save"]} if "save" in spell else set())
    attack = re.search(r"\b(ranged|melee) spell attack", text, re.IGNORECASE)
    assert (attack.group(1).title() if attack else None) == spell.get("attack")


def test_seeding_stores_a_spells_save_and_attack(conn):
    seed(
        conn,
        character=CHARACTER,
        abilities=[
            {"name": "Spell: Slow (3rd)", "spell": "Slow", "type": "action"},
            {"name": "Cantrip: Sorcerous Burst", "spell": "Sorcerous Burst", "type": "action"},
        ],
    )

    slow, burst = ability(conn, "Spell: Slow (3rd)"), ability(conn, "Cantrip: Sorcerous Burst")
    assert (slow["save"], slow["attack"]) == ("Wisdom", "")
    assert (burst["save"], burst["attack"]) == ("", "Ranged")


def sheets_with(*abilities):
    from characters import Sheet

    return Sheet(character=CHARACTER, abilities=tuple(abilities))
