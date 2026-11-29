import sqlite3

from flask import Flask, abort, jsonify, render_template, request

import snapshots
from characters import SHEET_ROW_FIELDS, SheetError, level_up, next_level_preview, seed_all, sheet_fields, sheet_for
from database import DATABASE, close_db, get_db, init_db

app = Flask(__name__)
app.teardown_appcontext(close_db)
init_db()

_seed_conn = sqlite3.connect(DATABASE)
try:
    seed_all(_seed_conn)
finally:
    _seed_conn.close()


# ── Pages ──────────────────────────────────────────────────────────────────────


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/character/<int:character_id>")
def character_page(character_id):
    db = get_db()
    if not db.execute("SELECT 1 FROM characters WHERE id=?", (character_id,)).fetchone():
        abort(404)
    return render_template("character.html", character_id=character_id)


# ── Characters ─────────────────────────────────────────────────────────────────


@app.route("/api/characters", methods=["GET"])
def list_characters():
    db = get_db()
    rows = db.execute("SELECT * FROM characters ORDER BY name").fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/characters/<int:cid>", methods=["GET"])
def get_character(cid):
    db = get_db()
    row = db.execute("SELECT * FROM characters WHERE id=?", (cid,)).fetchone()
    if not row:
        return jsonify({"error": "Not found"}), 404
    try:
        owned = sorted(sheet_fields(sheet_for(db, cid), row["level"]))
    except SheetError:
        owned = None  # reading is harmless; writes say what's wrong
    return jsonify({**dict(row), "sheet_fields": owned})


# Play state that only a Level-up (or restoring a Snapshot) changes (ADR 0001, 0002).
_LEVEL_UP_FIELDS = {"level", "max_hp"}


_CHAR_INT_RANGES = {
    "ac": (0, 30),
    "speed": (0, 120),
    "str": (1, 30),
    "dex": (1, 30),
    "con": (1, 30),
    "int": (1, 30),
    "wis": (1, 30),
    "cha": (1, 30),
}


@app.route("/api/characters/<int:cid>", methods=["PUT"])
def update_character(cid):
    data = request.json
    db = get_db()
    row = db.execute("SELECT level FROM characters WHERE id=?", (cid,)).fetchone()
    if not row:
        return jsonify({"error": "Not found"}), 404
    try:
        owned = sheet_fields(sheet_for(db, cid), row["level"])
    except SheetError as e:
        return jsonify({"error": str(e)}), 400
    refused = []
    if level_up_only := sorted(data.keys() & _LEVEL_UP_FIELDS):
        refused.append(f"{level_up_only} change only at Level-up")
    if from_sheet := sorted(data.keys() & owned):
        refused.append(f"{from_sheet} come from the Sheet")
    if refused:
        return jsonify({"error": "; ".join(refused)}), 400
    # Clamp numeric fields to valid D&D ranges
    for field, (lo, hi) in _CHAR_INT_RANGES.items():
        if field in data:
            data[field] = max(lo, min(hi, int(data[field])))
    fields = [
        "name",
        "race",
        "class",
        "hp",
        "ac",
        "speed",
        "str",
        "dex",
        "con",
        "int",
        "wis",
        "cha",
        "notes",
        "hit_dice_remaining",
        "death_save_successes",
        "death_save_failures",
        "goodberries",
        "flat_ac_bonus",
        "save_proficiencies",
        "temp_hp",
        "skill_proficiencies",
        "languages",
        "alignment",
        "size",
        "height",
        "weight",
        "hit_die",
        "coins_pp",
        "coins_gp",
        "coins_sp",
        "coins_cp",
        *[f"spell_slots_{lvl}_max" for lvl in range(1, 10)],
        *[f"spell_slots_{lvl}_remaining" for lvl in range(1, 10)],
    ]
    set_clause = ", ".join(f"{f}=?" for f in fields if f in data)
    values = [data[f] for f in fields if f in data]
    if not set_clause:
        return jsonify({"error": "No fields to update"}), 400
    db.execute(f"UPDATE characters SET {set_clause} WHERE id=?", values + [cid])
    db.commit()
    return jsonify({"ok": True})


