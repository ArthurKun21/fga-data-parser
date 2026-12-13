# Ascension- and costume-aware skill/NP availability (`Skill.ascensions` / `Skill.costumes`)

- **Branch:** `feat/data/update-handle-ascension-and-costume-ascension`
- **Status:** approved plan, ready for implementation
- **Scope:** `protos/fga_data_parser/common.proto`, `servant.proto`, `src/fga_data_parser/{skill,servant,pipeline,pb,utils,cli}.py`, `tests/`, `docs/fga_data_parser.md`, `README.md`

## Context

FGA resolves a servant's skills by ascension/costume, but `servant_data` only records which
*gates* a skill has (`Skill.locked`). Three things are missing: the ascension a skill unlocks
at, the fact that a gated skill *replaces* its ungated slot sibling (U-Olga Marie's kit swaps
at the 3rd ascension and the 4th follows), and a costume key that joins `assets.*.costume`.
Transform targets also carry the game's internal `limitCount` rather than the ascension the
asset maps use.

## How Chaldea does it (`/tmp/chaldea`, read-only)

- One flat skill list. Unlock ascension = `condLimitCount` per skill; ascension/costume gates
  = `equipWithTargetCostume` release conditions (`skill_tab.dart:21`, `skill.dart:1196`).
- The per-form swaps (U-Olga, Melusine, Ptolemaios, Mash) are **not derived** — they come
  from a hand-maintained hide-list (`ConstData.svtLimitHides`, `const_data.dart:181`, used in
  `battle_utils.dart:547`) shipped in Chaldea's own dataset.
- `Servant.limitCountToDispLimitCount` = `{0:1, 1:2, 2:2, 3:3, 4:4}` and
  `BattleUtils.limitCountToStage` = `{0:1, 1:2, 2:2, 3:3, 4:3}` are the internal →
  ascension / sprite-stage mappings.
- Costume ids ↔ `battleCharaId` come from Atlas lore data (`profile.costume`).

**Consequence:** Chaldea's hide-list is fully reproducible from Atlas data with one rule
(Design §3). Checked against its list for all four non-trivial servants — identical.

## Raw-data facts (verified in cached `nice_servant.json`, JP, 491 servants)

- **Ascension numbering.** Internal `limitCount` 0–4 vs the four asset keys: ascension
  1 → `0`, 2 → `1,2`, 3 → `3`, 4 → `4`. Evidence: Melusine's skill text
  「第1・第2段階の姿の時…第3段階の姿に変貌」 with `SetLimitCount: 3`; U-Olga's
  `ascensionAdd` name/attribute overrides keyed `3` and `4`; `ascensionAdd.lvMax`
  `{0:50, 1:60, 2:70, 3:80, 4:90}`. "4th follows 3rd" falls out of this.
- **Unlock threshold = skill-level `condLimitCount`** (always equal to the own-id
  `skillSvts` row, 0 mismatches). 1,769 of 1,812 skills are 0/1/3 for nums 1/2/3, **but 29
  servants use `4` on skill 3 (unlocks at final ascension)** and Mash uses `0` on skill 2 and
  `2` on skill 3. So the plan reads the data instead of hardcoding "skill N at ascension N".
- **Gates.** `equipWithTargetCostume condNum`: below 11 = ascension gate (only value seen:
  `3`), 11+ = costume id. Only **5 servants** have any: 800100 (12,13,17,18,19,20), 304800
  (3,13), 205000 (3), 4000100 (3, skills only), 306200 (3, NPs only).
- **NPs** carry no `condLimitCount` (gates only). NP `num` is 1 except 9 special entries
  (Mash `8`; NP-type-change `97`/`98`), which resolve as ordinary ungated slots.
- **Assets.** `faces.ascension` == `charaGraph.ascension` keys = `1,2,3,4` on all 479
  playable servants. `commands.ascension` and `status.ascension` are `1,2,3`
  (battle-sprite stages; ascension 4 reuses stage 3) — **asset maps stay verbatim (user
  decision)**; the mapping is documented. `faces.costume` keys == `charaGraph.costume` keys;
  121 servants have costumes.
- **Costume id ↔ battleCharaId is not in `nice_servant.json`**: no `costume`/`profile` key,
  `voicePrefix.costume` is a voice index, and there is no formula (Mash 18 → 800151).
  Source: `export/JP/nice_servant_lore.json` →
  `profile.costume[battleCharaId] = {id, battleCharaId, …}` (Atlas API
  `schemas/nice.py`, `NiceLore.costume`). `nice_equip_lore.json` is not needed — craft
  essences have no stage-gated skills.
- **Transforms** (10 functions on 8 servants; `svals[0]` constant across levels):
  `SetLimitCount` 3 (205000 forward, 304800), 1 (205000 back), 0 with
  `UseUserSpecifiedLimitCount: 1` (Prelati pair), absent (1002000/1002100 and the NP
  transforms).

## Design

1. **Canonical stage keys = asset keys.** Ascensions are the keys of
   `assets.faces.ascension` (fallback `1..4`); costumes are the keys of
   `assets.faces.costume` (battleCharaId). No asset map is modified.
2. **`Skill.ascensions` / `Skill.costumes`**, and the same two fields on `NoblePhantasm`:
   sorted lists of the stages in which the entry is usable.
