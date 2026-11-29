"""The HTTP API: what the table can read and change, through Flask's test client."""

import pytest

import characters
from characters import Sheet, seed_sheet

SHEET = Sheet(
    character={
        "name": "Testa",
        "class": "Wizard",
        "level": 3,
        "max_hp": 18,
        "con": 14,
        "hit_die": "d6",
        "spell_slots_1_max": 4,
    },
    abilities=(
        {"name": "Second Wind", "uses_max": 1, "recharge": "short"},
        {"name": "Arcane Recovery", "uses_max": 1, "recharge": "long"},
        {"name": "Mage Armor", "activatable": 1},
    ),
    items=({"name": "Staff", "weight": 4.0},),
    levels={4: {"abilities": [{"name": "Feat: Lucky", "uses_max": 3, "recharge": "long"}]}},
)


def register(monkeypatch, *sheets):
    """Make these the only Sheets the app knows about."""
    monkeypatch.setattr(characters, "sheets", lambda: {s.name: s for s in sheets})


@pytest.fixture
def cid(db, monkeypatch):
    """Testa, seeded from SHEET and known to the app."""
    register(monkeypatch, SHEET)
    seed_sheet(db, SHEET)
    return db.execute("SELECT id FROM characters WHERE name='Testa'").fetchone()[0]


def char(db, cid):
    return db.execute("SELECT * FROM characters WHERE id=?", (cid,)).fetchone()


def ability(db, cid, name):
    return db.execute("SELECT * FROM abilities WHERE character_id=? AND name=?", (cid, name)).fetchone()


def ability_id(db, cid, name):
    return ability(db, cid, name)["id"]


def mid_session(db, cid):
    """Hurt, spent, dying, with goodberries picked and Mage Armor up."""
    db.execute(
        """UPDATE characters
           SET hp=5, hit_dice_remaining=1, spell_slots_1_remaining=0,
               death_save_successes=2, death_save_failures=1, goodberries=3
           WHERE id=?""",
        (cid,),
    )
    db.execute("UPDATE abilities SET uses_remaining=0 WHERE uses_max IS NOT NULL")
    db.execute("UPDATE abilities SET active=1 WHERE name='Mage Armor'")
    db.commit()


# ── Pages ─────────────────────────────────────────────────────────────────────


def test_pages_render(client, cid):
    assert client.get("/").status_code == 200
    assert client.get(f"/character/{cid}").status_code == 200


def test_character_page_for_an_unknown_character_is_404(client, cid):
    assert client.get(f"/character/{cid + 1}").status_code == 404


# ── Characters ────────────────────────────────────────────────────────────────


def test_list_and_get_characters(client, cid):
    [listed] = client.get("/api/characters").get_json()
    got = client.get(f"/api/characters/{cid}").get_json()
    assert listed == got
    assert (got["name"], got["level"], got["max_hp"]) == ("Testa", 3, 18)


def test_get_an_unknown_character_is_404(client, cid):
    assert client.get(f"/api/characters/{cid + 1}").status_code == 404


def test_put_saves_play_state(client, db, cid):
    res = client.put(
        f"/api/characters/{cid}",
        json={"hp": 7, "temp_hp": 4, "coins_gp": 12, "notes": "owes the innkeeper", "spell_slots_1_remaining": 1},
    )

    assert res.status_code == 200
    c = char(db, cid)
    assert (c["hp"], c["temp_hp"], c["coins_gp"], c["notes"], c["spell_slots_1_remaining"]) == (
        7,
        4,
        12,
        "owes the innkeeper",
        1,
    )


def test_put_ignores_unknown_fields_and_needs_at_least_one_known_one(client, db, cid):
    assert client.put(f"/api/characters/{cid}", json={"id": 99, "favourite_colour": "red"}).status_code == 400
    assert client.put(f"/api/characters/{cid}", json={"hp": 3, "favourite_colour": "red"}).status_code == 200
    assert char(db, cid)["id"] == cid


# ── Rests ─────────────────────────────────────────────────────────────────────


def test_short_rest_restores_short_recharge_uses_and_clears_death_saves(client, db, cid):
    mid_session(db, cid)

    res = client.post(f"/api/characters/{cid}/rest", json={"type": "short"})

    assert res.get_json() == {"ok": True, "type": "short"}
    assert ability(db, cid, "Second Wind")["uses_remaining"] == 1
    assert ability(db, cid, "Arcane Recovery")["uses_remaining"] == 0
    c = char(db, cid)
    assert (c["death_save_successes"], c["death_save_failures"]) == (0, 0)
    # nothing else changes
    assert (c["hp"], c["hit_dice_remaining"], c["spell_slots_1_remaining"], c["goodberries"]) == (5, 1, 0, 3)
    assert ability(db, cid, "Mage Armor")["active"] == 1


