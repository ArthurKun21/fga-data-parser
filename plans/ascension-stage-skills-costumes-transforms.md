# Ascension-stage skills, costume sets & transforms

- **Branch:** `feat/handle-ascension`
- **Status:** approved plan, ready for implementation
- **Scope:** `protos/fga_data_parser/common.proto`, `servant.proto`,
  `src/fga_data_parser/skill.py`, `servant.py`, `pipeline.py`, `pb.py`, `cli.py`,
  `.github/workflows/release.yml`, `tests/`, `docs/fga_data_parser.md`

## Problem

FGA needs a servant's skill set per stage, and today `Skill` is flat:

- there is no unlock stage, so a consumer cannot tell that slot 3 stays locked
  until limitCount 3;
- `locked` is only a positive gate list, so nothing says that U-Olga Marie's
  first kit stops at ascension 3, or that Mash's base kit leaves while she wears
  Ortinax;
- costume ids in `locked` cannot be resolved to a figure id or a name;
- `TransformDetail.ascension` defaults to 0, so "no ascension change" is
  indistinguishable from "change to ascension 0".

## How Chaldea does it (investigation)

Read from the local clone (`/tmp/chaldea`) and `chaldea-data/dist/constData.json`.
There is no general algorithm. Chaldea uses a hand-authored hide table,
`svtLimitHides`, covering five servants (800100, 304800, 4000100, 205000, 106000),
applied on top of raw signals:

- `skills[].condLimitCount` — the ascension a skill unlocks at.
- `skillSvts[].releaseConditions` with `condType: "equipWithTargetCostume"`,
  `condNum` = stage gate (`lib/models/gamedata/skill.dart:1189-1202`).
- `transformServant` function svals: `Value` (target servant), `SetLimitCount`,
  `UseUserSpecifiedLimitCount` (`lib/app/battle/models/svt_entity.dart:1426-1482`).

The hide table is exactly reproducible from the raw gates with one rule, so the
parser derives it and needs no authored table.

## Design

1. **`Skill.displaced`** — `repeated SkillLocked displaced = 9;`: the stages
   where a gated entry of the same slot takes over. `[]` = never displaced.
2. **`Skill.unlock_ascension`** — `int32 unlock_ascension = 10;`: Atlas
   `condLimitCount`. It is compared against the servant's real ascension, never
   against a costume or transformed stage.
3. **`Skill.locked` expands ascension gates** — gate 3 becomes
   `[{ascension: 3}, {ascension: 4}]`, so `locked` is a concrete stage list. The
   mapping is the strict constant `_ASCENSION_GATE_LIMIT_COUNTS = {3: (3, 4)}`;
   any other ascension gate id raises `ValueError`, the same policy as the
   strict enums.
4. **Consumer formula** — `stage` is a limitCount 0-4, the costume id (11+)
   while a costume is equipped, or `transform.ascension` after an ascension
   change:
   ```
   available = unlock_ascension <= ascension
            && (locked.empty || stage in locked)
            && stage not in displaced
   ```
5. **Transforms** — `TransformDetail.ascension` becomes `optional int32 = 2;`,
   set only when the transform changes the ascension (`SetLimitCount` present
   and `UseUserSpecifiedLimitCount != 1`). Absent = keep the current stage. No
   new transform field: after a transform the set is resolved on `target`'s own
   skills and NPs at the resulting stage, which covers both cases.
   - Form change: `target` is another servant id (Jekyll & Hyde, Aoko).
   - Ascension change: `target` is the servant's own id. Melusine's 888550
     transforms into her own id at 3, where 888575 and NP 304802 are gated in.
6. **NPs mirror it** — `NoblePhantasm.displaced = 8;`. There is no NP unlock:
   NPs carry no `condLimitCount`.
7. **Costume table** — new
   `message Costume { int32 id = 1; int32 battle_chara_id = 2; string short_name = 3; int32 costume_collection_no = 4; }`
   and `Servant.costumes = 12;`, sorted by id. Only ids 11+ are emitted (the
   existing costume-stage threshold), so costume stages in `locked`/`displaced`
   join to a figure id and a name. `costume_collection_no` is 0 for story-only
   variants (Mash's 18/19), the flag Chaldea uses for "obtainable".

## Raw-data facts this rests on (verified with jq on the cached `nice_servant.json`)

- Ascension is `limitCount` 0-4: 0 = before any ascension, 1-4 = after each of
  the four ascension steps (every servant has five `limits`; `ascensionMaterials`
  is keyed "0"-"3"). This is the numbering `SkillLocked.ascension` and
  `TransformDetail.ascension` already use.
- Unlock (`condLimitCount`): slot 1 → 0, slot 2 → 1, slot 3 → 3. Exceptions: 31
  old-servant slot-3 skills at 4 (quest-gated), Siegfried's two slot-3 skills
  at 0, and Mash's seven skills at 2.
- **Displacement rule:** in a slot, at a stage where a gated entry applies, the
  gated entries replace the ungated ones. It reproduces Chaldea's table for all
  four servants:
  - U-Olga Marie 4000100 — priority-1 kit ungated, priority-2 kit gated to 3:
    sets `[0,1,2]` vs `[3,4]`.
  - Ptolemaios 205000 — skill 2281650 / NP 205001 vs skill 2281675 / NP 205002.
  - Melusine 304800 — skill 888550 / NP 304801 vs skill 888575 / NP 304802
    (gated to 3 and costume 13).
  - Mash 800100 — costume-gated kits (12/13/18 Ortinax, 17/19/20 Paladin)
    replace the base kit.
- `priority` is **not** the signal: Elisabeth 306200's gated NPs (306202,
  306204) have a lower priority than the ungated 306201.
