# fga_data_parser — how it works and why

`src/fga_data_parser` converts raw Fate/Grand Order data from the Atlas Academy
API into data files (JSON for humans, protobuf for applications) that FGA
tooling consumes. This document records the data-format knowledge and design
decisions discovered while building it, plus ideas for future work.

## Data flow

```
Atlas Academy API (export/{region}/nice_servant|nice_mystic_code|nice_equip.json;
                  JP servants come from export/JP/nice_servant_lore.json instead)
  -> download_data (httpx stream -> temp file -> atomic rename, 3 retries)
  -> read_data (jiter)
  -> pipeline.build_* (raw dicts -> Pydantic models)
  -> write_data (JSON, pydantic-core indent=2) + write_bytes (protobuf, deterministic)
```

The CLI fetches every region by default (`--regions`, default
JP/CN/TW/KR/NA) and caches the raw Atlas exports next to the outputs
(`--output-dir`, default cwd), reusing them unless `--force` is passed. JP
keeps the primary unsuffixed file names and the `.pb` outputs; other regions
write `.{region}`-suffixed JSON only, which feed the translation join in
fgo-translate (see docs/fgo_translate.md). Both entry points are console
scripts: `fga-data-parser` and `fgo-translate`.

One export is JP-only: `nice_servant_lore.json` (96.2 MB) is
`nice_servant.json` plus each servant's `profile`, so JP reads it for its
servants and never downloads the plain export; the other regions keep
`nice_servant.{region}.json`. Its `profile.costume` also links every costume
asset to its costume id for all regions (see "Ascensions, costumes and stage
availability" below) — costume ids are region-independent master data and JP
is the superset — so it is downloaded once per run and reused everywhere.

## Atlas data-format knowledge (hard-won, do not re-derive)

### Noble Phantasm card encoding changed to numeric IDs

Atlas used to encode NP `card` as `"buster"|"arts"|"quick"`; it now emits the
game's internal IDs as strings. Confirmed four ways (Artoria's Excalibur NP has
`"card":"2"`, plus three servants' deck arrays):

- **1 = Arts, 2 = Buster, 3 = Quick**

`CardType.from_atlas()` accepts both encodings and raises on anything else.
If Atlas ever changes encoding again, the run fails loudly by design.

### Servant flags and the goetia outlier

Servant `flag` is a string with exactly three known values (`normal`,
`ignoreCombineLimitSpecial`, `goetia`), encoded as `ServantFlag`. The
`goetia`-flagged servant (Goetia) is not playable-typed, so it is filtered out
by the playable-type check before flag parsing ever sees it.

### Servant assets

`extraAssets` groups (`charaGraph`, `faces`, `commands`, `status`) each hold
sub-dicts keyed by stage: `ascension` (always), `costume` (when costumes
exist), `transformGroup` (only seen under `faces`, for transform servants like
Prelati — captured as `transform_group` on the shared `ServantAssetGroup`).

The maps are emitted verbatim, and their keys differ by group:

- `faces` / `charaGraph` `ascension`: keys `1`–`4`, the four ascensions.
- `commands` / `status` `ascension`: keys `1`–`3` only — they are
  battle-sprite stages, and ascension 4 reuses stage 3 (Chaldea's
  `limitCountToStage` is `{0:1, 1:2, 2:2, 3:3, 4:3}`). Consumers looking these
  two groups up by ascension need that fallback; the parser does not backfill.
- `costume`: keyed by the costume's `battleCharaId` (e.g. Mash's Ortenaus is
  `800140`), not by the costume id skills are gated by — see "Ascensions,
  costumes and stage availability".
- `faces.costume` keys always equal `charaGraph.costume` keys.

**Special case:** servants with `collection_no == 0` (not yet obtainable —
e.g. Prelati, Jekyll & Hyde, Flora, Aozaki Aoko at build time) get an empty
`chara_graph`; all other groups are kept.

### Append passives

`appendPassive` items are `{num, priority, skill, unlockMaterials}`; skill nums
seen are 100–104 (Extra Attack + the three appends). A few servants (e.g. Mash)
have none.

### Mystic code skills

The Atlas export reports `num: 0` for every mystic-code skill (an Atlas bug);
the pipeline uses the skill's position as the number instead
(`_parse_skills(..., num_from_index=True)`).

### Skill script choices