def test_long_rest_restores_everything_and_ends_active_effects(client, db, cid):
    mid_session(db, cid)

    res = client.post(f"/api/characters/{cid}/rest", json={"type": "long"})

    assert res.get_json() == {"ok": True, "type": "long"}
    assert ability(db, cid, "Second Wind")["uses_remaining"] == 1
    assert ability(db, cid, "Arcane Recovery")["uses_remaining"] == 1
    assert ability(db, cid, "Mage Armor")["active"] == 0
    c = char(db, cid)
    assert (c["hp"], c["hit_dice_remaining"], c["spell_slots_1_remaining"]) == (18, 3, 4)
    assert (c["death_save_successes"], c["death_save_failures"], c["goodberries"]) == (0, 0, 0)


def test_long_rest_leaves_unlimited_abilities_without_uses(client, db, cid):
    client.post(f"/api/characters/{cid}/rest", json={"type": "long"})
    assert ability(db, cid, "Mage Armor")["uses_remaining"] is None


def test_rest_needs_a_short_or_long_type(client, cid):
    res = client.post(f"/api/characters/{cid}/rest", json={"type": "nap"})
    assert res.status_code == 400


# ── Abilities ─────────────────────────────────────────────────────────────────


def test_list_abilities_by_name(client, cid):
    names = [a["name"] for a in client.get(f"/api/characters/{cid}/abilities").get_json()]
    assert names == ["Arcane Recovery", "Mage Armor", "Second Wind"]


def test_a_new_ability_starts_with_all_its_uses(client, db, cid):
    res = client.post(
        f"/api/characters/{cid}/abilities",
        json={"name": "Bardic Inspiration", "type": "bonus_action", "uses_max": 3, "recharge": "long"},
    )

    assert res.status_code == 201
    a = db.execute("SELECT * FROM abilities WHERE id=?", (res.get_json()["id"],)).fetchone()
    assert (a["name"], a["character_id"], a["uses_max"], a["uses_remaining"]) == ("Bardic Inspiration", cid, 3, 3)


def test_put_ability_saves_uses_and_active(client, db, cid):
    aid = ability_id(db, cid, "Arcane Recovery")

    assert client.put(f"/api/abilities/{aid}", json={"uses_remaining": 0, "active": 1}).status_code == 200

    a = ability(db, cid, "Arcane Recovery")
    assert (a["uses_remaining"], a["active"]) == (0, 1)


@pytest.mark.parametrize(
    "body",
    [{"type": "ritual"}, {"recharge": "dawn"}, {"favourite_colour": "red"}],
    ids=["bad type", "bad recharge", "no known fields"],
)
def test_put_ability_rejects_bad_input(client, db, cid, body):
    aid = ability_id(db, cid, "Arcane Recovery")
    assert client.put(f"/api/abilities/{aid}", json=body).status_code == 400


def test_delete_a_player_added_ability(client, db, cid):
    aid = client.post(f"/api/characters/{cid}/abilities", json={"name": "Lucky Guess"}).get_json()["id"]

    assert client.delete(f"/api/abilities/{aid}").status_code == 200
    assert ability(db, cid, "Lucky Guess") is None


# ── Inventory ─────────────────────────────────────────────────────────────────


def test_add_change_and_delete_a_player_added_item(client, db, cid):
    res = client.post(f"/api/characters/{cid}/inventory", json={"name": "Rope", "quantity": 2, "weight": 10.0})
    assert res.status_code == 201
    iid = res.get_json()["id"]

    assert client.put(f"/api/inventory/{iid}", json={"quantity": 1, "equipped": 1}).status_code == 200
    items = {i["name"]: i for i in client.get(f"/api/characters/{cid}/inventory").get_json()}
    assert (items["Rope"]["quantity"], items["Rope"]["equipped"]) == (1, 1)
    assert "Staff" in items

    assert client.delete(f"/api/inventory/{iid}").status_code == 200
    assert [i["name"] for i in client.get(f"/api/characters/{cid}/inventory").get_json()] == ["Staff"]


def test_put_item_needs_at_least_one_known_field(client, db, cid):
    iid = db.execute("SELECT id FROM inventory WHERE character_id=?", (cid,)).fetchone()[0]
    assert client.put(f"/api/inventory/{iid}", json={"favourite_colour": "red"}).status_code == 400


# ── Level-up ──────────────────────────────────────────────────────────────────


def test_preview_level_up(client, db, cid):
    res = client.get(f"/api/characters/{cid}/level-up?hp_roll=4").get_json()

    assert res["available"] is True
    assert res["preview"]["abilities"]["gained"] == ["Feat: Lucky"]
    assert res["preview"]["hp_gain"] == 4 + 2
    assert char(db, cid)["level"] == 3  # a preview changes nothing


def test_preview_without_a_roll_leaves_hp_out(client, cid):
    preview = client.get(f"/api/characters/{cid}/level-up").get_json()["preview"]
    assert preview["hp_gain"] is None