def _sheet_row_guard(db, table, row_id, data=None):
    """None if the table may make this change to the row, else an error response.
    Rows the Sheet describes take only Play state (and UI fields like flavor);
    removing one is a Level-up's or a Seed step's job."""
    row = db.execute(f"SELECT name, player_added FROM {table} WHERE id=?", (row_id,)).fetchone()
    if not row:
        return jsonify({"error": "Not found"}), 404
    if row["player_added"]:
        return None
    if data is None:
        return jsonify({"error": f"{row['name']} is on the Sheet; retire it in the Sheet's LEVELS"}), 400
    if refused := sorted(data.keys() & SHEET_ROW_FIELDS[table]):
        return jsonify({"error": f"{refused} come from the Sheet"}), 400
    return None


# ── Abilities ──────────────────────────────────────────────────────────────────


@app.route("/api/characters/<int:cid>/abilities", methods=["GET"])
def list_abilities(cid):
    db = get_db()
    rows = db.execute("SELECT * FROM abilities WHERE character_id=? ORDER BY name", (cid,)).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/characters/<int:cid>/abilities", methods=["POST"])
def create_ability(cid):
    data = request.json
    db = get_db()
    cur = db.execute(
        """INSERT INTO abilities
           (character_id, name, type, description, uses_max, uses_remaining, recharge, die_type, ac_bonus, save_bonus, flavor, components, spell_range, duration, concentration, spell_level, upcastable, sets_base_ac, activatable)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            cid,
            data.get("name", "New Ability"),
            data.get("type", "passive"),
            data.get("description", ""),
            data.get("uses_max", None),
            data.get("uses_max", None),
            data.get("recharge", None),
            data.get("die_type", None),
            data.get("ac_bonus", 0),
            data.get("save_bonus", 0),
            data.get("flavor", ""),
            data.get("components", ""),
            data.get("spell_range", ""),
            data.get("duration", ""),
            1 if data.get("concentration") else 0,
            data.get("spell_level", None),
            1 if data.get("upcastable") else 0,
            1 if data.get("sets_base_ac") else 0,
            1 if data.get("activatable") else 0,
        ),
    )
    db.commit()
    return jsonify({"id": cur.lastrowid}), 201


@app.route("/api/characters/<int:cid>/rest", methods=["POST"])
def do_rest(cid):
    rest_type = request.json.get("type")  # 'short' or 'long'
    if rest_type not in ("short", "long"):
        return jsonify({"error": "type must be 'short' or 'long'"}), 400
    db = get_db()
    try:
        if rest_type == "short":
            db.execute(
                "UPDATE abilities SET uses_remaining=uses_max WHERE character_id=? AND recharge='short'",
                (cid,),
            )
            db.execute(
                "UPDATE characters SET death_save_successes=0, death_save_failures=0 WHERE id=?",
                (cid,),
            )
        elif rest_type == "long":
            db.execute(
                "UPDATE abilities SET uses_remaining=uses_max WHERE character_id=? AND uses_max IS NOT NULL",
                (cid,),
            )
            db.execute(
                "UPDATE abilities SET active=0 WHERE character_id=?",
                (cid,),
            )
            slot_resets = ", ".join(f"spell_slots_{lvl}_remaining=spell_slots_{lvl}_max" for lvl in range(1, 10))
            db.execute(
                f"""UPDATE characters
                   SET hp=max_hp, hit_dice_remaining=level,
                       death_save_successes=0, death_save_failures=0,
                       goodberries=0, {slot_resets}
                   WHERE id=?""",
                (cid,),
            )
        db.commit()
    except Exception:
        db.rollback()
        return jsonify({"error": "Rest failed"}), 500
    return jsonify({"ok": True, "type": rest_type})


_VALID_ABILITY_TYPES = {"action", "bonus_action", "reaction", "free_action", "passive", "spell"}
_VALID_RECHARGE = {"short", "long", None}


@app.route("/api/abilities/<int:aid>", methods=["PUT"])
def update_ability(aid):
    data = request.json
    if "type" in data and data["type"] not in _VALID_ABILITY_TYPES:
        return jsonify({"error": "Invalid ability type"}), 400
    if "recharge" in data and data["recharge"] not in _VALID_RECHARGE:
        return jsonify({"error": "recharge must be 'short', 'long', or null"}), 400
    db = get_db()
    if refused := _sheet_row_guard(db, "abilities", aid, data):
        return refused
    fields = [
        "name",
        "type",
        "description",
        "uses_max",
        "uses_remaining",
        "recharge",
        "die_type",
        "ac_bonus",
        "save_bonus",
        "flavor",
        "components",
        "spell_range",
        "duration",
        "concentration",
        "spell_level",
        "upcastable",
        "sets_base_ac",
        "active",
        "activatable",
    ]
    set_clause = ", ".join(f"{f}=?" for f in fields if f in data)
    values = [data[f] for f in fields if f in data]
    if not set_clause:
        return jsonify({"error": "No fields to update"}), 400
    db.execute(f"UPDATE abilities SET {set_clause} WHERE id=?", values + [aid])
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/abilities/<int:aid>", methods=["DELETE"])
def delete_ability(aid):
    db = get_db()
    if refused := _sheet_row_guard(db, "abilities", aid):
        return refused
    db.execute("DELETE FROM abilities WHERE id=?", (aid,))
    db.commit()
    return jsonify({"ok": True})


# ── Inventory ──────────────────────────────────────────────────────────────────


@app.route("/api/characters/<int:cid>/inventory", methods=["GET"])
def list_inventory(cid):
    db = get_db()
    rows = db.execute("SELECT * FROM inventory WHERE character_id=? ORDER BY name", (cid,)).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/characters/<int:cid>/inventory", methods=["POST"])
def create_item(cid):
    data = request.json
    db = get_db()
    cur = db.execute(
        """INSERT INTO inventory
           (character_id, name, quantity, weight, description, equipped,
            ac_bonus, save_bonus, sets_base_ac, is_weapon, is_melee, finesse,
            damage_dice, damage_type, magic_bonus, damage_notes, flavor)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            cid,
            data.get("name", "Item"),
            data.get("quantity", 1),
            data.get("weight", 0.0),
            data.get("description", ""),
            data.get("equipped", False),
            data.get("ac_bonus", 0),
            data.get("save_bonus", 0),
            data.get("sets_base_ac", False),
            data.get("is_weapon", False),
            data.get("is_melee", True),
            data.get("finesse", False),
            data.get("damage_dice", ""),
            data.get("damage_type", ""),
            data.get("magic_bonus", 0),
            data.get("damage_notes", ""),
            data.get("flavor", ""),
        ),
    )
    db.commit()
    return jsonify({"id": cur.lastrowid}), 201


