# Max HP is Play state, rolled at Level-up

Partly supersedes ADR 0001, which said every Level-up choice, HP gain included, is authored ahead in `LEVELS`. Players want to roll their hit die at the table when they level up, so max HP can't be a Sheet value: Seeding overwrites Sheet values on every boot and would erase the roll. Max HP is now Play state, set from the Sheet when the Character is created and owned by the table after that. Level-up takes the roll (1 to the Sheet's `hit_die`) and adds the roll plus the CON modifier (at least 1). If the CON modifier changed at that level, it also adds or removes 1 per earlier level. A `LEVELS` block may not set `max_hp`.

## Considered Options

- **HP gain authored in `LEVELS`** (ADR 0001): every choice is decided in code ahead of time, which rules out rolling at the table.
- **Store each level's roll and derive max HP from the Sheet plus the rolls**: keeps max HP technically a Sheet value, but needs a new table, and Snapshots and restore would have to carry the rolls. Max HP as Play state gets the same result with machinery that already exists, because Snapshots already capture Play state.

## Consequences

- Restoring a pre-Level-up Snapshot restores the max HP from before the roll, like any other Play state.
- Changing `max_hp` in a Sheet's base `CHARACTER` only affects a Character created after the change. Fixing an existing Character's max HP is a Seed step or an edit at the table.
- Every Level-up needs an HP roll, so the Level-up dialog asks for one (typed in, rolled for you, or the fixed value) and the API refuses a Level-up without one.
- A Level-up requires the Sheet to have a `hit_die` such as `"d6"`.