- Ascension gate id 3 covers limitCounts 3 **and** 4. Gate ids are the game's
  costume ids (the ascension forms are 0/1/3 in the `costume` map of
  `basic_servant.json`); only 3 is observed.
- Transform svals: `SetLimitCount` is present only for Ptolemaios (3 and 1) and
  Melusine (3). Francesca's pair carries `SetLimitCount: 0` together with
  `UseUserSpecifiedLimitCount: 1`, which means "keep the ascension". The NP
  transforms and the Flora pair have no `SetLimitCount` at all.
- `ascensionAdd` carries no skills (29 keys: traits, names, stats, class-passive
  overrides). It stays unread.
- Costume table: `basic_servant.json` → `costume`, keyed by battleCharaId, with
  values `{id, costumeCollectionNo, battleCharaId, shortName}`. Ordinary
  servants list only real costumes; ascension-form rows (id 0/1/3, empty
  `shortName`) appear only for servants with several battle figures.

## Implementation

1. **Plan file** → `plans/ascension-stage-skills-costumes-transforms.md` (this
   document).
2. **Protos** — common.proto: `Skill.displaced`, `Skill.unlock_ascension`,
   `TransformDetail.ascension` → `optional`, comment updates on `SkillLocked`.
   servant.proto: `NoblePhantasm.displaced`, `Costume`, `Servant.costumes`.
   Regenerate bindings (`uv run python scripts/generate_proto.py`).
3. **`skill.py`** — `Skill` gains `displaced: list[SkillLocked]` and
   `unlock_ascension: int = 0`; `Skill.create` gets the matching keyword params.
   `TransformDetail.ascension: int | None = None`; `Skill._transform_function`
   applies the rule of design decision 5.
4. **`servant.py`** — `NoblePhantasm.displaced`; new `Costume` dataclass;
   `Servant.costumes`.
5. **`pipeline.py`**
   - `_equip_costume_locks` reads only `skillSvts`/`npSvts` rows whose `svtId`
     is the servant's own (the NP top-level `releaseConditions` stay included)
     and expands ascension gates through the strict mapping. The svtId filter
     changes no JP output.
   - New `_apply_displacements(entries)`: groups by `num` (shared by skills and
     NPs); an entry is displaced at the stages other entries of its slot are
     gated to, minus its own.
   - New `_build_costumes(basic_servant)`.
   - `_parse_skills` takes `svt_id` and sets `unlock_ascension`; `_build_nps`
     takes `svt_id`; `build_servants` gains the keyword `raw_basic_servants=None`
     and runs the displacement pass. Mystic codes keep `[]` / `0`.
6. **`pb.py`** — `_skill_message`, `_noble_phantasm_message`,
   `_script_function_message` (set `transform.ascension` only when not `None`),
   `_servant_message`, new `_costume_message`.
7. **`cli.py`** — `BASIC_SERVANT_URL`; `_parse_region` downloads
   `basic_servant` through `_region_file` and passes it to `build_servants`.
8. **`release.yml`** — add `basic_servant*.json` to `DATA_FILES`.
9. **Tests**
   - `test_pipeline.py`: update the lock tests for the `[3]` → `[3, 4]`
     expansion and the svtId filter (give the decoy row a real gate and assert it
     is ignored). New cases: unlock values 0/1/3; U-Olga-shaped displacement;
     Elisabeth-shaped NPs (a gated entry with a lower priority still displaces);
     Mash-shaped costume sets; an unknown ascension gate raises; transform
     `ascension` = 3 when set, `None` when absent and `None` when
     `UseUserSpecifiedLimitCount` is 1; costumes filtered to ids 11+ and sorted.
   - `test_skill.py`, `test_pb.py`: `create` passthrough; round trips for
     `displaced`, `unlock_ascension`, `costumes`, `HasField("transform.ascension")`.
   - `test_cli.py`: a `basic_servant` fixture in `_raw_data()`; assert
     `basic_servant.na.json` exists and `costumes` reaches the output.
10. **Docs** (`docs/fga_data_parser.md`) — new "Ascension stages, skill
    availability and transforms" section (limitCount mapping, unlock values,
    displacement, the consumer formula, affected servants, transform semantics,
    Chaldea's hide table as background); new "Costumes" section; update the
    gated-skills section; fix the wrong `priority` parenthetical; add
    schema-decision bullets.

`fgo_translate` needs no change: it reads `skills`/`nps`/`append_passives` by
name, `collect_used_texts` tolerates new string leaves, and
`collect_translatable_texts` walks named fields only. Its tests confirm it.

## Behavior changes to existing output

- `locked` for 9 ascension-gated entries expands from `[3]` to `[3, 4]`:
  U-Olga Marie's 3 skills, Ptolemaios' 1 skill + 1 NP, Melusine's 1 skill + 1 NP,
  Elisabeth's 2 NPs.
- `transform.ascension` is `None` for 4 of the 7 skill transforms that carry a
  `TransformDetail` (previously `0`); the 3 NP transforms only get the
  `targets` marker, as before.