3. **Resolution rule**, per slot (`num`), applied identically to skills and NPs:
   - an ascension gate `k` applies to every ascension whose max limitCount is ≥ `k`
     (`{1:0, 2:2, 3:3, 4:4}`), so gate 3 covers 3 **and** 4;
   - a costume gate applies to that costume id;
   - a gated entry is usable exactly where one of its gates applies;
   - an ungated entry is usable wherever it is unlocked (`condLimitCount`) **and no slot
     sibling is gated there**;
   - costumes count as max ascension (a costume replaces the final-ascension sprite), so
     thresholds are not applied to them.
4. **`locked` stays** as the raw-gate view (its costume side is still the costume id); the
   new lists are the resolved view. No change to how locks are collected.
5. **`TransformDetail.ascension`** becomes the same 1–4 ascension key
   (`{0:1, 1:2, 2:2, 3:3, 4:4}`); `0` = the transform leaves the ascension
   (`UseUserSpecifiedLimitCount == 1` or no `SetLimitCount`). Only Ptolemaios'
   back-transform changes (1 → 2). A self-transform is followed by resolving the skills of
   `transform.ascension`; other-id targets remain alternate forms.
6. **Costume map from the JP lore export**, downloaded once per run (cached as
   `nice_servant_lore.json`; root `*.json` is gitignored and the release workflow's
   `nice_servant*.json` cache glob already matches it) and reused for every region — costume
   ids are region-independent master data and JP is the superset. It is decoded item by item
   (size could not be measured in plan mode, only that it exceeds 10 MB), keeping memory
   flat. A costume gate with no lore entry raises `ValueError`, matching the strict-enum
   philosophy.
7. Mystic-code skills get empty lists.

**Expected outputs (JP spot-checks)** — `ascensions` / `costumes`:

| Servant | Entry | ascensions | costumes |
|---|---|---|---|
| 100100 | skills num 1 / 2 / 3 | `[1,2,3,4]` / `[2,3,4]` / `[3,4]` | `[100130]` each |
| 102200 | 212450 (num 3, cond 4) | `[4]` | — |
| 4000100 | 2516650 / 2517450 / 2518650 (base) | `[1,2]` / `[2]` / `[]` | `[4000130]` |
| 4000100 | 2512650 / 2513450 / 2514650 (gated 3) | `[3,4]` | `[]` |
| 304800 | 888550 (base S3) / 888575 | `[]` / `[3,4]` | `[304830,304840]` / `[304850]` |
| 304800 | NP 304801 / 304802 | `[1,2]` / `[3,4]` | `[304830,304840]` / `[304850]` |
| 205000 | 2281650 / 2281675; NP 205001 / 205002 | `[]` / `[3,4]`; `[1,2]` / `[3,4]` | — |
| 306200 | NP 306201 / 306202, 306204 | `[1,2]` / `[3,4]` | — |
| 800100 | 1000, 2000 (base; 133000 → `[2,3,4]`) | `[1,2,3,4]` | `[800130,800160,800170]` |
| 800100 | 236000 | `[3,4]` | `[800130,800160,800170]` |
| 800100 | 459550, 457000, 460250, 744450, 2162350, 970660, 2476450, 2550, 133550 | `[]` | their gate costumes, e.g. `[800140,800150]`, `[800140,800150,800151]`, `[800190,800200,800210]` |
| 800100 | NPs 800101, 800104 / 800105+800106 / 800107 / 800196 / 800197 | `[1,2,3,4]` / `[]` / `[]` / `[]` / `[]` | base 3 / `[800140,800150]` / `[800190,800210]` / `[800151]` / `[800200]` |
| 800100 | NP 800108 (num 8) | `[1,2,3,4]` | all 9 costumes |
| mystic codes | every skill | `[]` | `[]` |

Transforms after normalization: 2281650 → 3, 2281675 → **2**, 888550 → 3, all others → 0.

## Implementation

1. **Plan file** → `plans/ascension-and-costume-skill-availability.md` (this document).
2. **Verify the lore export first.** It could not be fetched in plan mode. `curl -sI` for the
   size, then inspect the cached file with jq: confirm `profile.costume` shape and that its
   map keys are the battleCharaIds. Record the size here and in the docs.
3. **Protos.**
   - `common.proto` `Skill`: `repeated int32 ascensions = 9;` and
     `repeated int32 costumes = 10;` with comments tying them to
     `ServantAssetGroup.ascension` / `.costume` keys and to the resolution rule; note on
     `locked` that its costume side is the Atlas costume id.
   - `common.proto` `TransformDetail.ascension`: comment → ascension 1–4, 0 = unchanged.
   - `servant.proto` `NoblePhantasm`: `repeated int32 ascensions = 8;`,
     `repeated int32 costumes = 9;`.
   - Regenerate: `uv run python scripts/generate_proto.py`.
4. **`skill.py`.** `Skill.ascensions` / `Skill.costumes` (`list[int]`, default empty).
   `Skill.create` gains the two keyword params (documented in Args). Add
   `LIMIT_COUNT_ASCENSION = {0: 1, 1: 2, 2: 2, 3: 3, 4: 4}`; `_transform_function` sets
   `ascension` to 0 when `UseUserSpecifiedLimitCount == 1` or `SetLimitCount` is absent, else
   the mapped ascension.
