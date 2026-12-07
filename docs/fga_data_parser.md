# fga_data_parser — how it works and why

`src/fga_data_parser` converts raw Fate/Grand Order data from the Atlas Academy
API into data files (JSON for humans, protobuf for applications) that FGA
tooling consumes. This document records the data-format knowledge and design
decisions discovered while building it, plus ideas for future work.

For ascension, costumes and transforms, the evidence behind the sections below —
Atlas fields and URL patterns, Chaldea source references, the data snapshots and
the full list of edge cases — is kept in [servant_ascension.md](./servant_ascension.md).

## Data flow

```
Atlas Academy API (export/{region}/nice_servant|basic_servant|nice_mystic_code|nice_equip.json)
  -> download_data (httpx stream -> temp file -> atomic rename, 3 retries)
  -> read_data (orjson)
  -> pipeline.build_* (raw dicts -> dataclass models)
  -> write_data (JSON, orjson OPT_INDENT_2) + write_bytes (protobuf, deterministic)

fgo-game-data checkout (JP branch master/mstSvtCostume.json)
  -> game_data.load_costume_bases (costume id -> support base limit count)
  -> pipeline.build_servants (costume ascension)
```

The CLI fetches every region by default (`--regions`, default
JP/CN/TW/KR/NA) and caches the raw Atlas exports next to the outputs
(`--output-dir`, default cwd), reusing them unless `--force` is passed. JP
keeps the primary unsuffixed file names and the `.pb` outputs; other regions
write `.{region}`-suffixed JSON only, which feed the translation join in
fgo-translate (see docs/fgo_translate.md). The game-data checkout is read from
`--game-data` (default `./fgo-game-data`) and its JP values are applied to
every region, because costume ids are global. Both entry points are console
scripts: `fga-data-parser` and `fgo-translate`.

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
sub-dicts of image URLs. The `ascension` maps are keyed by **stage**, the same
number the skill and NP gates use:

| Map | Keys | Where |
|---|---|---|
| `ascension` | `"1"`–`"4"`: the first to fourth ascension | every group |
| `costume` | the costume's figure id (`costumes[].battle_chara_id`) | when costumes exist |
| `transformGroup` | like `ascension`; a hidden form's costume figure keeps its figure id | only seen under `faces`, for transform servants like Prelati — captured as `transform_group` on the shared `ServantAssetGroup` |

Atlas already keys `charaGraph` and `faces` by the four ascensions, but
`commands` and `status` ship one sprite for three stages (`"1"`–`"3"`): the
third and fourth ascension share a sprite. The parser copies `"3"` under `"4"`,
so every `ascension` map answers all four stage keys. Costume maps stay keyed
by figure id and `costumes` is the bridge from a costume stage to its figure
(user decision). Of the 614 costume asset keys in JP output only 6 do not
resolve through it: the hidden forms 505700 and 600710 have no
`basic_servant` entry. URL patterns and the other asset groups Atlas offers are
in [servant_ascension.md](./servant_ascension.md).

The lookup for a stage is therefore:

- stage 1–4 → `assets.<group>.ascension[str(stage)]`
- costume id → `costumes[id].battle_chara_id` → `assets.<group>.costume[str(figure)]`

`costumes[id].ascension` says which stage the costume's appearance is tied to
(many costumes have none), so a consumer can map a costume back to its ascension
without reimplementing the game's support base rule.

**Special case:** servants with `collection_no == 0` (not yet obtainable —
e.g. Prelati, Jekyll & Hyde, Flora, Aozaki Aoko at build time) get an empty
`chara_graph`; all other groups are kept.

### Costumes