@app.route("/api/inventory/<int:iid>", methods=["PUT"])
def update_item(iid):
    data = request.json
    db = get_db()
    if refused := _sheet_row_guard(db, "inventory", iid, data):
        return refused
    fields = [
        "name",
        "quantity",
        "weight",
        "description",
        "equipped",
        "ac_bonus",
        "save_bonus",
        "sets_base_ac",
        "tool_proficient",
        "damage_dice",
        "damage_type",
        "damage_notes",
        "magic_bonus",
        "is_weapon",
        "is_melee",
        "finesse",
        "flavor",
    ]
    set_clause = ", ".join(f"{f}=?" for f in fields if f in data)
    values = [data[f] for f in fields if f in data]
    if not set_clause:
        return jsonify({"error": "No fields to update"}), 400
    db.execute(f"UPDATE inventory SET {set_clause} WHERE id=?", values + [iid])
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/inventory/<int:iid>", methods=["DELETE"])
def delete_item(iid):
    db = get_db()
    if refused := _sheet_row_guard(db, "inventory", iid):
        return refused
    db.execute("DELETE FROM inventory WHERE id=?", (iid,))
    db.commit()
    return jsonify({"ok": True})


# ── Level-up ───────────────────────────────────────────────────────────────────


@app.route("/api/characters/<int:cid>/level-up", methods=["GET"])
def preview_level_up(cid):
    db = get_db()
    if not db.execute("SELECT 1 FROM characters WHERE id=?", (cid,)).fetchone():
        return jsonify({"error": "Not found"}), 404
    try:
        preview = next_level_preview(db, cid, sheet_for(db, cid), request.args.get("hp_roll", type=int))
    except SheetError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"available": preview is not None, "preview": preview})