5. **`servant.py`.** `NoblePhantasm.ascensions` / `.costumes`.
6. **`pipeline.py`** (pure transforms, existing style).
   - `ASCENSION_MAX_LIMIT_COUNT = {1: 0, 2: 2, 3: 3, 4: 4}` next to
     `EQUIP_WITH_TARGET_COSTUME`.
   - `build_costume_ids(lore_servants) -> dict[int, dict[int, int]]` — servant id → costume
     id → battleCharaId.
   - `_servant_stages(raw_servant, costume_ids)` — ascension keys from
     `extraAssets.faces.ascension` (fallback `[1,2,3,4]`) and the servant's costume map
     restricted to its `faces.costume` keys; raises when a costume gate has no lore entry.
   - `_resolve_stages(entries, *, ascensions, costumes, unlocks)` — the rule in Design §3,
     shared by skills and NPs; gate sets are read from each entry's existing `locked`.
   - `_parse_skills(..., ascensions=(), costumes=None)` passes skill-level `condLimitCount`
     as the unlock threshold; `_build_nps(raw_nps, *, ascensions=(), costumes=None)` uses
     threshold 0.
   - `build_servants(raw_servants, *, region="JP", costume_ids=None)`.
7. **`utils.py`.** `iter_json_array(file_path)` — yields the items of a JSON array one at a
   time via `json.JSONDecoder.raw_decode` (stdlib; the one place `json` is used instead of
   jiter, commented why). Non-array or malformed input raises `ValueError`.
8. **`cli.py`.** `SERVANT_LORE_URL`; `_load_costume_ids(output_dir, *, force)` downloads
   through `download_data` **in the `cli` namespace** (so the test stub keeps working) and
   returns `build_costume_ids(iter_json_array(...))`; `main` calls it once before the region
   loop and passes the result to `_parse_region` → `build_servants`.
9. **Tests.**
   - `test_pipeline.py`: plain servant (nums 1/2/3 → `[1,2,3,4]`/`[2,3,4]`/`[3,4]`,
     costume listed on every skill); `condLimitCount 4` → `[4]`; U-Olga-shaped swap incl.
     base S3 → `[]`; Melusine-shaped `[3, costume 13]`; Mash-shaped costume kits with base
     skills excluded; gate 3 covering ascension 4; ascension keys taken from
     `faces.ascension` + fallback; Elisabeth-shaped NPs; Mash-shaped costume NPs; unmapped
     costume gate → `ValueError`; mystic code → empty; transform `SetLimitCount 1` → 2 and
     `UseUserSpecifiedLimitCount` → 0. The four existing gated-skill/NP tests pass a
     `costume_ids` map.
   - `test_skill.py`: `create_skill` passes the new params through; defaults are empty;
     transform normalization cases.
   - `test_pb.py`: `make_skill` / `make_servant` fixtures gain non-empty lists; round-trip
     asserts incl. the empty default and the updated transform value.
   - `test_utils.py`: `iter_json_array` on compact and indented arrays, nested arrays inside
     items, non-array → `ValueError`.
   - `test_cli.py`: fixture gains `nice_servant_lore`; assert it is requested once for JP+NA
     and that costume ids reach both regions' output.
10. **Docs.** `docs/fga_data_parser.md`: data flow gains the lore export; new section
    "Ascensions, costumes and stage availability" with the facts above, the rule, the
    expected-output table, the `commands`/`status` 1–3 sprite-stage note (maps verbatim) and
    the transform normalization; update the "Form/costume-gated skills and NPs",
    "transformServant svals" and schema-decisions parts; future idea — craft-essence MLB
    skill gating (`condLimitCount 0/4`). `README.md`: one clause on the lore export.

## Verify

1. `uv run python scripts/generate_proto.py` after the proto edits.
2. `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`.
3. Smoke run `uv run fga-data-parser` (cold cache downloads the lore export) and check
   `servant_data.json` against the expected-output table, plus:
   - only the 5 gated servants have an entry whose `ascensions` differs from its
     `condLimitCount` default or a non-empty difference in costumes across slots;
   - every `ascensions` value is a key of that servant's `assets.faces.ascension`, every
     `costumes` value a key of `assets.faces.costume`;
   - `assets` blocks are identical to the previous output (maps untouched);
   - parse `servant_data.pb` and compare the lists for Mash and Melusine against the JSON;
   - mystic-code skills carry empty lists.
4. Re-run to confirm the cached lore file is reused and the output is byte-identical.

## Notes