Skills with an interactive selection carry a `script.SelectAddInfo` list — one
`{title, btn: [...]}` item per skill level (always 10 items). Button entries
usually have `{name, conds}`. There is no `detail` key anywhere in the raw
shape, so the `SelectAddInfo` title becomes the choice payload's `detail` and
the btn `name`s become its options (2 → Choice2, 3 → Choice3; other counts are
dropped).

Art-only buttons (servant 2301100 skill 2535550) carry only
`{conds, image, imageUrl}` with no `name` at all. Such a button falls back to
the first buff `detail` of the first function whose `svals[0].ActSelectIndex`
equals its 0-based btn index — the btn position and the ActSelectIndex value
label the same branch (see ActSelectIndex below), so the buff detail describes
what that choice does (e.g. 2301100: 宝具を全体攻撃宝具に変更する /
宝具を単体攻撃宝具に変更する). Buttons that resolve to neither a name nor a
buff detail are dropped.

### transformServant svals

The transform target's servant id lives in `svals[0]["Value"]` — capitalized,
never lowercase — and its ascension in `svals[0]["SetLimitCount"]`. Most
transform skills target the owning servant (Ptolemaios, Melusine); the Prelati
pair (505600/505700) transform into each other. The skill's `priority` (the
ascension its slot belongs to) is not part of the model anymore.

`SetLimitCount` is the game's internal limitCount (0–4); `TransformDetail.ascension`
carries it converted to the 1–4 ascension key the asset maps use
(`skill.LIMIT_COUNT_ASCENSION`, see "Ascensions, costumes and stage
availability"). `0` means the transform keeps the current ascension: either
`UseUserSpecifiedLimitCount: 1` (the Prelati pair) or no `SetLimitCount` at all
(the Flora pair and every NP transform). In practice only Ptolemaios'
back-transform differs from the raw value (`SetLimitCount: 1` → ascension 2).

### Command NP type changes

`commandTypeSelfTreasureDevice` functions come as one player-team base plus
2–3 enemy-team variants. The variants' `funcPopupText` values (e.g.
宝具タイプチェンジ：Arts) are the options and the base's `funcPopupText`
(e.g. 宝具タイプチェンジ) the payload detail; buffs are not read for this.
2 options → CommandNPType2, 3 → CommandNPType3, other counts are dropped.

### ActSelectIndex (choice-gated actions)