Only `basic_servant.json` lists a servant's costumes: `costume` is keyed by
figure id and holds `{id, costumeCollectionNo, battleCharaId, shortName}`. `id`
is the costume stage that skill/NP gates use, `battleCharaId` the key of the
costume asset maps and of `costumeMaterials`. The map also lists a servant's
ascension forms (rows with an id below 11 and an empty `shortName`, usually
0, 1 and 3 — the sets vary per servant); they are skipped. `costumeCollectionNo`
is the release number over all costumes and 0 for story-only variants a player
can never equip (Mash's 18 and 19) — Chaldea's own "obtainable" test.

`Costume.ascension` is the ascension stage (1–4) the costume's appearance is
tied to; it is unset when the costume works at any ascension. It does not come
from any Atlas export: the parser reads the JP game master data
(`fgo-game-data/master/mstSvtCostume.json`,
`script.supportBaseLimitCount`) because Atlas' nice/basic exports drop the
`script` object. The field is JP-only in the game data (CN/TW/KR/NA have no
values yet), so the JP map is applied to every region by costume id. Values are
stages 1–4 directly (no `limitCount` conversion) and one value points at
another costume id (Mash's 20 → 17 → 3), which the parser resolves. Most
costumes are plain outfits (87 of 153 in JP) and leave the field unset;
Melusine 304800 is the clearest case: costumes 11/12/13 are her first, second
and third ascension looks.

`Servant.costumes` is sorted by id: Mash 800100 has nine (11–15, 17–20),
Melusine 304800 three (11–13), Artoria 100100 one (11 → 100130).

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
never lowercase — and the stage it transforms into in `svals[0]["SetLimitCount"]`,
a limitCount that is emitted as its ascension stage (see Ascension stages). A
transform into the servant's own id is an ascension change, one into another
id a form change (the Prelati pair 505600/505700 transform into each other).

`SetLimitCount` is present only when the ascension changes (Ptolemaios 3 and 1,
which are stages 3 and 2; Melusine 3); the NP transforms and the Flora pair
carry none. Francesca's pair
carries `SetLimitCount: 0` together with `UseUserSpecifiedLimitCount: 1`, which
keeps the player's ascension. The parser leaves `ascension` unset in both
cases, so "keeps its stage" stays distinguishable from "into the first
ascension".
Of the seven skill transforms in JP data, three set it (888550, 2281650,
2281675); NP transforms only get the `targets` marker, as before.

`priority` is not part of the model: it only orders the variants of a slot (see
Ascension stages below).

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
with `condType: "equipWithTargetCostume"`: `condTargetId` is the servant's own id
and `condNum` the stage the entry exists in. Skills gate exclusively through
`skills[].skillSvts[].releaseConditions` (nice_skill entries carry no top-level
releaseConditions at all); NPs gate through `noblePhantasms[].releaseConditions` and
`noblePhantasms[].npSvts[].releaseConditions`. Only the rows whose `svtId` is the
servant's own are read — `skillSvts`/`npSvts` also list the rows of the NPCs
sharing the entry. The parser unions the stages of all such conditions into
`locked` — `{"costume": id}` for costume stages and `{"ascension": stage}`
for ascension stages, sorted — so ungated base kits and gated variants that
share a `num` stay distinguishable by id + gate list.

`condNum` is the `id` of one of the servant's rows in the `costume` map of
`basic_servant.json`, not a stage: 11+ is a costume, below that an ascension
form (usually 0, 1 or 3; the sets vary per servant). Chaldea calls it the
"display limitCount". Form 3 is shown at stages 3 and 4, so an ascension gate
of 3 is expanded to both. 3 is the only verified form; any other ascension form
raises, like the strict enums.

Semantics: conditions are OR'd across `skillSvts`/`npSvts` entries; within one entry's
list, same-`condGroup` conditions are AND'd — observed only as costume + `questClear`
pairs (Mash's Ordeal Call skills), whose quest-clear half is ignored.
**NP gotcha:** the top-level NP `releaseConditions` drops conditions that `npSvts[]`
still carries (Mash NP 800105 shows only costume 13 top-level; npSvts has {12, 13}),
so both sources must be scanned.

Affected servants in JP data (as of 2026-11): Mash 800100 (9 skills, 5 NPs —
Ortenaus/Paladin stages 12, 13, 17–20), U-Olga Marie 4000100 (3 skills — ascension
3 and 4), Ptolemaîos 205000 (skill 2281675, NP 205002 — ascension 3 and 4),
Melusine 304800 (skill 888575, NP 304802 — ascension 3 and 4 OR costume 13),
Elisabeth Báthory 306200 (NPs 306202/306204 — ascension 3 and 4). Deliberately
uncaptured: every other
release-condition mechanism — `questClear`/`svtLimit` inside these lists (like the
button `conds` above) and the unrelated `releaseConditions` under `extraPassive`,
`skillAdd`, `classPassive`, `overwrites` and `script.overwriteClassImageId`
(shopFlagOn, dates, exchange types — no `equipWithTargetCostume` there).

### Ascension stages and skill availability

An ascension stage is 1–4: stage 1 is the servant before any ascension, 2–4
follow each of the remaining steps. It is the same number in the asset maps and
in every stage field, so a consumer never sees the game's `limitCount`. The
parser converts every raw field that carries one (`condLimitCount`, the gate
figure ids, `SetLimitCount`):

| limitCount | 0 | 1 | 2 | 3 | 4 |
|---|---|---|---|---|---|
| ascension stage | 1 | 2 | 2 | 3 | 4 |
| sprite (`commands`/`status`) | 1 | 2 | 2 | 3 | 3 |

(every servant ships five `limits`; `ascensionMaterials` is keyed "0"–"3").
Chaldea hard-codes the same two mappings (`BattleUtils.limitCountToDisp` and
`limitCountToStage`). Since limitCounts 1 and 2 share stage 2, a skill that
needs limitCount 2 (Mash's seven, see Unlock below) reads as unlocked from
stage 2: exact at her second ascension, one step early at her first.

Three raw facts decide which skills a servant has at a stage — a stage being an
ascension 1–4, a costume id (11+) while a costume is equipped, or a transform's
stage:

- **Unlock** — `skills[].condLimitCount` is the limitCount the servant must have
  reached: 0, 1 and 3 for slots 1, 2 and 3, emitted as stages 1, 2 and 3. It is
  compared with the servant's real ascension, never with a costume or
  transformed stage. Exceptions in JP data: 31 launch-era slot-3 skills at 4
  (quest-gated interlude skills, e.g. Arash's 232550), Siegfried's two slot-3
  skills at 0 (100800, 103550/103552) and Mash's seven skills at 2. Mystic
  codes have no ascensions, so their skills keep `unlock_ascension` 0. Emitted
  as `unlock_ascension`.
- **Gates** — the `locked` stages above: the entry only exists there.
- **Displacement** — in a slot, at a stage where a gated entry applies, the gated
  entries replace the ones not gated to that stage. Emitted as `displaced`: the
  stages the other gated entries of the slot are gated to, minus the entry's
  own; `[]` = never displaced.

So a skill is part of the skill set at a stage when
`unlock_ascension <= ascension && (locked == [] || stage in locked) &&
stage not in displaced`. NPs carry the same `locked`/`displaced` pair and no
unlock (NPs have no `condLimitCount`).

A costume stage maps to an ascension through `costumes[id].ascension` when it is
set — the stage the game shows that costume at (e.g. Melusine's 赤熱偏位 is
stage 3). It is descriptive: `unlock_ascension` is still compared with the
servant's real ascension, and the gates still decide the kit.

Displacement is decided by gating, not by `priority`: Elisabeth's gated NPs
(306202, 306204) have a lower priority than the 306201 they replace. `priority`
only orders the variants of a slot (1 = base, 2+ = quest and/or stage gated).

What the rule produces in JP data:

| Servant | Stages | Skills / NPs |
|---|---|---|
| U-Olga Marie 4000100 | 1–2 | 2516650 / 2517450 / 2518650 |
| | 3–4 | 2512650 / 2513450 / 2514650 (gated to 3) |
| Ptolemaîos 205000 | 1–2 | skill 2281650, NP 205001 |
| | 3–4 | skill 2281675, NP 205002 |
| Melusine 304800 | 1–2, costumes 11 and 12 | skill 888550, NP 304801 |
| | 3–4, costume 13 | skill 888575, NP 304802 |
| Mash 800100 | costumes 12, 13, 18 | Ortinax kit (459550, 460250, 457000, ...) |
| | costumes 17, 19, 20 | Paladin kit (2476450, 2550, 133550) |

Transforms resolve on the same fields: an ascension change (Melusine's 888550
transforms into her own id at 3) lands on a stage where the gated kit has
displaced the old one, and a form change simply uses the target servant's own
skills and NPs. Ptolemaios' 2281675 transforms back into stage 2. The stage is
also the key of the servant's `ascension` asset maps, and of `target`'s after a
form change, so the same number picks the art.

This is what Chaldea hard-codes. `svtLimitHides` in
`chaldea-data/dist/constData.json` is a hand-authored hide table for Mash,
Melusine, U-Olga Marie, Ptolemaîos and servant 106000
(`{"limits": [...], "tds": [...], "activeSkills": {"<num>": [ids]}}`), applied
in `BattleUtils.getShownSkills`/`getShownTds` and
`BattleServantData.transformAlly`. The raw gates reproduce it and are more
current: the table predates Mash's costume 20 and has no row for Elisabeth. So
the parser derives the result and keeps no table. The table, where it is stale
and the Chaldea source references are in
[servant_ascension.md](./servant_ascension.md).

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
  from raw svals `Value`) and the ascension stage 1–4 it transforms into
  (`ascension`, from raw svals `SetLimitCount`, a limitCount) as an `optional`
  int: unset means the servant keeps its current stage.
- **Ascension is a stage 1–4 everywhere, never a limitCount (user decision)**:
  it is the key of the asset maps the app displays by. The parser converts the
  three raw limitCounts (`condLimitCount`, the gate figure ids, `SetLimitCount`)
  and copies the sprite key `"3"` under `"4"` on `commands`/`status`. Costume
  asset maps keep their figure-id keys and join through `costumes` (user
  decision).
- **`locked` on skills and NPs is a repeated `SkillLocked` message, not a flat
  int list or bool**: the game reuses the `equipWithTargetCostume` condType for
  plain ascension-form gates (Ptolemaîos, Elisabeth, U-Olga Marie), so each gate
  records which side it belongs to (`costume` for stages 11+, `ascension` for
  1–4; the other side is 0/unset — the user-authored proto shape). Ascension
  gates are expanded to concrete stages (figure 3 → 3 and 4), so 0 is never a
  real stage and stays free to mean unset.
- **`displaced` is a second `SkillLocked` list instead of `locked` semantics**:
  `locked` stays a positive list (the entry only exists there), `displaced` the
  negative one (a gated entry of the same slot takes over there). With
  `unlock_ascension` a consumer only tests membership per stage and never
  reimplements the displacement rule (user decision).
- **`Costume` is a Servant-level list (`costumes`)**: many skills share one
  costume stage, and the id ↔ battleCharaId map only exists in
  `basic_servant.json`, which the CLI therefore downloads (user decision).
  `Costume.ascension` (optional, 1–4) carries the stage the costume's
  appearance is tied to, read from the JP game master data; unset means the
  costume works at any ascension. It is descriptive data: the `locked`/
  `displaced` gates still decide which skills and NPs exist.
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
  The ascension figure of a stage gate is strict the same way: 3 is the only
  verified one. So is a raw limitCount outside 0–4 (`ascension_stage`), a
  costume ascension base outside 1–4, one that points at an unknown costume,
  and a costume chain that loops.
- The game-data checkout is required: a missing
  `fgo-game-data/master/mstSvtCostume.json` raises with the clone command
  instead of silently emitting a fieldless output. A costume the JP master does
  not know about (a region ahead of JP) leaves `ascension` unset.

## Future ideas

- **Ascension overwrite names**: `ascensionAdd.overWriteServantName` and
  battle names are not captured; FGA battle scripts may want them. Per-stage
  servant names differ on 28 servants, NP names on 23 and skill names on 3.
- **Alternate ascension art**: `extraAssets.charaGraphChange`, `facesChange` and
  `narrowFigureChange`, with `ascensionAdd.faceChange`, exist on Odysseus 403800
  only and are not captured. Other ascension-related Atlas data the parser does
  not read is listed in [servant_ascension.md](./servant_ascension.md).
- **Costume names in the translation table**: chaldea-data ships
  `mappings/costume_names.json`, but fgo-translate does not read it, so
  `costumes[].short_name` stays as the export's text.
- **Skill cooldown edge**: `max(cooldown, default=0)` currently guards empty
  lists; if FGA cares about per-level cooldowns, the raw list could be kept.
- **`transformGroup`** currently only appears under `faces` and `narrowFigure`
  (the Prelati pair); the field is on all four asset groups and will capture it
  elsewhere automatically if Atlas adds it.
- **Command codes / other entity types** ( Atlas also exports
  `nice_command_code.json`) would follow the same pattern if needed.