- One new per-region download: `basic_servant.json`.

## Verify

1. `uv run python scripts/generate_proto.py`
2. `uv run pytest`
3. `uv run ruff format .` + `uv run ruff check .`
4. Smoke run `uv run fga-data-parser --regions JP` (JP served from cache), then
   jq spot-checks on `servant_data.json`:
   - 4000100 — 2516650/2517450/2518650 → `displaced [asc 3, asc 4]` with
     `unlock_ascension` 0/1/3; 2512650/2513450/2514650 →
     `locked [asc 3, asc 4]`.
   - 205000 — 2281650 `displaced [3,4]` with transform ascension 3; 2281675
     `locked [3,4]` with transform ascension 1; NPs 205001 displaced / 205002
     locked.
   - 304800 — 888550 `displaced [3,4,costume 13]` with transform ascension 3;
     888575 `locked [3,4,costume 13]`; NPs 304801 / 304802 likewise; `costumes`
     = ids 11, 12, 13 → battleCharaIds 304830/304840/304850.
   - 306200 — NP 306201 `displaced [3,4]`; 306202/306204 `locked [3,4]`.
   - 800100 — base 1000/2000/133000 →
     `displaced [costume 12,13,17,18,19,20]`; 459550 `locked [12,13]`; 2476450
     `locked [17,19,20]`; 9 costumes emitted, none with id < 11.
   - 100100 — `unlock_ascension` 0/1/3 for the three base skills, all
     `displaced []`; `costumes` = id 11 → 100130.
   - Every other skill/NP has `displaced []`.
5. `uv run fgo-translate` once, to confirm it still builds with the new keys.

## Notes

- **Verification result:** every spot-check above matched, and
  `displaced` is non-empty only for the five expected servants. Diffed against
  the previous output, `locked` is identical once the new ascension-4 entries
  are dropped, which confirms the svtId filter changes nothing on JP data.
- **Deviations during implementation:**
  - Only 7 skill transforms carry a `TransformDetail`; the 3 NP transforms are
    marked through `targets` only. The plan first said "7 of 10 transform
    functions", corrected above.
  - Siegfried's slot-3 skills (100800, 103550/103552) unlock at 0, a third
    exception next to the 31 launch-era skills and Mash.
  - `Skill.create` only takes `unlock_ascension`: `displaced` depends on the
    sibling skills, so the pipeline's `_apply_displacements` fills it in.
  - The thresholds are the named constants `COSTUME_ID_MIN` and
    `_ASCENSION_GATE_LIMIT_COUNTS`.
- The gate-id-3 → `{3, 4}` mapping is inferred from Chaldea's authored table plus
  the game's costume ids; Atlas does not document it. Unknown ids fail loudly
  instead of guessing.
- Mash's story costume 18 gates only 744450 (not its base 459550), so the output
  shows a single slot-1 skill there, where Chaldea's table shows both. The parser
  follows the raw gates.
- Per AGENTS.md: never commit, never stage — the user reviews and commits.
- Generated `*_pb2.py` / `*_pb2.pyi` stay gitignored; regenerate after any
  `.proto` change.
- Out of scope (possible follow-ups): costume-name translations in
  `fgo-translate`, class passives, quest-gated upgrade chains.

---

# Follow-up: coordinate ascension stages with the asset group

- **Status:** implemented and verified
- **Scope:** `protos/fga_data_parser/common.proto`, `servant.proto` (comments
  only), `src/fga_data_parser/skill.py`, `servant.py`, `pipeline.py`,
  `tests/`, `docs/fga_data_parser.md`

## Context

The app displays servant assets through `ServantAssets`, whose `ascension`
maps are keyed by the game's four ascensions (`"1"`–`"4"` on `faces` and
`chara_graph`). The stage data above is keyed by `limitCount` 0–4, so the two
disagree in numbering and the app has to know the game's conversion itself.

Chaldea bridges the same gap with two constants
(`BattleUtils.limitCountToDisp` and `limitCountToStage`,
`lib/app/battle/utils/battle_utils.dart:539-545`), confirmed by Atlas
`spriteModel`:

| limitCount | 0 | 1 | 2 | 3 | 4 |
|---|---|---|---|---|---|
| ascension stage (art, asset key) | 1 | 2 | 2 | 3 | 4 |
| sprite (`commands`/`status` key) | 1 | 2 | 2 | 3 | 3 |

**User decisions:** the asset maps' 1–4 becomes the one ascension number
everywhere; `costume` asset maps keep their figure-id keys (`costumes` is the
bridge).

## Design

1. **One ascension number, 1–4.** It is the key of every `ascension` asset
   map and the value of every ascension in the stage data.
