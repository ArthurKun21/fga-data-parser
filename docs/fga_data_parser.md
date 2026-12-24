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
asset to its costume id for all regions (see docs/ascension_and_costume.md) —
costume ids are region-independent master data and JP is the superset — so it
is downloaded once per run and reused everywhere.

`costume_source.py` also requests `/raw/JP/servant/search?type=…&className=…`
for playable owners with profile or face costumes, including Mash and
unnumbered forms. Capped or unsupported searches and missing owners or rows
fall back to `/raw/JP/servant/{svtId}`. The parser caches the relevant rows
as `raw_costumes_jp_v1_*.json` in `--output-dir`. A warm run works offline;
`--force` refreshes these inputs together with lore. Even `--regions NA`
uses JP evidence once, while retaining NA faces, skills and NPs.

When rebuilding a cached group offline, the loader can reuse complete
individual records. Once a search goes to Atlas, every missing or partial
owner needs a fresh direct response. A complete fresh result also updates
any individual cache for that owner. An unexplained raw costume ID alongside
an unregistered face triggers a direct lookup; unresolved ambiguity fails
the build. An asset-only form with an empty raw list is valid.

Acquisition failures, missing registered rows, broken or cyclic references,
invalid bases and contradictory titles stop generation. Check the owner,
costume and asset in the diagnostic against JP lore and raw rows. Refresh
stale caches with `--force`. See [appearance rules](ascension_and_costume.md#costume-appearance).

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
- `costume`: keyed by the costume's `battleCharaId` (e.g. Mash's Ortinacos is
  `800140`), not by the costume id skills are gated by — see "Stages:
  ascensions, costumes and transforms" below.
- `costume` keys: `faces` is the superset of the other groups — Francesca
  Prelati 505700 and Hyde 600710 have a costume face with no `chara_graph`
  entry — which is why stage resolution keys on `faces.costume`.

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

### Stages: ascensions, costumes and transforms

A servant is in exactly one stage at a time — an ascension (asset key 1–4) or
a costume (keyed by its `battleCharaId`) — and `servant_data` records what
each stage changes:

- `Skill` / `NoblePhantasm` carry `locked` (the raw `equipWithTargetCostume`
  gates; `condNum` 0–4 is an ascension, 11+ a costume id) and the resolved
  `ascensions` / `costumes` the entry is usable in. A gated kit replaces the
  base kit in its slot from its ascension on, or in its costume.
- `Servant.costumes` carries the asset key, Atlas costume id, usable skill
  and NP IDs, and ascensions sharing the same gated skills and NPs.
  `appearance_ascensions` separately lists matching face
  keys in ascending order. Missing face assets give an empty list even where
  skill and NP resolution falls back to all four stages. JSON always
  includes the list, even when empty. Old readers ignore protobuf field 6;
  old data decodes with `[]`. Use the first reviewed release tag with this
  field to distinguish a legacy cache from an unclassified costume.
- A `transformServant` function records its target id and the ascension it
  lands on (`TransformDetail.ascension`, 0 = kept); a costume is left behind
  unless the ascension is kept. Self-transforms are ascension swaps, other
  targets become `alternate_forms_id`.

Only five JP servants carry gates (Mash, Melusine, Ptolemaîos, Elisabeth
Báthory, U-Olga Marie); the resolution derives from Atlas data alone the
stage grouping Chaldea maintains by hand as a hide-list. The vocabulary, the
rules, the worked examples and how Chaldea's Laplace handles stages are all
in docs/ascension_and_costume.md.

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

### Not-yet-live entries (empty `functions`)

Skills and NPs whose `functions` list is empty are placeholders for entries that are
not live yet — newly released servants ship full kits this way while still locked,
and a pending upgrade of a released servant shows up the same way. The parser drops
them (`_parse_skills`, `_build_nps`) instead of emitting dead entries. Six such
entries exist in the JP export of 2026-12: Mash's base NP 800100 (Lord Chaldeas),
Hyde's NPs 600711/600712, the placeholder NP 106099 and skills 2511650 (106300) and
2660550 (605300), all `"functions": []` while their sibling entries carry
functions. A missing `functions` key counts as empty too, though the export always
includes the key. Mystic-code skills have no empty entries today, but the filter
applies to them through the shared `_parse_skills` regardless, and their
index-based `num` stays contiguous over the kept skills.

### Name fixes and dedupe

`_fix_name` applies FGA-facing renames (Altria→Artoria, BB (Summer),
Kishinami Hakunon, Ereshkigal (Summer)). These match the JP export's name
strings and are applied **only when `build_servants` runs with the default
`region="JP"`** — the other regions' outputs feed the translation table as
values (see docs/fgo_translate.md), so their official text must survive
untouched (NA really does ship "Altria"; the translation table renames its
own `na` values). Duplicate names get ` (<class>)` suffixes with a counter
loop so JP output names are guaranteed unique — exercised by real data (Flora
in two classes); non-JP outputs skip the dedupe for the same reason.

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

**JP uses lore for the servant export.** It has to be downloaded anyway for the
costume ids every region is resolved with, and it carries the servants too, so
the CLI takes JP's servants from it and never downloads `nice_servant.json`
for JP (`cli._parse_servants`): one download and one parse serve both uses, and
JP's servants and the costume ids cannot disagree. The raw costume queries
are separate from these exports. The
other regions keep `nice_servant.{region}.json` — a lore export would only
add data they do not use.

- JP's servants are built and serialized first so the raw document is
  released before any other region is parsed, whatever the `--regions` order.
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
  the ascension is kept). The stage model behind these fields is
  docs/ascension_and_costume.md.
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
- **`Servant.costumes`** contains one `Costume` per `faces.costume` key.
  `battle_chara_id` (1) is that key, `costume_id` (2) is the Atlas ID or
  zero for an unregistered asset. `ascensions` (3) lists stages with the
  same gated skills and NPs, ignoring unlock thresholds. It is empty when
  no ascension gate exists or no stage matches. `skill_ids` (4) and
  `np_ids` (5) list the entries whose `costumes` include the asset key, in
  servant order. `appearance_ascensions` (6) describes the look.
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
- **Costume overwrites**: `ascensionAdd` carries
  per-costume overrides — Mash's Paladin costumes (17/19/20) change rarity,
  cost, ATK/HP and class passives — keyed by the small costume id
  (`Costume.costume_id`), while `individuality`, `voicePrefix` and `attribute`
  use `battleCharaId`.
- **Servant profile data**: beyond the costume names, the JP lore export
  carries each servant's `cv`, `illustrator`, `stats`, `comments` and voice
  lines under `profile`; none of it is emitted.
- **Command codes / other entity types** ( Atlas also exports
  `nice_command_code.json`) would follow the same pattern if needed.

## Servant output replacement and release review

The CLI validates the current catalog on every run. `servant_data.json` is
output only. A successful run replaces the requested servant files even if an
old file is unreadable, uses an earlier schema or contains different appearance
associations. A regional-only refresh can update shared JP evidence; the next
JP build uses that evidence without consulting previous output.

`cli._parse_servants` stages refreshed lore, raw rows, regional exports and
generated servant JSON and protobuf under `--output-dir`. All requested
regions must finish validation and serialization before promotion. Each
replacement is atomic; a failed replacement rolls back earlier ones. Process
termination during promotion can still leave a mixed set of files. Mystic
codes, craft essences and translations are generated separately.

Empty playable JP catalogs fail even on the first run. Raw caches are
excluded from release assets. After publication,
record the first tag with field 6 for Preview, verify the four assets and
decode `servant_data.pb` with both schemas. Match the `Costume` message
while retaining each repository's own `common.proto` import path.