Functions whose svals carry `ActSelectIndex` only execute when the player picks
the SelectAddInfo choice button with that 0-based index. The value is identical
across all 10 per-level svals entries, only takes 0–2, is always smaller than
the button count, and only appears on skills that have SelectAddInfo. It is
stored per `ScriptFunction` entry (`act_select_index`; unset = unconditional)
— the same transform mechanic can be gated on different buttons for different
servants (the Prelati pair on button 1, 1002100 on button 0), and index 0 is
real data, hence the proto field is `optional int32`. Most gated functions
(44 of 50) are plain buff/NP effects outside this parser's targeting model, so
they are not captured; the choice option names already label each branch.
Button-level `conds` (e.g. Kukulkan's `{"cond": "STAR_HIGHER", "value": 10}`)
gate button availability — a separate mechanism that stays uncaptured.

### Form/costume-gated skills and NPs (releaseConditions)

Skill and NP entries can be pinned to specific servant stages via `releaseConditions`
with `condType: "equipWithTargetCostume"`: the entry only exists while the servant is
in that stage — `condNum` is the required limitCount (0–4 ascensions, 11+ costumes)
and `condTargetId` is the servant's own id. Skills gate exclusively through
`skills[].skillSvts[].releaseConditions` (nice_skill entries carry no top-level
releaseConditions at all); NPs gate through `noblePhantasms[].releaseConditions` and
`noblePhantasms[].npSvts[].releaseConditions`. The parser unions the `condNum` values
of all such conditions into `locked` gate entries — `{"costume": limitCount}` for
costume stages (11+) and `{"ascension": limitCount}` for ascension stages (0–4),
sorted by limitCount, `[]` = ungated — so ungated base kits and gated variants that
share a `num` stay distinguishable by id + gate list. `locked` is the raw view
(its costume side is the Atlas costume id); the stages an entry is *usable* in
are resolved from it into `ascensions` / `costumes` — see the next section.

Semantics: conditions are OR'd across `skillSvts`/`npSvts` entries; within one entry's
list, same-`condGroup` conditions are AND'd — observed only as costume + `questClear`
pairs (Mash's Ordeal Call skills), whose quest-clear half is ignored.
**NP gotcha:** the top-level NP `releaseConditions` drops conditions that `npSvts[]`
still carries (Mash NP 800105 shows only costume 13 top-level; npSvts has {12, 13}),
so both sources must be scanned.

Affected servants in JP data (as of 2026-12): Mash 800100 (9 skills, 5 NPs — Ortenaus/
Paladdin/swimsuit stages 12, 13, 17–20), Melusine 304800 (skill 888575, NP 304802 —
dragon ascension 3 OR costume 13), Ptolemaîos 205000 (skill 2281675, NP 205002 —
ascension 3), Elisabeth Báthory 306200 (NPs 306202/306204 — ascension 3), U-Olga Marie
4000100 (all 3 skills — ascension 3). No other servant has a single such condition,
and every ascension gate in the file is exactly `condNum: 3`. Regions differ:
CN's Typhon Ephemeros 2801100 carries an ascension-gated skill-3 variant that JP
does not have yet. Deliberately uncaptured: every other
release-condition mechanism — `questClear`/`svtLimit` inside these lists (like the
button `conds` above) and the unrelated `releaseConditions` under `extraPassive`,
`skillAdd`, `classPassive`, `overwrites` and `script.overwriteClassImageId`
(shopFlagOn, dates, exchange types — no `equipWithTargetCostume` there).

### Ascensions, costumes and stage availability

FGA resolves a servant's skills by ascension and costume, so `Skill` and
`NoblePhantasm` carry `ascensions` / `costumes`: the stages the entry is usable
in, keyed exactly like the servant's assets — ascensions are the keys of
`assets.faces.ascension` (1–4), costumes the keys of `assets.faces.costume`.
Mystic-code skills have neither and carry empty lists.

**Ascension numbering.** The game counts five internal limitCounts for four
ascensions (5★ level caps 50/60/70/80/90 = `ascensionAdd.lvMax` keyed 0–4); the
2nd ascension spans two of them and the 4th is the final one:

| ascension (asset key) | 1 | 2 | 3 | 4 |
| --- | --- | --- | --- | --- |
| internal limitCount | 0 | 1, 2 | 3 | 4 |

Evidence: Melusine's skill text 「第1・第2段階の姿の時…第3段階の姿に変貌」 comes
with `SetLimitCount: 3`, U-Olga Marie's `ascensionAdd` name/attribute overrides
are keyed `3` and `4`, and Chaldea's `limitCountToDispLimitCount` is the same
table (`skill.LIMIT_COUNT_ASCENSION` / `pipeline.ASCENSION_MAX_LIMIT_COUNT`).

**Unlock ascension** is the skill-level `condLimitCount` (it always equals the
servant's own `skillSvts` row): a skill unlocks in every ascension whose
limitCount reaches it. Skills 1/2/3 use 0/1/3 — the familiar "skill N unlocks
at ascension N" — but it is read from the data, not assumed: 29 servants gate
their 3rd skill on `4` (final ascension only, e.g. 102200), and Mash uses `0`
on skill 2 and `2` on skill 3.

**Resolution** (`pipeline._resolve_stages`, per slot `num`, identically for
skills and NPs — NPs carry no `condLimitCount`, so they have no threshold):

- a gated entry is usable exactly where one of its gates applies: an ascension
  gate `k` in every ascension whose limitCount reaches `k` — so gate 3 covers
  3 *and* 4, "the 4th follows the 3rd" — and a costume gate in that costume;
- an ungated entry wherever it is unlocked **and no slot sibling is gated**,
  so a gated kit replaces the base kit instead of adding to it;
- costumes sit at the final ascension, so unlock thresholds are not applied
  to them.

This reproduces, from Atlas data alone, the hand-maintained hide-list Chaldea
ships in its own dataset for exactly these servants (`ConstData.svtLimitHides`)
— checked against it for Mash, Melusine, Ptolemaios and U-Olga Marie. JP
spot-checks (`ascensions` / `costumes`):

| Servant | Entry | ascensions | costumes |
| --- | --- | --- | --- |
| 100100 | skills num 1 / 2 / 3 | `[1,2,3,4]` / `[2,3,4]` / `[3,4]` | `[100130]` each |
| 102200 | 212450 (num 3, `condLimitCount` 4) | `[4]` | `[]` |
| 4000100 | base kit 2516650 / 2517450 / 2518650 | `[1,2]` / `[2]` / `[]` | `[4000130]` |
| 4000100 | gated kit 2512650 / 2513450 / 2514650 | `[3,4]` | `[]` |
| 304800 | 888550 / 888575 | `[]` / `[3,4]` | `[304830,304840]` / `[304850]` |
| 304800 | NP 304801 / 304802 | `[1,2]` / `[3,4]` | `[304830,304840]` / `[304850]` |
| 205000 | 2281650 / 2281675 | `[]` / `[3,4]` | `[]` |
| 306200 | NP 306201 / 306202, 306204 | `[1,2]` / `[3,4]` | `[]` |
| 800100 | 1000, 2000 / 133000 / 236000 | `[1,2,3,4]` / `[2,3,4]` / `[3,4]` | `[800130,800160,800170]` |
| 800100 | the 9 costume skills | `[]` | their gate costumes |
| 800100 | NPs 800101, 800104 / 800105+800106 / 800107 / 800196 / 800197 | `[1,2,3,4]` / `[]` / `[]` / `[]` / `[]` | base 3 / `[800140,800150]` / `[800190,800210]` / `[800151]` / `[800200]` |

Two rows deserve a note. A base skill that only unlocks where its gated
sibling already took over ends up with `ascensions: []` — U-Olga Marie's base
3rd skill and Melusine's transform skill are never usable in a plain
ascension. The latter is still usable in her costumes 11 and 12, which are
her 1st/2nd-ascension looks as dresses (簡易霊衣：妖精騎士ランスロット), while
costume 13 is the dragon look — exactly what the rule predicts. And NP `num`
is 1 for every servant except 9 special entries (Mash's `8`, NP-type-change
`97`/`98`); they resolve as ordinary ungated slots, so a consumer still picks
the player-facing NP from slot 1, as Chaldea does.

**Costume ids.** `equipWithTargetCostume condNum` 11+ is a costume *id*, while
`assets.*.costume` is keyed by the costume's `battleCharaId` (`800140` …), and
nothing in `nice_servant.json` links the two: `voicePrefix.costume` is a voice
index, and there is no formula (Mash's costume 18 is `800151`, not `800180`).
The link comes from `profile.costume` of `export/JP/nice_servant_lore.json`
— the export JP's servants are read from (see "The lore export is the plain
export plus `profile`"): `profile.costume[battleCharaId] = {id, battleCharaId,
…}`, 154 costumes on 120 servants as of 2026-12 (`pipeline.build_costume_ids`). A costume gate the
export has no costume for raises instead of silently misplacing the slot.
Costume assets the export lists no costume for — Hyde 600710 shares Jekyll's
costume — belong to no gate, so ungated entries stay usable in them. Both sides
of the link are emitted per costume (`Costume.battle_chara_id` /
`Costume.costume_id`, the latter 0 in Hyde's case).

**Costumes** (`Servant.costumes`, one `Costume` per `faces.costume` asset key,
`pipeline._build_costumes`) are the costume-side view of the same resolution,
so the id spaces meet in one object:

- `battle_chara_id` — the asset key, as in `assets.*.costume` and
  `Skill.costumes`;
- `costume_id` — the Atlas costume id, as in `SkillLocked.costume` and in the
  `ascensionAdd` maps keyed by it (`overwriteClassPassive`, the stat overrides);
- `ascensions` — the ascensions the costume shares its form with: those in
  which **the same gated skills and NPs** are usable as in the costume. Only
  gates count; unlock thresholds are ignored as they are for costumes. A
  servant without an ascension gate has a kit that does not depend on the
  ascension, so every costume stays untied (`[]`) — most costumes. Mash's
  costumes also stay `[]`: her kits swap between costumes, and no ascension has
  them.
- `skill_ids` / `np_ids` — the ids of the servant's `skills` / `nps` whose
  `costumes` hold the asset key, in servant order.

The game — and Chaldea's Laplace — treat a costume as a stage of its own next
to the ascensions, never as an ascension: one integer `limitCount` (0–4
ascension, otherwise the costume's `battleCharaId`) indexes skills, NPs and
every per-stage override (`Servant.getAscended` in `servant.dart:715-736`,
`BattleUtils.getShownSkills`/`getShownTds` in `battle_utils.dart:547-571`), and
Chaldea's hide-list rows list ascensions and costumes side by side
(`[0,1,2,11,304830,12,304840]` vs `[3,4,13,304850]` for Melusine).
`Costume.ascensions` derives exactly that grouping from the gates instead of a
curated list. **A transform overwrites the stage**
(`svt_entity.dart:1434`, `limitCount = SetLimitCount`): Melusine's skill 888550
is usable in costumes 304830/304840 only and carries `transform.ascension = 3`,
which lies outside their `[1, 2]` — after it she is the plain 3rd ascension and
no costume applies. That needs no separate field.

JP outputs (`ascensions` / `skill_ids` / `np_ids`): Melusine 304830 and 304840
`[1,2]` / `[886450, 887450, 888550]` / `[304801]`, 304850 `[3,4]` /
`[886450, 887450, 888575]` / `[304802]`; U-Olga Marie 4000130 `[1,2]` with the
base kit. Every other costume has `ascensions: []` — the 141 on the remaining
servants list every skill and NP, Mash's 9 list their costume kits (800140:
`[457000, 459550, 460250, 744450, 2162350]` / `[800105, 800106, 800108]`;
800190: `[2476450, 2550, 133550]` / `[800107, 800108]`), and Hyde's shared asset
lists his five skills with `costume_id` 0. CN additionally ties Typhon
Ephemeros' 2801130 to `[1,2]`. Melusine's trait overrides agree independently:
`ascensionAdd.individuality.costume["304830"]` equals `ascension["0"]`, and
`costume["304850"]` equals `ascension["3"]`.

Not available from the Atlas API: which ascension *look* a costume reproduces
(`mstSvtCostume.script.supportBaseLimitCount` — 1/2/3 on Melusine's costumes
11/12/13): the API serves no raw table and `profile.costume` has no `script`.

### Not-yet-live entries (empty `functions`)

Skills and NPs whose `functions` list is empty are placeholders for entries that are
not live yet — newly released servants ship full kits this way while still locked.
The parser drops them (`_parse_skills`, `_build_nps`) instead of emitting dead
entries. Verified in the JP export: servant 600710's NP 600711 and Mash's base NP
800100 (Lord Chaldeas) are `"functions": []` while their sibling entries carry
functions; 7 such entries existed as of 2026-10. A missing `functions` key counts as
empty too, though the export always includes the key. Mystic-code skills have no
empty entries today, but the filter applies to them through the shared
`_parse_skills` regardless, and their index-based `num` stays contiguous over the
kept skills.

### Noble Phantasm transforms

A handful of NPs swap the servant into an alternate form after firing (Aoko
2501400's 逆行銀河・赤方偏移, Jekyll & Hyde's 密やかなる罪の遊戯 in both its
base and strengthened copies). The mechanism is the same `transformServant`
funcType used by skills, but inside the NP's `functions`; the target id lives
in svals `Value` (NP functions carry five per-level entries plus `svals2`–
`svals5` per-overcharge lists — the value is constant across all of them).
Such NPs are marked in `NoblePhantasm.targets`; unlike `SkillTarget` the
`NoblePhantasmTarget` enum is not UI-facing, so it only carries the transform
value for now.

### Alternate forms

Servants that transform into a *different* servant id are alternate forms:
the skill-based Prelati pair (505600↔505700) and Flora pair (1002000↔1002100),
plus the NP-based Aoko (2501400→2501500) and Jekyll & Hyde (600700→600710)
pairs. Self-transforms (Ptolemaios, Melusine — svals `Value` equals the
servant's own id) are ascension swaps, not alternate forms. The references in
`alternate_forms_id` are written bidirectionally even when the raw data only
transforms one way: the hidden alternate entries all have `collectionNo: 0`
but are `type: normal`, so they are parsed, and 2501500/600710 get synthesized
back-references. Atlas's only dedicated field, `script.transformInfo`
(`saveTransform`/`saveTransformDefault`), exists solely on the Prelati pair
and is not used; `svtChange`/`overwrites` are quest-conditional variants, not
forms.

### Name fixes and dedupe

`_fix_name` applies FGA-facing renames (Altria→Artoria, BB (Summer),
Kishinami Hakunon, Ereshkigal (Summer)). These match the JP export's name
strings and are applied **only when `build_servants` runs with the default
`region="JP"`** — the other regions' outputs feed the translation table as
values (see docs/fgo_translate.md), so their official text must survive
untouched (NA really does ship "Altria"). Duplicate names get ` (<class>)`
suffixes with a counter loop so JP output names are guaranteed unique —
exercised by real data (Flora in two classes); non-JP outputs skip the dedupe
for the same reason.

### The lore export is the plain export plus `profile`

`nice_servant_lore.json` is not a second dataset next to `nice_servant.json`.
Atlas writes both files in one pass from the same objects (`dump_svt` in the
API's `app/tasks.py`): the plain file is the lore model serialized with
`exclude={"profile"}`. Measured on the JP exports (2026-12):

- the same 491 servants in the same order, and every servant minus `profile`
  equals its plain counterpart — their compact serializations are
  byte-identical;
- `profile` is the only key the lore file adds, on all 491 servants. It holds
  `comments`, `costume`, `cv`, `illustrator`, `stats` and `voices`: 26.1 MB of
  the 96.2 MB file, 23.1 MB of it voice lines. The parser reads `costume`
  (41.6 KB) and nothing else from it.

**So JP reads only the lore export.** It has to be downloaded anyway for the
costume ids every region is resolved with, and it carries the servants too, so
the CLI takes JP's servants from it and never downloads `nice_servant.json`
for JP (`cli._load_lore`): one download and one parse serve both uses, and
JP's servants and the costume ids cannot disagree. A cold run downloads,
parses and caches 96.2 MB of JP servant data instead of 166.2 MB (−42 %). The
other regions keep `nice_servant.{region}.json` — a lore export would only
add data they do not use.

- JP's servants are built inside the lore loader and handed to
  `_parse_region` prebuilt, so the raw document is released before any other
  region is parsed, whatever the `--regions` order.
- They are built only when JP is among the requested regions, so
  `--regions NA` still sidesteps a JP-only strict-parse failure.
- `profile` is dropped from the raw servants once the costume map exists, so
  the voice lines are not held while JP is built.
- Outputs are unchanged — byte-identical to a run on the plain export — and
  an old cached `nice_servant.json` is left on disk, unread.
- JP data is as fresh as the lore export. Both files are written in the same
  run, so no lag is expected; if Atlas ever changes that, JP follows the lore
  file.

**Measured** (warm cache, medians of three interleaved before/after pairs on
a loaded laptop): CPU time 5.10 → 3.51 s for a JP-only run and 14.24 →
9.63 s for all five regions, about −31 % each; peak memory stays ~0.4 GB,
set by parsing the lore export. All 18 output files are byte-identical to a
run on both exports.

## Schema decisions

- **Output keys are snake_case and id-stable** (`nps`, `collection_no`,
  `functions`, ...). This was a deliberate breaking change from the
  original camelCase shape; anything downstream consumes the new schema.
- **Skill targeting is a list of `ScriptFunction` entries**, replacing the old
  flat `target` list plus `script_buttons`/`buttons`/`transform` fields. Each
  entry carries one `SkillTarget` and at most one payload (`choice2`,
  `choice3`, `np2`, `np3`, `transform`) as an explicit `optional` message, so
  an entry without a payload round-trips as unset instead of an empty message.
- **Shared types live top-level** (`Skill`, `ScriptFunction` with its payload
  messages, `SkillTarget`, `CardType` in `common.proto`;
  `NoblePhantasmTarget` in `servant.proto`), while single-message flags
  (`Servant.ServantFlag`, `CraftEssence.CraftEssenceFlag`) stay nested in
  their messages.
- **Proto enum values are UPPER_SNAKE_CASE** and mirror the Python StrEnum
  member names, making conversion a plain `Value(member.name)` lookup. StrEnum
  values keep their existing casing so the JSON output is unchanged. Proto
  enum values share package scope (C++ scoping rules), so top-level enums
  prefix colliding value names with their enum name
  (`SKILL_TARGET_UNSPECIFIED`, `CARD_TYPE_UNSPECIFIED`,
  `NOBLE_PHANTASM_TARGET_TRANSFORM`).
- **`TransformDetail`** records the transform target's servant id (`target`,
  from raw svals `Value`) and its ascension (`ascension`: raw svals
  `SetLimitCount` converted to the 1–4 ascension key the asset maps use, 0 =
  the ascension is kept).
- **`locked` on skills and NPs is a repeated `SkillLocked` message, not a flat
  int list or bool**: the game reuses the `equipWithTargetCostume` condType for
  plain ascension-form gates (Ptolemaîos, Elisabeth, U-Olga Marie), so each gate
  records which side it belongs to (`costume` for stages 11+, `ascension` for
  0–4; the other side is 0/unset — the user-authored proto shape). It is the
  raw view; its costume side is the Atlas costume id.
- **`ascensions` / `costumes` on skills and NPs are the resolved view** of
  `locked`: plain `repeated int32` lists of the stages an entry is usable in,
  in the key space of `ServantAssetGroup` (ascensions 1–4, costumes by
  `battleCharaId`) so a consumer looks a stage up without any mapping of its
  own. They are lists rather than an "unlocks at" number because a base kit
  can be usable in the *lower* ascensions only (U-Olga Marie), and they are
  shared by `NoblePhantasm` because the same gates swap NPs (Melusine's dragon
  NP is Buster where the base one is Arts).
- **`Servant.costumes` is the costume-side view** of
  `Skill`/`NoblePhantasm.costumes`: a `Costume` message per `faces.costume` key
  holding the asset key, the Atlas costume id, the ascensions the costume
  shares its kit with, and the ids of the skills/NPs usable in it. The id lists
  are named `skill_ids` / `np_ids` to tell them from the message-typed
  `Servant.skills` / `nps`; `costume_id` is a plain `int32` whose 0 means "no
  costume in the lore export", like the unset side of `SkillLocked`.
- **NPs carry Atlas' resolved `detail`** (level-dependent values already
  filled in; the raw `unmodifiedDetail` keeps the `[{0}]` placeholders and is
  not emitted), mirroring the skill field.
- **Entries with an empty `functions` list are dropped at parse time** — they are
  placeholders for not-yet-released servants, not real kits (see "Not-yet-live
  entries" above). Exclusion happens before model construction, so the models and
  proto schema are unaffected.
- Image dicts are `map<string, string>` — protobuf maps are unordered by
  spec, and serialization uses `SerializeToString(deterministic=True)` so
  output is byte-stable across runs (JSON keeps insertion order; pb does not).
- `option java_package` is set for future Java/Kotlin consumers; it has zero
  effect on the Python codegen (only the embedded descriptor blob changes).

## Robustness rules

- Downloads stream to a temp file and rename atomically; a failed download can
  never poison the cache, and `raise_for_status()` prevents HTTP error bodies
  being cached as data.
- `read_data`/`write_data` propagate exceptions — silent empty outputs are a
  bug class we explicitly removed.
- Enums are strict: an unknown Atlas value raises instead of passing through.
  When that happens, add the member (and a test), do not loosen the parsing.

## Future ideas

- **Ascension overwrite names**: `ascensionAdd.overWriteServantName` and
  battle names are not captured; FGA battle scripts may want them.
- **Skill cooldown edge**: `max(cooldown, default=0)` currently guards empty
  lists; if FGA cares about per-level cooldowns, the raw list could be kept.
- **`transformGroup`** currently only appears in `faces`; the field is on all
  four asset groups and will capture it elsewhere automatically if Atlas adds
  it.
- **Craft-essence MLB skill gating**: CE skills carry a `condLimitCount` of 0
  (always active, 3,345 skills) or 4 (max-limit-break only, 1,529 skills on 908
  CEs as of 2026-12 — Chaldea's `CraftEssence.getActivatedSkills` selects on
  it); `CraftEssenceSkill` does not distinguish them today.
- **Costume names**: `profile.costume` in the lore export also has each
  costume's `name`/`shortName`; emitting them would feed the translation table
  with new strings, so they are left out until FGA needs them.
- **Costume overwrites and the ascension look**: `ascensionAdd` carries
  per-costume overrides — Mash's Paladin costumes (17/19/20) change rarity, cost,
  ATK/HP and class passives — keyed by the small costume id
  (`Costume.costume_id`), while `individuality`, `voicePrefix` and `attribute`
  use `battleCharaId`. Which ascension *look* a costume reproduces exists only
  in the raw `mstSvtCostume.script.supportBaseLimitCount`, which the Atlas API
  does not serve.
- **Servant profile data**: beyond the costume names, the JP lore export
  carries each servant's `cv`, `illustrator`, `stats`, `comments` and voice
  lines under `profile`; none of it is emitted.
- **Command codes / other entity types** ( Atlas also exports
  `nice_command_code.json`) would follow the same pattern if needed.