def test_level_up(client, db, cid):
    res = client.post(f"/api/characters/{cid}/level-up", json={"hp_roll": 4})

    assert res.status_code == 200
    assert res.get_json()["hp_gain"] == 6
    c = char(db, cid)
    assert (c["level"], c["max_hp"]) == (4, 24)
    assert ability(db, cid, "Feat: Lucky")["uses_remaining"] == 3


def test_level_up_needs_an_hp_roll(client, db, cid):
    res = client.post(f"/api/characters/{cid}/level-up", json={})

    assert res.status_code == 400
    assert "Roll for hit points" in res.get_json()["error"]
    assert char(db, cid)["level"] == 3


def test_no_level_up_past_the_sheet(client, cid):
    client.post(f"/api/characters/{cid}/level-up", json={"hp_roll": 4})

    assert client.get(f"/api/characters/{cid}/level-up").get_json() == {"available": False, "preview": None}
    res = client.post(f"/api/characters/{cid}/level-up", json={"hp_roll": 4})
    assert res.status_code == 400
    assert "level 5" in res.get_json()["error"]


@pytest.mark.parametrize("method", ["get", "post"])
def test_level_up_for_an_unknown_character_is_404(client, cid, method):
    res = getattr(client, method)(f"/api/characters/{cid + 1}/level-up", json={"hp_roll": 4})
    assert res.status_code == 404


# ── Snapshots ─────────────────────────────────────────────────────────────────


def test_take_list_and_delete_snapshots(client, cid):
    res = client.post(f"/api/characters/{cid}/snapshots", json={"label": "  Before the dragon  "})
    assert res.status_code == 201
    sid = res.get_json()["id"]

    [snap] = client.get(f"/api/characters/{cid}/snapshots").get_json()
    assert (snap["id"], snap["label"], snap["level"], snap["automatic"]) == (sid, "Before the dragon", 3, 0)

    assert client.delete(f"/api/snapshots/{sid}").status_code == 200
    assert client.get(f"/api/characters/{cid}/snapshots").get_json() == []


def test_snapshot_labels_are_cut_to_80_characters(client, cid):
    client.post(f"/api/characters/{cid}/snapshots", json={"label": "x" * 200})
    [snap] = client.get(f"/api/characters/{cid}/snapshots").get_json()
    assert snap["label"] == "x" * 80


def test_snapshot_of_an_unknown_character_is_404(client, cid):
    assert client.post(f"/api/characters/{cid + 1}/snapshots", json={}).status_code == 404


def test_restore_a_snapshot(client, db, cid):
    sid = client.post(f"/api/characters/{cid}/snapshots", json={"label": "fresh"}).get_json()["id"]
    mid_session(db, cid)

    assert client.post(f"/api/snapshots/{sid}/restore").get_json() == {"ok": True}

    assert char(db, cid)["hp"] == 18
    labels = [s["label"] for s in client.get(f"/api/characters/{cid}/snapshots").get_json()]
    assert len(labels) == 2  # the restore took one first, so it can be undone


def test_restore_an_unknown_snapshot_is_404(client, cid):
    assert client.post("/api/snapshots/999/restore").status_code == 404


def test_restore_refused_by_the_sheet_is_400(client, db, cid, monkeypatch):
    client.post(f"/api/characters/{cid}/level-up", json={"hp_roll": 4})
    sid = client.post(f"/api/characters/{cid}/snapshots", json={}).get_json()["id"]
    register(monkeypatch, Sheet(character=SHEET.character, abilities=SHEET.abilities, items=SHEET.items))

    res = client.post(f"/api/snapshots/{sid}/restore")

    assert res.status_code == 400
    assert "level 4" in res.get_json()["error"]


# ── Theme ─────────────────────────────────────────────────────────────────────


def test_theme_starts_at_the_defaults(client, cid):
    theme = client.get(f"/api/characters/{cid}/theme").get_json()
    assert (theme["accent"], theme["bg"], theme["character_id"]) == ("#e94560", "#1a1a2e", cid)


def test_put_theme_changes_only_the_fields_given(client, cid):
    assert client.put(f"/api/characters/{cid}/theme", json={"accent": "#00FF7f"}).status_code == 200

    theme = client.get(f"/api/characters/{cid}/theme").get_json()
    assert (theme["accent"], theme["bg"]) == ("#00FF7f", "#1a1a2e")


@pytest.mark.parametrize("value", ["red", "#fff", "#12345g", "#1234567"])
def test_put_theme_rejects_anything_but_six_digit_hex(client, cid, value):
    res = client.put(f"/api/characters/{cid}/theme", json={"accent": value})
    assert res.status_code == 400
    assert "accent" in res.get_json()["error"]


@pytest.mark.parametrize("method", ["get", "put"])
def test_theme_for_an_unknown_character_is_404(client, cid, method):
    assert getattr(client, method)(f"/api/characters/{cid + 1}/theme", json={}).status_code == 404