2. **Stage data is converted from limitCount.** Constant
   `ASCENSION_STAGE_BY_LIMIT_COUNT = {0: 1, 1: 2, 2: 2, 3: 3, 4: 4}`; an
   unknown limitCount raises, like the strict gates.
   - `Skill.unlock_ascension`: 0→1, 1→2, 2→2 (Mash's seven), 3→3, 4→4.
     Mystic codes stay 0 (no ascensions).
   - `SkillLocked.ascension` in `locked`/`displaced`: gate figure 3 still
     expands to stages 3 and 4 (numbers unchanged; constant renamed to
     `_ASCENSION_GATE_STAGES`).
   - `TransformDetail.ascension` from `SetLimitCount`: Melusine 3→3;
     Ptolemaios 3→3 and 1→2.
3. **Asset maps.**
   - `faces`, `chara_graph`, `transform_group`: keys are already stages,
     untouched.
   - `commands`, `status`: gain key `"4"` as an alias of `"3"`, so every
     `ascension` map has all four stages.
   - `costume`: untouched, keyed by figure id.
4. **Lookup rule for the app** (documented in the protos):
   - stage 1–4 → `assets.<group>.ascension[str(stage)]`
   - costume id → `costumes[id].battle_chara_id` →
     `assets.<group>.costume[str(figure)]`

**Known trade-off:** limitCounts 1 and 2 share stage 2, so Mash's third skill
reads as unlocked from stage 2 (exact at her 2nd ascension, one step early at
her 1st). Side benefit: `SkillLocked` can now express all four ascensions,
since 0 is never a real stage.

## Implementation

1. **Protos (comments only)** — common.proto: the `Skill` formula,
   `SkillLocked` (1–4), `unlock_ascension` (values, Mash note, 0 = mystic
   codes), `TransformDetail.ascension`. servant.proto: `ServantAssetGroup`
   key scheme per map, sprite alias, `Costume.battle_chara_id`. Regenerate
   bindings.
2. **`skill.py`** — `ASCENSION_STAGE_BY_LIMIT_COUNT`, `ascension_stage()`,
   used by `_transform_function`; comments.
3. **`pipeline.py`** — `_parse_skills` converts `condLimitCount` for servants
   only (`svt_id is not None`); `_gate_stages`/`_stage_lock`/`_stages` move to
   stage terms; `_build_servant_assets` aliases `"4"` → `"3"` on
   `commands`/`status`.
4. **`servant.py`** — key-scheme comment on `ServantAssetGroup`.
5. No change: `pb.py` (pass-through), `cli.py`, `fgo_translate`,
   `tests/test_pb.py`, `tests/test_cli.py`.
6. **Tests** — `test_pipeline.py`: unlock 0/1/2/3/4 → 1/2/2/3/4, unknown
   limitCount raises, sprite alias, Ptolemaios-shaped transform
   (SetLimitCount 1 → 2), mystic-code comment fix. `test_skill.py`:
   SetLimitCount 0 → 1 and 1 → 2.
7. **Docs** — "Servant assets", "Ascension stages and skill availability",
   "transformServant svals", gated-skills section, schema-decision bullets.

## Behavior changes to existing output

- `unlock_ascension`: 605 skills 0→1, 595 skills 1→2, Mash's 7 stay 2; 567 at
  3 and 31 at 4 unchanged.
- `transform.ascension`: Ptolemaios 2281675 goes 1→2.
- `commands`/`status` `ascension`: new `"4"` entry on all 478 servants.
- Unchanged: `locked`/`displaced`, `faces`/`chara_graph` keys, all `costume`
  maps, mystic codes.

## Verify

1. Baseline JP run on the unmodified code, copied to a temp directory.
2. `uv run python scripts/generate_proto.py`
3. `uv run pytest`
4. `uv run ruff format .` + `uv run ruff check .`
5. JP smoke run, then jq against the baseline:
   - the before/after diff shows only the three changes above;
   - every servant: the four `ascension` maps have keys `["1","2","3","4"]`
     and `commands.ascension["4"] == commands.ascension["3"]`;
   - `unlock_ascension` values are only 1–4, distributed 605/602/567/31;
   - 4000100, 205000, 304800: gates and transforms as listed in the design;
   - invariant: every ascension in `locked`/`displaced`/`transform.ascension`
     is 1–4 and has a key in that servant's `faces.ascension`; every costume
     id resolves through `costumes` to a key in `faces.costume`;
   - `mystic_code_data.json`: `unlock_ascension` still 0.

## Notes

- **Verification result:** 180 tests, ruff format/check and a JP
  smoke run pass. The baseline (unmodified code) and the new output are
  identical once the three changes above are applied, and `mystic_code_data`
  and `craft_essence_data` are byte-identical. Every `ascension` map has the
  keys `1`–`4` except the `chara_graph` of the four `collection_no == 0` forms
  (the pre-existing special case). Every stage in `locked`/`displaced`/
  `transform.ascension` is 1–4 and has an asset key; every costume stage
  resolves through `costumes`.
- **Corrections while implementing:**
  - The unlock counts were first taken from the raw export, which also counts
    non-playable and not-yet-live skills; the output numbers are
    605/595/7/567/31 by limitCount.
  - Mystic-code skills do carry `condLimitCount` (always 0) in real data; the
    old test comment claimed otherwise. They keep `unlock_ascension` 0 because
    they have no ascensions, not because the key is missing.
  - The costume key count is 614 in the JP output (608 was the raw-export
    figure), 6 of them untabled (8 in the raw export, four groups each; the
    hidden forms' `chara_graph` is emptied).

---

# Follow-up: costume base ascension

- **Status:** implemented and verified
- **Scope:** `protos/fga_data_parser/servant.proto`, `src/fga_data_parser/servant.py`,
  `skill.py`, `game_data.py` (new), `pipeline.py`, `cli.py`, `pb.py`, `tests/`,
  `docs/`, `AGENTS.md`, `.gitignore`, `pyproject.toml`,
  `.github/workflows/release.yml`

## Problem

`Costume` records the costume id and figure id but not the ascension the
costume belongs to. Some costumes are tied to one ascension (Melusine 304800
costumes 11/12/13 are her first/second/third ascension looks; Artoria's
風王結界 is her second-ascension armour), while others work at any ascension.
The app needs that stage to map a support servant's costume to the right
ascension.

The user asked whether this could come from `nice_servant` instead of
`basic_servant`. It cannot:

- `nice_servant` has no costume ids, only figure ids
  (`extraAssets.*.costume`, `costumeMaterials` — and the latter is incomplete:
  Mash has 3 keys for 9 costumes because story costumes have no materials).
- `basic_servant` has the costume table (`id`, `battleCharaId`,
  `costumeCollectionNo`, `shortName`) but no ascension binding either.
- The binding is `mstSvtCostume.script.supportBaseLimitCount` in the game
  master data. It is JP-only today and is not part of any Atlas export.
  Chaldea does not model it (`NiceCostume` has no `script`; its hide table is
  kit-only).

## Evidence (JP)

`mstSvtCostume.script.supportBaseLimitCount`: 66 of 153 costumes have a value
(25×1, 32×2, 8×3, 1×a costume id); the other 87 are not tied to an ascension.
Values are stages 1–4 (no `limitCount` conversion), and one value points at
another costume id (`Mash 20 → 17 → 3`).

| Servant | Costume | Value | Cross-check |
|---|---|---|---|
| 304800 Melusine | 11 （第一再臨） | 1 | wiki: 第一・第二段階扱い |
| | 12 （第二再臨） | 2 | |
| | 13 赤熱偏位 | 3 | wiki: 第三段階扱い |
| 100100 Artoria | 11 風王結界 | 2 | wiki: 第二再臨の鎧姿 |
| 4000100 U-Olga | 11 地球大統領 | 2 | wiki: 第2段階と同じ扱い |
| 800100 Mash | 12 / 13 / 17 | 3 | |
| | 20 常夏の水着Ver.03 | 17 | costume id chain |

Non-JP master data has zero values (NA 0/122, CN 0/139, TW 0/123, KR 0/122),
so the JP values are applied to every region by costume id.

Kit gates are a separate concept: only 7 costume stages appear in any
`equipWithTargetCostume` gate (Mash 12/13/17/18/19/20, Melusine 13), and 5 of
those happen to carry a base value. Deriving the field from the gates would
miss Melusine 11/12, Artoria's and U-Olga's costumes.

## Design

1. **Source** — read `fgo-game-data/master/mstSvtCostume.json` from a JP
   checkout of `atlasacademy/fgo-game-data`. The new `--game-data` CLI option
   defaults to `./fgo-game-data`, mirroring `fgo-translate`'s `--chaldea-data`.
   A missing checkout raises with the clone command; there is no silent empty
   output.
2. **Field** — `Costume.ascension` is `optional int32` 1–4: the stage the
   costume's appearance is tied to. Unset = not tied to an ascension.
3. **Resolution** — a value 1–4 is the stage; a value 11+ follows the same
   servant's costume map (chain, cycle check) and is resolved to its stage;
   unknown targets and out-of-range values raise, like the strict gate enums.
4. **Regions** — the JP map is applied to every region's output by costume id;
   the costume id space is global and non-JP outputs only feed translations.
5. **No kit changes** — `locked`/`displaced` stay about skills/NPs;
   `unlock_ascension` is still compared with the servant's real ascension.

## Implementation

1. **`protos/fga_data_parser/servant.proto`** — `Costume.ascension = 5`
   (`optional int32`) with the source, stage space and chain comment.
   Regenerate bindings.
2. **`src/fga_data_parser/servant.py`** — `Costume.ascension: int | None = None`.
3. **`src/fga_data_parser/game_data.py`** (new) —
   `load_costume_bases(game_data_dir) -> dict[int, dict[int, int | None]]`,
   reading `master/mstSvtCostume.json` (all costume ids ≥ 11), with a clear
   `FileNotFoundError` message and value validation.
4. **`pipeline.py`** — `build_servants(..., costume_bases=None)`; `_build_costumes`
   resolves the chain with `_resolve_costume_ascension`.
5. **`cli.py`** — `--game-data` (default `./fgo-game-data`); load the map once
   in `main`, log the servant count, pass it to every region.
6. **`pb.py`** — `_costume_message` sets `ascension` only when not `None`.
7. **`release.yml`** — clone step next to chaldea-data:
   `git clone --depth 1 --branch JP --filter=blob:none --sparse …` +
   `git sparse-checkout set --no-cone /master/mstSvtCostume.json`.
8. **`.gitignore` / `AGENTS.md`** — ignore `fgo-game-data/**`; document the
   clone command, the layout entry and the never-commit rule.
9. **Tests** — new `tests/test_game_data.py` (mapping, missing file, ids < 11);
   `test_pipeline.py` (direct value, unset, chain `13 → 17 → 3`, unknown target,
   cycle, out-of-range, no map); `test_pb.py` (`HasField("ascension")`);
   `test_cli.py` (game-data fixture + `--game-data`, value reaches JP and NA).
10. **Docs** — `docs/fga_data_parser.md` (data flow, Costumes, schema decisions,
    robustness); `docs/servant_ascension.md` (new "Costume base ascension"
    section with the evidence table and re-check query); `AGENTS.md`.

## Behavior changes to existing output

- JP: 66 of 153 `costumes[]` entries gain `ascension` (1–3 after resolution);
  the rest have no key.
- CN/TW/KR/NA JSON: the same values are applied by costume id.
- Nothing else changes: `assets`, `locked`, `displaced`, `unlock_ascension`,
  `transform.ascension`, mystic codes and craft essences are untouched.

## Verify

1. Clone the game data (`git clone --depth 1 --branch JP --filter=blob:none
   --sparse …` + sparse-checkout of `master/mstSvtCostume.json`).
2. `uv run python scripts/generate_proto.py`
3. `uv run pytest`
4. `uv run ruff format .` + `uv run ruff check .`
5. JP smoke run; jq checks:
   - 66/153 costumes have `ascension`, values only 1–3;
   - 304800 costumes 11/12/13 → 1/2/3; 800100 costume 20 → 3;
     100100 costume 11 → 2; 4000100 costume 11 → 2;
   - NA output carries the same values;
   - diff against the baseline shows only the new key.

## Out of scope

- Replacing `basic_servant` with the game-data checkout. `mstSvtLimitAdd.json`
  has the costume → figure mapping, so it would work, but non-JP costume names
  would become JP and the region-localized table would be lost.
- Costume kit groups (`groupIndex` / `supportLimitCountGroupIndex`), costume
  names in the translation table, and costume unlock conditions.

## Notes

- **Verification result:** 189 tests, ruff format/check and all-region smoke runs
  pass. `Costume.ascension` is set on 66 of 153 JP costumes (25 at 1, 32 at 2,
  9 at 3 after the Mash chain), 52 CN, 46 TW/KR and 44 NA costumes; stripping
  the new key from the output reproduces the previous `servant_data.json`
  exactly. Melusine 11/12/13 → 1/2/3, Mash 20 → 3, Artoria 11 → 2, U-Olga
  11 → 2; the pb round-trips set/unset with `HasField("ascension")`.
- **Corrections while implementing:**
  - `COSTUME_ID_MIN` moved from `pipeline.py` to `servant.py` so `game_data.py`
    can share it; `ASCENSION_STAGE_MIN/MAX` live next to the limitCount map in
    `skill.py`.
  - The JP game-data file lists 122 servants (a few have no released costumes),
    not the 119 with costumes in `basic_servant`; the CLI logs the file's
    servant count.
  - The JSON output carries `"ascension": null` for unset costumes (dataclass
    serialization), while the pb only sets the field when resolved, so
    `HasField` stays meaningful.

---

# Code review: remove unnecessary protos and code

- **Status:** implemented and verified
- **Scope:** `protos/fga_data_parser/*.proto`, `src/fga_data_parser/`
  (`skill.py`, `servant.py`, `pipeline.py`, `pb.py`, `cli.py`, `game_data.py`),
  `tests/`, `release.yml`, `AGENTS.md`, `.gitignore`, `pyproject.toml`, `docs/`

## Review findings

Reviewed `master...feat/handle-ascension` (19 commits, +2363/−110). The branch is
based on current master, 189 tests pass and ruff is clean. The svtId row filter,
the sprite `"3"` → `"4"` copy, the `optional` transform ascension and the chain
resolution with cycle detection are correct and documented.

Issues worth addressing regardless of the trims:

1. **Strict failures on upstream data can break the daily release** —
   `_gate_stages` raises for any ascension gate figure other than 3 and
   `ascension_stage` for any limitCount outside 0–4. One new servant fails the
   whole run (all regions, all `.pb` files). **Decision: keep failing loudly**
   (same policy as the strict enums) and document that the release can hard-fail
   on new game data.
2. **Breaking semantic changes ship without a consumer-facing note** — `locked`
   changes from limitCount 0–4 to stage 1–4 and gate 3 expands to `[3, 4]`,
   `TransformDetail.ascension` goes from `0` to unset and `commands`/`status`
   gain a `"4"` key. The consuming app must update in lockstep; note it in the
   PR/release description.
3. **`displaced` can hide the base kit while the gated kit is still
   unlock-gated** — `_apply_displacements` ignores `unlock_ascension`, so a gated
   entry with gate stage 3 and `unlock_ascension` 4 would displace the base at
   stage 3 while itself being unavailable until stage 4. Not hit by current
   data; solved by moving the rule to the consumer (see trim 2).
4. **Silent defaults in `_build_costumes`** — `raw.get("id", 0)` and
   `battleCharaId` default 0 contradict the strict parsing used elsewhere and
   emit costumes that join to nothing.
5. **Docs/UX gaps** — `--game-data` is missing from README's flag table and the
   checkout is only documented in AGENTS. Removed with trim 3.
6. **Smaller nits** — `condition["condNum"]` raises `KeyError` instead of a
   clear `ValueError`; the availability formula is documented on `locked`
   instead of the `Skill` message; the `TransformDetail.ascension` comment
   carries leftover prose; `COSTUME_ID_MIN` and the stage constants live in
   different modules; this plan's earlier sections are stale
   (`_ASCENSION_GATE_LIMIT_COUNTS`, "stage is a limitCount 0–4", unlock
   `0/1/3` vs the implemented `1/2/3`, a `Costume` without `ascension`).

Trim candidates and decisions:

1. **Flatten `SkillLocked` to `repeated int32` — decided yes.** The stage space
   is already partitioned (`COSTUME_ID_MIN`), the docs say 0 is never a real
   stage, and every consumer check is membership. Removes the message, the
   dataclass, `_skill_locked_message`, `_stage_lock`, `_stages` and makes every
   test assertion a plain list. Wire-breaking, but the branch already breaks
   wire semantics.
2. **Drop `displaced` — decided yes.** It is a pure function of the siblings'
   `locked` lists grouped by `num`; the client derives it. Removes the proto
   fields, `_apply_displacements` and five tests, and prevents issue 3 by
   construction.
3. **Remove the `Costume.ascension` slice — decided yes.** Purely descriptive
   per the docs, and it costs `game_data.py`, the `--game-data` argument and
   hard runtime dependency, the CI clone step, `_resolve_costume_ascension`, 8
   tests and ~80 doc lines. `Costume` returns to the approved shape
   (`id`, `battle_chara_id`, `short_name`, `costume_collection_no`).
4. **Doc duplication — trim.** The stage table, lookup, displacement rule and
   affected-servants table exist in both `docs/fga_data_parser.md` and
   `docs/servant_ascension.md` (and partly here). Keep format/decisions in the
   former, evidence/queries in the latter.
5. **Duplicate transform tests — trim.** `test_skill.py` and `test_pipeline.py`
   cover the same two transform behaviors at both layers; keep the unit ones.

## Fix plan

1. **Protos**
   - `common.proto`: delete `SkillLocked`; `Skill.locked` becomes
     `repeated int32 locked = 8;`; delete `displaced = 9`; keep
     `unlock_ascension = 10`. Move the availability formula to the `Skill`
     message and add the client-side displacement derivation. Clean the
     `TransformDetail.ascension` comment.
   - `servant.proto`: `NoblePhantasm.locked` becomes `repeated int32 locked = 6;`;
     delete `displaced = 8`; drop `Costume.ascension`.
2. **`skill.py`** — delete `SkillLocked`; `Skill.locked: list[int]` and the
   `Skill.create` parameter become ints; delete `Skill.displaced`; delete
   `ASCENSION_STAGE_MIN/MAX` (only the removed resolver used them); move
   `COSTUME_ID_MIN` here next to the stage constants.
3. **`servant.py`** — delete `NoblePhantasm.displaced`, `Costume.ascension` and
   `COSTUME_ID_MIN`.
4. **`pipeline.py`** — delete `_apply_displacements`, `_stage_lock`, `_stages`,
   `_resolve_costume_ascension`; `_equip_costume_locks` returns sorted stage
   ints and reads `condNum` with a clear `ValueError`; `_build_costumes` parses
   `id`/`battleCharaId` strictly; `build_servants` keeps
   `raw_basic_servants` but loses `costume_bases`.
5. **`pb.py`** — pass `locked` straight through; drop `_skill_locked_message`
   and the `Costume.ascension` handling.
6. **Delete `game_data.py` and `tests/test_game_data.py`**; `cli.py` loses
   `--game-data` and the `load_costume_bases` call.
7. **Config** — `release.yml` loses the game-data checkout (keep
   `basic_servant*.json` in `DATA_FILES`); revert the `fgo-game-data` entries in
   `AGENTS.md`, `.gitignore` and the `pyproject.toml` ruff exclude.
8. **Tests** — flat stage lists everywhere; delete the displacement and costume
   ascension cases and the duplicate transform cases in `test_pipeline.py`;
   `test_cli.py` drops the game-data fixture and the `ascension` assertion;
   `test_pb.py` drops `displaced`/`HasField("ascension")` on costumes.
9. **Docs** — rewrite the availability section for the client-side rule, remove
   every game-data and `Costume.ascension` reference, trim the duplication, and
   note in the robustness rules that unknown stage gates fail the release.
10. **This plan** — mark the flatten/drop/remove follow-up implemented and keep
    the stale earlier sections as history.

## Behavior changes from the review fixes

- `locked` on skills and NPs becomes a flat list of stage ints (1–4, 11+),
  same values as before.
- `displaced` disappears from skills and NPs; consumers derive it per slot.
- `costumes[]` keeps `id`/`battle_chara_id`/`short_name`/`costume_collection_no`
  and loses `ascension`; the parser no longer reads `fgo-game-data` or accepts
  `--game-data`.
- Nothing else changes: `unlock_ascension`, `transform.ascension`, `assets`,
  mystic codes and craft essences stay as verified above.

## Verify

1. `uv run python scripts/generate_proto.py`
2. `uv run pytest`
3. `uv run ruff format .` + `uv run ruff check .`
4. Smoke run `uv run fga-data-parser --regions JP` without a game-data checkout,
   then jq spot-checks on `servant_data.json`:
   - 4000100 — 2512650 `locked = [3, 4]`; no `displaced` key.
   - 205000 — 2281675 `locked = [3, 4]`, transform ascension 2.
   - 304800 — 888575 `locked = [3, 4, 13]`; costumes 11/12/13 with figure ids
     and no `ascension` key.
   - 800100 — 459550 `locked = [12, 13]`; 2476450 `locked = [17]`.
   - 100100 — `unlock_ascension` 1/2/3; costume 11 → 100130.
5. `uv run fgo-translate` once, to confirm the new key shape still builds.

## Notes

- **Verification result:** proto bindings regenerated, 176 tests pass, ruff
  format/check clean, and the JP smoke run works without any game-data
  checkout. `locked` is a flat stage list (`[3, 4]`, `[3, 4, 13]`, `[17, 19,
  20]`), no `displaced` key remains, and `costumes` keeps only
  `id`/`battle_chara_id`/`short_name`/`costume_collection_no`.
- **Deviations from the fix plan:**
  - `_required_int` moved into `pipeline.py` rather than staying in the removed
    `game_data.py`; the stricter costume parsing also checks
    `costumeCollectionNo`.
  - `Skill.create`/`Skill.locked` now take `list[int]` directly, so the
    `_skill_locked_message` helper and the `SkillLocked` dataclass are gone.
  - `docs/servant_ascension.md` loses the game-data snapshot row, the
    `mstSvtCostume` field table, the costume-base section and edge case 20; the
    re-check queries now use flat stage ints.
- The earlier sections of this plan are kept as history; where they mention
  `displaced`, `Costume.ascension`, `SkillLocked` or the game-data checkout, this
  follow-up supersedes them.

---

# Follow-up: restore the costume ascension binding (T3 reverted)

- **Status:** implemented and verified
- **Scope:** `src/fga_data_parser/game_data.py`, `cli.py`, `pipeline.py`,
  `servant.py`, `pb.py`, `protos/fga_data_parser/servant.proto`, `tests/`,
  `release.yml`, `AGENTS.md`, `.gitignore`, `pyproject.toml`, `docs/`

## Why

The consumer needs `costumes[]` **and** the ascension each costume's appearance
is tied to. The review's T3 removed the whole slice as descriptive-only; that
decision is reversed. T1 (flat `int32` `locked`) and T2 (no `displaced`) stay as
implemented.

## Decisions

- **The game-data checkout is required again.** A missing
  `fgo-game-data/master/mstSvtCostume.json` raises with the clone hint, so CI can
  never ship costumes without the binding.
- **Restore the costume slice only**: no `displaced`, `locked` stays a flat stage
  list, unknown stage gates keep failing loudly.

## Plan

1. Restore `src/fga_data_parser/game_data.py` and `tests/test_game_data.py` from
   `HEAD`; import `COSTUME_ID_MIN` from `skill.py` (its new home).
2. `cli.py`: `--game-data` (default `./fgo-game-data`), `load_costume_bases`
   before the region loop, `costume_bases` passed to `_parse_region` and
   `build_servants`, load log line.
3. `pipeline.py`: `build_servants(..., costume_bases=None)`,
   `_build_costumes(basic_servant, bases)`, `_resolve_costume_ascension` (stage
   1–4, costume-id chains, unknown/cycle/out-of-range errors). Keep the strict
   `_required_int` costume parsing.
4. `servant.py`: `Costume.ascension: int | None = None`.
5. Proto: `optional int32 ascension = 5;` on `Costume` (drop `reserved 5`),
   comment restored; regenerate bindings.
6. `pb.py`: set `ascension` only when not `None`, so `HasField` means resolved.
7. Tests: costume `HasField("ascension")` round-trip; pipeline direct value,
   unset, chain, unknown target, cycle, out-of-range, no map; CLI game-data
   fixture + `--game-data` + `ascension` in the costume assertion.
8. Config: release-workflow checkout step, `AGENTS.md` (overview, never-commit
   rule, commands, layout, ruff exclusion, CI note), `.gitignore`, ruff exclude.
9. Docs: restore the data-flow block, `costumes[id].ascension` lookup, Costumes
   paragraph, schema bullet and the required-checkout robustness rule in
   `docs/fga_data_parser.md`; restore the fgo-game-data snapshot row, the
   `mstSvtCostume` field table, the "Costume ascension bases" section, edge case
   20 and the `G` re-check queries in `docs/servant_ascension.md`.
10. Verify: `generate_proto.py`, `pytest`, `ruff check`/`format --check`, JP
    smoke run with the checkout, jq check that `costumes[]` carries `ascension`
    only where the JP master has a base, and `fgo-translate` still builds.

## Expected output

- `costumes[]` rows gain `ascension` again: 66 of 153 JP costumes (25 at 1, 32
  at 2, 8 at 3, one chain), 52 CN, 46 TW/KR, 44 NA; all others omit it.
- `locked` remains a flat stage list and no `displaced` key returns.
- The parser again requires the fgo-game-data JP checkout.

## Notes

- **Verification result:** bindings regenerated, 185 tests pass, ruff
  format/check clean. The JP smoke run logs `Loaded costume ascension bases for
  122 servants` and emits 66 JP costumes with `ascension` (25 at 1, 32 at 2,
  9 at 3 after the Mash chain), matching the earlier snapshot; Melusine
  11/12/13 → 1/2/3, Mash 20 → 3, and all other costumes omit the key. The
  `fgo-translate` run still builds.
- **Restore choices:** `game_data.py` now imports `COSTUME_ID_MIN` from
  `skill.py`; `ASCENSION_STAGE_MIN/MAX` came back in `skill.py` for the chain
  resolver. The review's stricter costume-row parsing is kept. T1 (flat
  `int32` `locked`) and T2 (no `displaced`) are untouched.