- Per AGENTS.md: never commit, never stage — the user reviews and commits.
- Generated `*_pb2.py` / `*_pb2.pyi` stay gitignored; regenerate after any `.proto` change.
- No workflow change needed (cache glob already matches).
- Deliberately not modelled: quest-gated skills (`condQuestId`), rank-up choice within a
  slot, and NP swaps done by skills other than `transformServant` (e.g. Mash's 800108).

## Implementation notes

**Lore export verified (step 2).** `export/JP/nice_servant_lore.json` is 96,165,697 bytes
(~92 MB, vs 70 MB for `nice_servant.json`), the same 491 servants, every one with a
`profile`. `profile.costume` is keyed by the `battleCharaId` string and holds
`{id, costumeCollectionNo, battleCharaId, name, shortName, detail, priority}`: 154
costumes on 120 servants, matching Chaldea's dataset. It resolves every costume gate in
all five regions.

**Deviations from the plan above** (same output, simpler code):

1. **No streaming decoder.** The plan hedged against an unknown file size with
   `iter_json_array`. At ~92 MB the export is the same size class as the `nice_servant.json`
   the CLI already loads whole, so `read_data` is used and `utils.py` / `test_utils.py` are
   untouched.
2. **Resolution lives in `build_servants`.** Instead of threading `ascensions` / `costumes`
   through `_parse_skills` and `_build_nps`, `build_servants` calls `_resolve_stages` on
   the built `Servant` (NPs have no unlock threshold; skills use their `condLimitCount`).
   The two builders are unchanged apart from passing empty lists to `Skill.create`, and
   mystic-code skills stay empty without a special case.
3. **Costumes are keyed by asset key, not costume id.** `_servant_stages` returns
   `costume asset key -> costume id`, with `None` for an asset the lore export lists no
   costume for. Found on real data: Hyde (600710) carries its base servant Jekyll's costume
   assets, but the lore registers the costume under Jekyll (600700) only. Keying by asset
   key keeps that costume listed for Hyde's skills, and the id is still what gates test.
4. **Gates are read off `locked`** rather than re-scanning the raw data, so lock collection
   is untouched and the two views cannot disagree.

**Findings on real data.**

- The expected-output table and every transform value above match the JP output exactly.
- CN's Typhon Ephemeros (2801100) has an ascension-gated skill-3 variant that JP does not
  have yet; the rule handles it like U-Olga Marie's kit.
- Melusine's costumes 11/12 are her 1st/2nd-ascension looks as dresses and 13 the dragon
  look, which is exactly why her transform skill is usable in 11/12 and not 13.

**Verification.**

- `uv run pytest`: 185 passed (161 before, +24). `ruff check` / `ruff format --check` clean.
- Full five-region CLI run with a cold lore cache: ~10 s. A second run is byte-identical
  for all four JP outputs.
- Against the pre-change output: `assets` identical on all 479 servants, and the only value
  change outside the new fields is Ptolemaios' back-transform (`1 → 2`).
- Protobuf and JSON agree on `ascensions` / `costumes` for all 2,516 skill and NP entries.
- Invariants on all five regions: stage lists are subsets of the servant's own asset keys,
  and outside the gated servants every skill lists exactly the ascensions its
  `condLimitCount` unlocks and every costume asset.
- Size: `servant_data.pb` +1.0 % (1,732,653 → 1,749,851 bytes), `servant_data.json` +7.9 %
  (3,465,899 → 3,738,893 bytes); `mystic_code_data.pb` unchanged.

## Follow-up: JP servants come from the lore export

Step 8 above had JP download both exports — `nice_servant.json` for its servants and
`nice_servant_lore.json` for the costume ids: 166.2 MB fetched, parsed and cached to serve
70 MB of servant data. The lore export turned out to be the plain export plus one key, so JP
now reads the lore export only. `_load_costume_ids` is superseded by `_load_lore`. The
knowledge lives in `docs/fga_data_parser.md` ("The lore export is the plain export plus
`profile`").

**Facts** (verified on the JP exports): the same 491 servants in the same order; every
servant minus `profile` equals its plain counterpart, with byte-identical compact
serializations; `profile` is the only added key (on all 491) and holds `comments`,
`costume`, `cv`, `illustrator`, `stats`, `voices` — 26.1 MB of the 96.2 MB file, 23.1 MB of
it voice lines. Upstream writes both files in one pass from the same objects (`dump_svt` in
the API's `app/tasks.py`; the plain file is the lore model with `exclude={"profile"}`).

**Design** (`cli.py` only — no schema, proto, model or pipeline change):

- `_load_lore` downloads and reads `nice_servant_lore.json` once and builds the costume id
  map and, when JP is requested, the JP servants. `_parse_region` takes them prebuilt and
  skips the `nice_servant` download for JP; the other regions are untouched.
- JP's servants are built inside the loader, so the raw document is freed before any other
  region is parsed, whatever the `--regions` order — and only when JP is requested, so
  `--regions NA` still sidesteps a JP-only strict-parse failure. `profile` is dropped once
  the costume map exists.
- Outputs stay byte-identical. `release.yml` needs no change (its cache glob still
  matches); an old cached `nice_servant.json` is left on disk, unread.

**Steps:** baseline hashes and timing → docs and README → `cli.py` → `test_cli.py` (JP
fixture without `nice_servant`, both region orders, JP not requested) → ruff → verify.

**Verification.**

- `uv run pytest`: 187 passed (185 before, +2). `ruff check` / `ruff format --check` clean.
- Data per cold run: JP servants 166.2 → 96.2 MB (−70.0 MB, −42 %).
- All 18 outputs (JP plus the four other regions) are byte-identical to the pre-change run —
  after warm-cache runs, an interleaved before/after comparison and a cold network run.
- Verbose log and a cold JP run: three requests — `nice_servant_lore.json`,
  `nice_mystic_code.json`, `nice_equip.json` — and no `nice_servant.json`. A JP run in a
  directory without it succeeds and creates none.
- Interleaved before/after, warm cache, medians of three pairs: CPU 5.10 → 3.51 s (JP only)
  and 14.24 → 9.63 s (all regions); peak RSS ~0.4 GB either way.
- `fgo-translate` on the old and the new outputs: identical `fgo_translate.json` / `.pb`;
  the tracked `overwrite_translations.json` untouched.

## Follow-up: costumes carry their ascension tie and kit (`Servant.costumes`)

**Context.** The entry side of stage availability is done (`Skill`/`NoblePhantasm.ascensions` /
`costumes`), but there is no costume side: a costume exists only as a key of
`assets.*.costume`, its Atlas costume id is discarded once gates are resolved, and nothing says
which ascension *form* a costume has or what a transform does to it. Two costume cases are
therefore only discoverable by scanning every skill: Mash 800100 (each costume brings its own
kit) and Melusine 304800 (costumes are ascension forms, and her skill 3 turns a costumed
Melusine into the plain 3rd ascension). **User decisions:** `ascensions` is the kit tie derived
from Atlas data, not the look; each costume also lists its skill/NP ids.

**Scope:** `protos/fga_data_parser/servant.proto`, `src/fga_data_parser/{servant,pipeline,pb}.py`,
`tests/{test_pipeline,test_pb,test_cli}.py`, `docs/fga_data_parser.md`, `README.md`.

### How Chaldea does it (`/tmp/chaldea`, read-only)

- **A costume is a stage, not an ascension.** Ascensions (limitCount 0–4) and costumes (their
  `battleCharaId`; the small costume id is an alias) share one integer stage:
  `Servant.getLimitName` (`lib/models/gamedata/servant.dart:708-713`) calls anything below 10
  an ascension and everything else a costume, and `getAscended` (`:715-736`) resolves
  per-stage overrides costume map → ascension map → base. No code maps a costume to an
  ascension or reads `mstSvtCostume`.
- **Kit per stage** = grouped skills minus the hand-maintained `svtLimitHides` rows whose
  `limits` contain the stage (`lib/app/battle/utils/battle_utils.dart:547-571`). The rows list
  ascensions and costumes side by side — Melusine `[0,1,2,11,304830,12,304840]` vs
  `[3,4,13,304850]` — so the form tie exists in Chaldea only as curated data, and it predates
  Mash's costume 20, which the gates put in the Paladin kit.
- **A transform overwrites the stage.** `BattleServantData.transformAlly`
  (`lib/app/battle/models/svt_entity.dart:1426-1436`) sets
  `playerSvtData.limitCount = svals.SetLimitCount` unless `UseUserSpecifiedLimitCount == 1`,
  then rebuilds skills/NP through the same filter. The costume stage is replaced by a plain
  ascension; there is no costume-specific branch.
- **Not used:** `mstSvtCostume.script.supportBaseLimitCount` (the look's ascension — 1/2/3 on
  Melusine's costumes 11/12/13; present on 66 of 156 costumes) is not served by the Atlas API
  (no raw endpoint; `profile.costume` has no `script`) and Chaldea does not read it.

### Raw-data facts (verified on the cached exports)

- `profile.costume` lists 154 costumes on 120 servants — exactly the `faces.costume` asset
  keys. The output has 155: Hyde 600710 carries Jekyll's costume asset 600740, which the lore
  registers under 600700 only.
- The costume id spaces are split: `SkillLocked.costume` and the stat/passive overrides are
  keyed by the small costume id (`ascensionAdd.overwriteClassPassive.costume` = `{"17","19","20"}`
  for Mash), while assets, `Skill.costumes`, `voicePrefix` and `individuality` use
  `battleCharaId`. Today the parser keeps the link only long enough to resolve gates.
- Gate resolution already encodes the tie. Gated entries usable per stage — Melusine:
  ascensions 1–2 and costumes 304830/304840 → none; ascensions 3–4 and costume 304850 → skill
  888575 + NP 304802. U-Olga 4000100 has the same shape (gated kit at 3–4, none in costume
  4000130). No other servant has both an ascension gate and costumes in JP; CN adds Typhon
  2801100.
- Independent corroboration: Melusine's `ascensionAdd.individuality.costume["304830"]` equals
  her `ascension["0"]` trait list, and `costume["304850"]` equals `ascension["3"]` (= `["4"]`).
- Skill 888550 (usable in 304830/304840 only) transforms with `SetLimitCount: 3` →
  `transform.ascension = 3`.

### Design

1. **`Servant.costumes`**: one `Costume` per `faces.costume` asset key — the same source and
   order as `Skill.costumes` — so the id spaces meet in one object:
   - `battle_chara_id` — asset key; joins `assets.*.costume` and `Skill.costumes`.
   - `costume_id` — Atlas costume id (11+); joins `SkillLocked.costume` and the small-id keyed
     `ascensionAdd` maps. 0 = the lore export lists no costume for the asset (Hyde).
   - `ascensions` — the ascensions in which **the same gated skills and NPs** are usable as in
     the costume. Gates only; unlock thresholds are ignored, as they are for costumes. No
     ascension gate on the servant → `[]` for every costume (the kit does not depend on the
     ascension — most costumes). Mash → `[]` everywhere: her kits swap between costumes and no
     ascension has them.
   - `skill_ids` / `np_ids` — ids of the servant's `skills` / `nps` whose `costumes` hold the
     asset key, in servant order: the costume-first view of the resolved lists. Named `*_ids`
     to tell them from the message-typed `Servant.skills` / `nps`.
2. **A transform needs no schema change.** 888550's target (ascension 3) lies outside costumes
   304830/304840's `[1, 2]`, so the costume no longer applies — the same thing Laplace does by
   overwriting the stage. Documented, not re-encoded.
3. Asset maps stay verbatim; no existing field changes.

**Expected outputs (JP):**

| Servant | `battle_chara_id` (`costume_id`) | ascensions | skill_ids | np_ids |
|---|---|---|---|---|
| 304800 | 304830 (11), 304840 (12) | `[1,2]` | `[886450, 887450, 888550]` | `[304801]` |
| 304800 | 304850 (13) | `[3,4]` | `[886450, 887450, 888575]` | `[304802]` |
| 4000100 | 4000130 (11) | `[1,2]` | `[2516650, 2517450, 2518650]` | `[4000101]` |
| 800100 | 800140 (12) | `[]` | `[457000, 459550, 460250, 744450, 2162350]` | `[800105, 800106, 800108]` |
| 800100 | 800190 (17) | `[]` | `[2476450, 2550, 133550]` | `[800107, 800108]` |
| 600710 | 600740 (0) | `[]` | all 5 skills | `[]` |
| other 117 servants | 141 costumes | `[]` | every skill | every NP |

CN adds 2801100 → 2801130 (11): `[1,2]`.

### Implementation

1. This section.
2. **Protos** — `servant.proto`: top-level `message Costume` (fields 1–5, placed before
   `Servant` like `ServantAssetGroup`) with comments stating each field's key space and the
   tie rule; `Servant`: `repeated Costume costumes = 12;`. Then
   `uv run python scripts/generate_proto.py`.
3. **`servant.py`** — `Costume(Model)` with the five fields, no defaults; `Servant.costumes:
   list[Costume]`, required like `nps` / `skills`.
4. **`pipeline.py`**
   - `_build_costumes(ascensions, costumes, skills, nps) -> list[Costume]`, pure, reusing
     `_split_gates` and `_gated_ascensions`: collect the gates of every locked entry; if none
     is an ascension gate every costume stays untied, otherwise a costume gets each ascension
     whose gated-usable set equals its own. `skill_ids` / `np_ids` read the resolved
     `costumes` lists.
   - `build_servants`: hoist `nps` / `skills` into locals ahead of the two `_resolve_stages`
     calls and pass `costumes=_build_costumes(ascensions, costumes, skills, nps)` to
     `Servant(...)`.
5. **`pb.py`** — `_costume_message`; `_servant_message` passes `costumes=[...]`.
6. **Tests**
   - `test_pipeline.py`: new `test_costumes_list_their_kit` (plain servant: both costumes
     `ascensions == []`, ids mapped, `skill_ids` = all); extend the Melusine-shaped test
     (`(100120, [1,2], [1])`, `(100130, [3,4], [2])`), the U-Olga-shaped one (both `[1,2]`,
     `[1,2,3]`), the Mash-shaped skill test (`100110 → [1]`, `100120 → [2,4]`,
     `100130 → [3]`, all `[]`) and NP test (`np_ids [2,3]` for 100120/100130), and the
     Hyde-shaped test (`costume_id == 0`); new `test_costume_tie_ignores_unlock_thresholds`
     (gated skill with `condLimitCount 4` and gate `[3, 13]` → still `[3,4]`); new
     `test_servant_without_costume_assets_has_no_costumes`.
   - `test_pb.py`: `make_servant()` gains two costumes (one full, one bare with `costume_id`
     0); round-trip asserts in `test_servant_round_trip`; new
     `test_servant_without_costumes_round_trips`.
   - `test_cli.py`: JP `costumes == [{"battle_chara_id": 100120, "costume_id": 12,
     "ascensions": [], "skill_ids": [1, 2], "np_ids": [100101]}]`, NA the same with
     `skill_ids [1]`.
7. **Docs** — `docs/fga_data_parser.md`: in "Ascensions, costumes and stage availability" add
   **Costumes** (what `Servant.costumes` holds, the tie rule, Laplace's stage model, the
   transform consequence, the expected-output table, the two costume-id key spaces) and point
   "Costume ids" at `Costume.costume_id`; add a schema-decisions bullet; extend the costume
   future idea with the small-id keyed stat/passive overrides. `README.md`: one clause on the
   costume list.

### Verify

1. `uv run python scripts/generate_proto.py`; `uv run pytest`; `uv run ruff check .`;
   `uv run ruff format --check .`.
2. Smoke run `uv run fga-data-parser` (all five regions) and check the JSON:
   - `costumes` per servant = the sorted `faces.costume` keys; 155 JP entries, 154 with a
     non-zero `costume_id`;
   - `ascensions` matches the expected-output table in all five regions;
   - for every costume, `skill_ids` / `np_ids` equal the ids of the entries whose `costumes`
     contain the key;
   - with `costumes` removed, every region's output equals the pre-change file; mystic-code
     and craft-essence outputs are byte-identical;
   - `servant_data.pb`: parse it, compare `costumes` for Melusine and Mash with the JSON,
     record the size delta.
3. Append the implementation notes to the plan file (deviations, real-data findings, test
   count, size delta).

### Notes

- Per AGENTS.md: never commit or stage; regenerate the bindings after the proto edit;
  `uv run ruff format .` before finishing.
- Story/NPC costumes that have assets (Mash's 800151, 800200) are listed as before — the list
  mirrors `faces.costume`.
- Still not modelled: the look ascension (`supportBaseLimitCount`) and the costume-keyed
  stat/class-passive/attribute overrides in `ascensionAdd`.

**Implementation notes.** Implemented as planned, no deviations. `_build_costumes` reads the
gates (`_split_gates`) for the tie and the resolved lists for the kit, so the tie never
depends on unlock thresholds.

**Findings on real data.**

- The expected-output table matches JP exactly, and the same ties hold in every region: JP 4
  (Melusine's three costumes, U-Olga's), CN 5 (adds Typhon 2801130), TW/KR/NA 3 (Melusine's).
  Costumes per region: JP 155 on 121 servants (154 with an id — Hyde's asset is the
  exception), CN 138, TW 127, KR 125, NA 120.
- Mash's costume 20 (常夏の水着Ver.03, 800210) is explicit where Chaldea's list is stale: it
  carries the Paladin kit `[2476450, 2550, 133550]` with NPs `[800107, 800108]`. Costume 19
  (800200, the story variant) swaps skill 2 for `970660` and NP 800107 for `800197`.

**Verification.**

- `uv run pytest`: 191 passed (187 before, +4). `ruff check` / `ruff format --check` clean.
- Five-region CLI run on the warm cache: 5.9 s; a second run is byte-identical for all 18
  outputs.
- Against the pre-change output: with `costumes` removed, all five regions are identical;
  every mystic-code and craft-essence output is byte-identical.
- Invariants on all five regions: `costumes` equals the sorted `faces.costume` keys of every
  servant, and `skill_ids` / `np_ids` equal the ids of the entries whose `costumes` list the
  costume.
- Protobuf and JSON agree on `costumes` for all 479 JP servants.
- Size: `servant_data.pb` +0.26 % (1,749,851 → 1,754,467 bytes), `servant_data.json`
  +1.38 % (3,738,893 → 3,790,527 bytes).

## Follow-up: documentation — ascensions, costumes and Laplace

**Context.** Everything the parser knows about ascensions and costumes is spread over
five subsections of `docs/fga_data_parser.md` (`transformServant svals`, "Form/costume-
gated skills and NPs", "Ascensions, costumes and stage availability", "Noble Phantasm
transforms", "Alternate forms") and three plan documents, and all of it describes only the
parser's side. Nothing explains the stage model end to end, teaches a consumer how to use
the fields, or records how Chaldea's battle simulator Laplace handles the same problem —
the reference the design was checked against.

**Decisions (user):** a new document is the single home for the topic and the existing
detail moves out of `fga_data_parser.md`, which keeps a summary and a pointer; the Laplace
part is a section of that document; this plan is recorded here before the docs are
written.

**`docs/ascension_and_costume.md`.** House style: prose wrapped at 80 columns (tables
excepted), `-` bullets with bold lead-ins, tables for enumerable facts, fenced blocks for
JSON and recipes, plain "see docs/…" references. Chaldea is cited by file path and symbol
with line ranges, pinned to commit `99989d0` (cloned).

1. **The short version** — the stage model and its fields in a few bullets.
2. **Concepts** — ascensions vs the internal `limitCount`; the 1–3 battle-sprite stages;
   the three costume ids and which field uses which; one stage at a time (ascension or
   costume); gates vs unlock thresholds; kits and forms.
3. **Where the data comes from** — the exports, the `faces` key sets, `profile.costume`
   and why one JP download serves every region, the `ascensionAdd` costume maps and their
   two key spaces, and what Atlas does not serve (`mstSvtCostume`).
4. **How the parser builds it** — `build_servants` in order, plus a worked Melusine
   example from raw condition to output field.
5. **The rules in detail** — gates (shape, skill vs NP sources, the `npSvts` gotcha,
   `condGroup` semantics, affected servants per region); unlock thresholds; the per-slot
   resolution with its expected-output table; costume ids and the lore link;
   `Servant.costumes` and the kit-tie rule; failure modes and edge cases.
6. **Transforms and alternate forms** — `transformServant` svals; the full inventory (10
   functions on 8 servants); what a transform does to the stage; NP transforms;
   `alternate_forms_id`.
7. **Special servants** — Melusine; Mash with a table of all nine costumes; U-Olga Marie,
   Ptolemaios, Elisabeth; Typhon (CN); Jekyll & Hyde, Prelati, Flora, Aoko.
8. **Output reference** — every stage-related field with its proto number and the meaning
   of empty/0.
9. **Consumer guide** — resolving a stage, following a transform, costume-first lookup,
   sprite-stage fallback, story costumes, regions.
10. **How Chaldea's Laplace handles stages** — one `limitCount` for ascensions and
    costumes; every place it is set; the kit of a stage (grouping, `svtLimitHides`,
    preselection); the other stage-dependent attributes; Chaldea's stage→display
    mappings; `transformAlly` step by step with the Melusine example; where Laplace is
    asymmetric or stale; the other places stages appear (detail tabber, NP-damage
    ranking, faker, upload validation); a mapping table Laplace ↔ `servant_data`.
11. **Verifying the data** — the jq recipes used while writing.
12. **Related reading.**

**`docs/fga_data_parser.md`.** Remove the five subsections whose content moves; put a
short "Stages: ascensions, costumes and transforms" summary where the first of them was;
repoint the two inline references to the old section name; add one pointer to the
schema-decisions bullets. The lore-export section, the schema bullets and the future
ideas stay.

**`README.md` / `AGENTS.md`.** Add the new document to the README "Docs" list and to the
"See … before changing behavior" sentence in AGENTS.md.

**Verify.** Tree still green (pytest, ruff); every table re-checked against the current
five-region outputs; every `path:line` in the Laplace section checked against the Chaldea
checkout at `99989d0`; the move is lossless (distinctive phrases of the removed sections
found in the new document, only the summary left behind); references resolve; prose lines
≤ 80 columns.

**Implementation notes.** Implemented as planned:
`docs/ascension_and_costume.md` (1,002 lines, twelve sections) is the single
home; `docs/fga_data_parser.md` went from 505 to 321 lines — the five
subsections (211 lines) are replaced by a summary ("Stages: ascensions,
costumes and transforms") with three pointers; `README.md` and `AGENTS.md`
name the new document. Re-checking the first draft against today's data and
the Chaldea source corrected the statements below.

**Corrections found while verifying.**

- The committed text had gone stale: 30 servants (not 29) gate their 3rd skill
  on `4`, and in JP both of Hyde's NPs (600711, 600712) and 106000's 106099
  are empty, not only 600711.
- Siegfried 100800's slot-3 skills sit at `condLimitCount` 0 — a second
  exception to "skill N unlocks at ascension N" besides Mash.
- `faces.costume` is the superset of the other asset groups: Francesca Prelati
  505700 and Hyde 600710 have a costume face with no `chara_graph` entry.
- `ascensionAdd` costume maps: battle names on 9 servants, servant names on 2,
  detail names on 3, NP names/file/ruby on 5; the Paladin overrides are
  `overwriteRarity`/`Cost`/`ExpType`/`AtkBase`/`AtkMax`/`HpBase`/`HpMax`/
  `ClassPassive` keyed 17/19/20; `attribute` is overridden by Mash's three
  Paladin costumes (to `human`); trait overrides (`individuality`) are common —
  56 costumes on 47 servants — not Melusine-only. `individuality2`, which
  Laplace reads, is a Chaldea dataset field, not an Atlas one.
- Elisabeth 306200 is the No. 457 servant (JP and CN only), not the original
  Lancer 300500; U-Olga Marie 4000100 is JP/CN only too; Typhon 2801100 does
  not exist in TW/KR/NA. NA has 7 of Mash's 14 gated entries, TW 13.
- The `questClear` half paired with a costume gate belongs to Mash's
  strengthened Ortinacos skills 744450/2162350, not to Ordeal Call quests.
- Chaldea's `svtLimitHides` has no row for Elisabeth 306200, so Laplace offers
  all three of her NPs in every ascension — a fourth place where the list is
  behind the data, next to Mash's costume 20 and the story variants 18/19.
  Its `-1` rows are the all-servants one (append passives only) and 106000
  (hides NP 106099).
- Laplace code: the rank-up provision in `fromPlayerSvtData` is the slot's
  whole *grouped* list plus the `script.skillRankUp` ids — the hide-list is
  not applied there; the 0–4 clamp of the battle-sim default is
  `PlayerSvtDefaultData.validate()` (`lib/models/userdata/battle.dart:755`),
  not `user.dart:178`; `SvtPlan.validate()` is `userdata.dart:608-612`; the
  NP-damage ranking adds a no-skill-3 variant for Ptolemaios in every
  ascension; the hard-coded Mash tab groups leave costume 20 out;
  `ascendIcon`'s 0 → first-face fallback is `servant.dart:596`.

**Verification.**

- `uv run pytest`: 191 passed; `ruff check` / `ruff format --check` clean
  (docs only).
- Facts: `/tmp/fga-verify/doc_facts.py` (counts, tables, raw, lore, mst,
  const, regions) against the five outputs and the cached exports — all
  checks pass after the corrections. `voicePrefix.costume` is confirmed a
  voice index (0 for many costumes, 2 for 106400's), so the lore export
  remains the only asset → costume-id link. `mstSvtCostume`
  (`fgo-game-data/master/`): 156 JP records, `supportBaseLimitCount` 1/2/3 on
  65 (Mash's costume 20 carries 17); `groupIndex` 1 = Melusine's dragon
  costume + the three Ortinacos, 2 = the Paladin kit.
- Citations: `/tmp/fga-verify/cite_check.py` — 88 distinct `path:line`
  citations, every file present and every range in bounds at `99989d0`; both
  quoted Dart snippets are verbatim and all five stage → display tables equal
  the code.
- Lossless move: `/tmp/fga-verify/doc_structure.py` — 141 code tokens, 53
  numbers and 35 hyphenated/CamelCase words in the 211 removed lines; the few
  not found verbatim are rewordings (line ranges split, hide rows
  reformatted). References resolve; no prose line over 80 columns in the new
  document; no numbered lists.
- The four jq recipes printed in the document run as written;
  `compare_hides.py` reports the same 3 real disagreements (Mash's story
  costumes 18 and 19) and nothing else beyond unlock thresholds.
- `git status`: `README.md`, `AGENTS.md`, `docs/fga_data_parser.md` and this
  file modified, `docs/ascension_and_costume.md` new; nothing staged.