@app.route("/api/characters/<int:cid>/level-up", methods=["POST"])
def do_level_up(cid):
    db = get_db()
    if not db.execute("SELECT 1 FROM characters WHERE id=?", (cid,)).fetchone():
        return jsonify({"error": "Not found"}), 404
    try:
        hp_roll = (request.get_json(silent=True) or {}).get("hp_roll")
        changes = level_up(db, cid, sheet_for(db, cid), hp_roll=hp_roll)
    except SheetError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(changes)


# ── Snapshots ──────────────────────────────────────────────────────────────────


@app.route("/api/characters/<int:cid>/snapshots", methods=["GET"])
def list_snapshots(cid):
    return jsonify(snapshots.list_for(get_db(), cid))


@app.route("/api/characters/<int:cid>/snapshots", methods=["POST"])
def take_snapshot(cid):
    db = get_db()
    if not db.execute("SELECT 1 FROM characters WHERE id=?", (cid,)).fetchone():
        return jsonify({"error": "Not found"}), 404
    label = str((request.json or {}).get("label", ""))[:80]
    sid = snapshots.take(db, cid, label)
    db.commit()
    return jsonify({"id": sid}), 201


@app.route("/api/snapshots/<int:sid>/restore", methods=["POST"])
def restore_snapshot(sid):
    db = get_db()
    cid = snapshots.character_of(db, sid)
    if cid is None:
        return jsonify({"error": "Not found"}), 404
    try:
        snapshots.restore(db, sid, sheet_for(db, cid))
    except (SheetError, snapshots.SnapshotError) as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"ok": True})


@app.route("/api/snapshots/<int:sid>", methods=["DELETE"])
def delete_snapshot(sid):
    snapshots.delete(get_db(), sid)
    return jsonify({"ok": True})


# ── Theme ──────────────────────────────────────────────────────────────────────

_THEME_FIELDS = ["accent", "accent2", "bg", "surface", "panel_color", "border"]
_THEME_DEFAULTS = {
    "accent": "#e94560",
    "accent2": "#c7a026",
    "bg": "#1a1a2e",
    "surface": "#16213e",
    "panel_color": "#0f3460",
    "border": "#2a3a5e",
}
_HEX_RE = __import__("re").compile(r"^#[0-9a-fA-F]{6}$")


@app.route("/api/characters/<int:cid>/theme", methods=["GET"])
def get_theme(cid):
    db = get_db()
    if not db.execute("SELECT 1 FROM characters WHERE id=?", (cid,)).fetchone():
        return jsonify({"error": "Not found"}), 404
    row = db.execute("SELECT * FROM themes WHERE character_id=?", (cid,)).fetchone()
    return jsonify(dict(row) if row else {**_THEME_DEFAULTS, "character_id": cid})


@app.route("/api/characters/<int:cid>/theme", methods=["PUT"])
def update_theme(cid):
    db = get_db()
    if not db.execute("SELECT 1 FROM characters WHERE id=?", (cid,)).fetchone():
        return jsonify({"error": "Not found"}), 404
    data = request.json
    for f in _THEME_FIELDS:
        if f in data and not _HEX_RE.match(str(data[f])):
            return jsonify({"error": f"Invalid color value for '{f}'"}), 400
    # Ensure a row exists, then update only the supplied fields
    db.execute("INSERT OR IGNORE INTO themes (character_id) VALUES (?)", (cid,))
    set_clause = ", ".join(f"{f}=?" for f in _THEME_FIELDS if f in data)
    values = [data[f] for f in _THEME_FIELDS if f in data]
    if set_clause:
        db.execute(f"UPDATE themes SET {set_clause} WHERE character_id=?", values + [cid])
    db.commit()
    return jsonify({"ok": True})


# ── Boot ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app.run(debug=True)
