# Ascensions and costumes — how stages work and why

`servant_data` describes a servant's stages — its four ascensions and its
costumes — and what each stage changes: which skills and NPs exist in it, and
what a transform does to it. This is the single home for that topic: the
vocabulary, where the data comes from, how the parser derives the fields, how
a consumer uses them, and how Chaldea's battle simulator Laplace handles the
same problem. `docs/fga_data_parser.md` keeps the rest of the data-format
knowledge and a short summary of this one.

The stage and kit examples use the five-region outputs of 2026-12-14:
JP has 479 servants and 155 costumes on 121 of them; CN has
138 costumes, TW 127, KR 125, NA 120.

## The short version

- A servant is in exactly one **stage** at a time: an ascension (1–4) *or* a
  costume. A costume is a stage of its own with a single look, never "an
  ascension plus something".
- `assets.faces.ascension` and `assets.faces.costume` list the stages a
  servant has. Their keys — `1`–`4` and the costume's `battleCharaId` — are
  the keys every other stage field uses.
- `Skill` and `NoblePhantasm` say where an entry is usable: `locked` holds
  the raw gates, `ascensions` and `costumes` the resolved stages.
- `Servant.costumes` lists each costume's asset key, Atlas costume id,
  `skill_ids` and `np_ids`. `ascensions` records which stages share its
  gated skills and NPs. `appearance_ascensions` records which faces match.
- Most servants' kits do not depend on the stage beyond "skill N unlocks at
  ascension N". Only five JP servants carry stage gates in this snapshot.
- A transform overwrites the stage. Melusine's skill 3 lands on the plain 3rd
  ascension whatever costume she wore; the costume is left behind.

## Concepts

### Ascensions and the internal limitCount

The game counts five internal limitCounts for four ascensions; the 2nd
ascension spans two of them and the 4th is the final one. The parser keys
everything by the ascension, never by the internal number:

| ascension (asset key) | 1 | 2 | 3 | 4 |
| --- | --- | --- | --- | --- |
| internal limitCount | 0 | 1, 2 | 3 | 4 |
| battle-sprite stage (`commands`, `status`) | 1 | 2 | 2 | 3 |

- **Where the internal number shows up:** skill gates (`condNum` 0–4),
  `condLimitCount`, transform svals (`SetLimitCount`) and the keys of
  `ascensionAdd.lvMax` (5★ level caps 50/60/70/80/90). The parser converts
  it at the edge (`skill.LIMIT_COUNT_ASCENSION`,
  `pipeline.ASCENSION_MAX_LIMIT_COUNT`).
- **Evidence for the mapping:** Melusine's skill text
  「第1・第2段階の姿の時…第3段階の姿に変貌」 comes with `SetLimitCount: 3`,
  U-Olga Marie's `ascensionAdd` name/attribute overrides are keyed `3` and
  `4`, and Chaldea's `limitCountToDispLimitCount` is the same table.
- **Sprite stages are coarser:** `commands.ascension` and `status.ascension`
  only have keys 1–3 because the 4th ascension reuses the 3rd stage's battle
  sprite. The maps are emitted as Atlas provides them, so a consumer looking
  them up by ascension falls back from 4 to 3 itself.

### Costumes and their three ids

A costume is known under three different numbers, and each field picks one:

| id | looks like | used by |
| --- | --- | --- |
| `battleCharaId` | 6–7 digits, near the servant id (`304830`) | the keys of `assets.*.costume`, `Skill.costumes`, `NoblePhantasm.costumes`, `Costume.battle_chara_id`; the stage value in Chaldea |
| Atlas costume id | 11 and up | `equipWithTargetCostume condNum`, `SkillLocked.costume`, `Costume.costume_id`; most `ascensionAdd` costume maps |
| `costumeCollectionNo` | a small collection number | not emitted; 0 marks story variants players cannot own |

There is no formula between the first two: Mash's costume 18 is `800151`,
not `800180`. Only the lore export links them ("Costume ids and the lore
link" below).

### One stage at a time

The game — and Chaldea — treat ascensions and costumes as values of one
variable. A servant in a costume is *in that costume*, not in an ascension
wearing one: every per-stage lookup (skills, NP, traits, class passives,
sprite) is made with the costume's `battleCharaId`, and the servant's actual
ascension takes no part. A costume is only unlocked once the servant has
reached its final ascension, so in a costume the servant's ascension changes
nothing.

Two consequences run through the whole model:

- **Costumes sit at the final ascension.** Unlock thresholds never hide
  anything in a costume.
- **Only a gated kit can differ per stage.** Without a gate on a servant,
  every stage has the same kit and the stage only matters for the sprite.

### Gates and unlock thresholds are different mechanisms

| | unlock threshold | stage gate |
| --- | --- | --- |
| raw field | skill `condLimitCount` | `releaseConditions` of `condType: "equipWithTargetCostume"` |
| meaning | the ascension the entry unlocks at | the stages the entry exists in |
| applies to | skills only | skills and NPs |
| values | internal limitCount 0–4 | `condNum`: 0–4 ascension, 11+ costume id |
| in the output | shapes `ascensions` | `locked`, resolved into `ascensions` / `costumes` |

### Kits and forms

- **Kit** — the skill and NP entries available in one stage.
- **Base kit** — the ungated entries.
- **Gated kit** — the entries with an ascension gate. From that ascension on
  it *replaces* the base kit in the same slot instead of adding to it.
- **Costume kit** — the entries with a costume gate. They exist in their
  costume only, where they replace the base kit.
- **Form** — a group of stages that share a gated kit. Melusine's ascensions
  1–2 and her costumes 11 and 12 are her fairy form; ascensions 3–4 and
  costume 13 are her dragon form. The two fairy costumes have distinct looks.

## Where the data comes from

- **Servants:** JP is read from `export/JP/nice_servant_lore.json`, every
  other region from `export/{region}/nice_servant.json`. The lore export is
  the plain export plus each servant's `profile`, and it is the only place
  the costume id link exists, so it is downloaded once and serves every
  region (details and measurements: docs/fga_data_parser.md, "The lore export
  is the plain export plus `profile`").
- **Stage keys:** `extraAssets.faces.ascension` and `.costume`, exactly as
  Atlas provides them. A servant without face assets (unreleased) is resolved
  against all four ascensions. The other asset groups normally carry the same
  costume keys; `faces` is the superset (Francesca Prelati 505700 and Hyde
  600710 have a costume face with no `chara_graph`).
- **Costume id link:** `profile.costume` is keyed by `battleCharaId` and
  holds `{id, costumeCollectionNo, battleCharaId, name, shortName, detail,
  priority}`. In JP it lists 154 costumes on 120 servants — exactly the
  face-asset keys. The output has one costume more (155): Hyde 600710 carries
  the costume asset `600740`, which the lore export registers under Jekyll &
  Hyde 600700 only.
- **Per-stage overrides:** `ascensionAdd` has 29 sub-fields, each of the form
  `{ascension: {...}, costume: {...}}`. The costume sides split by key space,
  and no field mixes them: `individuality` and `voicePrefix` (121 servants)
  and `attribute` (Mash's three Paladin costumes) are keyed by
  `battleCharaId`; everything else is keyed by the small costume id — battle
  names (9 servants), NP names, file names and ruby (5), servant and detail
  names (2 and 3), Mash's rarity, cost, exp type, ATK/HP and class-passive
  overrides (Paladin costumes 17/19/20) and one skill-name override
  (106400). None of it is emitted today.
- **Raw servant responses** include `mstSvtCostume`, including the script
  omitted from `profile.costume`. See [Mélusine](https://api.atlasacademy.io/raw/JP/servant/304800)
  and [Mash](https://api.atlasacademy.io/raw/JP/servant/800100).

### Costume appearance

`Costume.appearance_ascensions` lists compatible face keys. It describes
appearance only. Each skill and NP carries its own stage availability.
Neither appearance nor availability establishes ownership or progression.

Join JP raw rows to JP lore by `(svtId, id)` and use the registered
`battleCharaId` on that form. A JP owner with costume faces needs an explicit
`profile.costume` map. Each registration needs a nonempty JP `name` and a
map key equal to `battleCharaId`. `script.supportBaseLimitCount` values 1 and 2
already name the first and second appearances. Value 3 covers `[3, 4]`
because the final portrait uses the third battle appearance. The skill
limit-count conversion does not apply. A registered ID of 11 or above
references another costume on the same owner: Mash's 20 → 17 → 3 gives asset
800210 `[3, 4]` while retaining its own kit.

An absent or null script or base allows an explicit JP title suffix `（第一再臨）`,
`（第二再臨）` or `（第三再臨）` to supply the appearance. When both sources
exist they must agree. Descriptions, unlock text and `groupIndex` are ignored.
Without evidence the list is empty; Hyde 600710's unregistered face 600740
also retains costume ID 0. Regional outputs intersect the JP result with
the form's actual face keys. Evidence with no matching key, including a
missing face ascension map, logs a warning and keeps the costume with `[]`.
Consumers should keep the current ascension for `[]`.

| Servant | Asset | Costume ID | `appearance_ascensions` |
| --- | ---: | ---: | --- |
| Mélusine 304800 | 304830 | 11 | `[1]` |
| Mélusine 304800 | 304840 | 12 | `[2]` |
| Mélusine 304800 | 304850 | 13 | `[3, 4]` |
| U-Olga Marie 4000100 | 4000130 | 11 | `[2]` |
| Mash 800100 | 800210 | 20 | `[3, 4]` |
| Shiki 102800 | 102850 | 13 | `[3, 4]` |
| Hyde 600710 | 600740 | 0 | `[]` |

The initial JP export matched the 2026-12-24 review fixture exactly:
157 assets on 123 forms, 156 registered, 71 classified on 56 forms.
Direct bases 1/2/3 accounted for 26/32/8, one used a reference and four
used the title alone. All 14 explicit titles agreed. The remaining 86
assets had no verified association. These counts describe that snapshot.

## How the parser builds it

`pipeline.build_servants` produces, per playable servant, in this order:

- **Assets** — `_build_servant_assets` copies the four `extraAssets` groups
  verbatim (`chara_graph`, `faces`, `commands`, `status`); stage keys are
  never rewritten.
- **Entries** — `_build_nps` and `_parse_skills` build `nps` and `skills`,
  dropping entries whose `functions` are empty (not live yet). Each entry's
  `releaseConditions` are collected into `locked` by `_equip_costume_locks`.
- **Stage universe** — `_servant_stages` groups actual ascension face keys,
  the `costume asset key -> costume id` mapping and the ascensions used for
  skills and NPs. Only the last can fall back to all four stages. Face keys
  must be canonical decimal strings. Aliases like `"01"` could point a
  consumer at a missing face, so the parser rejects them. An asset the lore
  export does not list maps to `None` (Hyde's).
- **Resolution** — `_resolve_stages` fills `ascensions` and `costumes`: first
  for the NPs (no threshold), then for the skills with each one's
  `condLimitCount`. Entries sharing a slot (`num`) are resolved together.
- **Costumes** — `_build_costumes` joins each costume's IDs to the JP
  appearance evidence and restricts it to available face keys.
- **Alternate forms** — `_transform_target_ids` collects every servant's
  transform targets; a second pass writes `alternate_forms_id` both ways.

**Worked example — Melusine's third skill.** The raw export carries two
skills in slot 3 (trimmed to the fields that matter):

```json
{"id": 888550, "num": 3, "condLimitCount": 3,
 "skillSvts": [{"svtId": 304800, "priority": 1, "condLimitCount": 3,
                "releaseConditions": []}]}
{"id": 888575, "num": 3, "condLimitCount": 3,
 "skillSvts": [{"svtId": 304800, "priority": 2, "condLimitCount": 3,
                "releaseConditions": [
                  {"condType": "equipWithTargetCostume", "condTargetId": 304800,
                   "condNum": 3,  "condGroup": 0},
                  {"condType": "equipWithTargetCostume", "condTargetId": 304800,
                   "condNum": 13, "condGroup": 1}]},
               {"svtId": 9943330, "priority": 1, "condLimitCount": 3,
                "releaseConditions": []}]}
```

- `_equip_costume_locks`: 888550 -> `[]`; 888575 ->
  `[{"costume": null, "ascension": 3}, {"costume": 13, "ascension": null}]`.
- `_servant_stages`: ascensions `[1, 2, 3, 4]`; costumes
  `{304830: 11, 304840: 12, 304850: 13}`.
- `_resolve_stages`, slot 3: the gated 888575 takes every ascension from 3 on
  (`[3, 4]`) and costume 13 (`[304850]`). The ungated 888550 keeps the
  ascensions its sibling does not own, but only where it is unlocked —
  `condLimitCount` 3 means 3–4 — which leaves `[]`; it keeps the other two
  costumes (`[304830, 304840]`).
- `_build_costumes`: the three asset keys match appearances `[1]`, `[2]`
  and `[3, 4]` respectively. Filtering `skills` by costume 304830 yields
  `[886450, 887450, 888550]`; 304850 yields `[886450, 887450, 888575]`.

The NP slot resolves the same way from NP 304802's conditions (`3` or `13`):
304801 gets `ascensions [1, 2]`, `costumes [304830, 304840]`; 304802 gets
`[3, 4]` and `[304850]`.

## The rules in detail

### Gates (releaseConditions)

Skill and NP entries can be pinned to specific servant stages via
`releaseConditions` with `condType: "equipWithTargetCostume"`: the entry only
exists while the servant is in that stage. `condNum` is the required
limitCount (0–4 ascensions, 11+ costumes) and `condTargetId` is the
servant's own id. Skills gate exclusively through
`skills[].skillSvts[].releaseConditions` (nice_skill entries carry no
top-level releaseConditions at all); NPs gate through
`noblePhantasms[].releaseConditions` and
`noblePhantasms[].npSvts[].releaseConditions`. The parser unions the `condNum`
values of all such conditions into `locked` gate entries —
`{"costume": limitCount}` for costume stages (11+) and
`{"ascension": limitCount}` for ascension stages (0–4), sorted by limitCount,
`[]` = ungated — so ungated base kits and gated variants that share a `num`
stay distinguishable by id + gate list. `locked` is the raw view (its costume
side is the Atlas costume id); the stages an entry is *usable* in are
resolved from it into `ascensions` / `costumes`.

Semantics: conditions are OR'd across `skillSvts`/`npSvts` entries; within one
entry's list, same-`condGroup` conditions are AND'd — observed only as
costume + `questClear` pairs (Mash's strengthened Ortinacos skills 744450 and
2162350), whose quest-clear half is ignored. Chaldea documents the same
reading for its account faker (`SvtSkillRelease.check`,
`lib/models/gamedata/skill.dart:1219-1235`: all conditions of one `condGroup`
must pass, any fully passed `condGroup` is enough).

**NP gotcha:** the top-level NP `releaseConditions` drops conditions that
`npSvts[]` still carries (Mash NP 800105 shows only costume 13 top-level;
npSvts has {12, 13}), so both sources must be scanned.

Affected servants in JP data (as of 2026-12): Mash 800100 (9 skills, 5 NPs —
gated to costumes 12, 13 and 17–20), Melusine 304800 (skill 888575, NP 304802
— dragon ascension 3 OR costume 13), Ptolemaîos 205000 (skill 2281675, NP
205002 — ascension 3), Elisabeth Báthory 306200 (NPs 306202/306204 —
ascension 3), U-Olga Marie 4000100 (all 3 skills — ascension 3). No other
servant has a single such condition, and every ascension gate in the file is
exactly `condNum: 3`. Which of the five are released differs by region
("Regional differences" below). Deliberately uncaptured: every other
release-condition mechanism — `questClear`/`svtLimit` inside these lists and
the unrelated `releaseConditions` under `extraPassive`, `skillAdd`,
`classPassive`, `overwrites` and `script.overwriteClassImageId` (shopFlagOn,
dates, exchange types — no `equipWithTargetCostume` there).

### Unlock thresholds (condLimitCount)

**Unlock ascension** is the skill-level `condLimitCount` (it always equals the
servant's own `skillSvts` row): a skill unlocks in every ascension whose
limitCount reaches it. Skills 1/2/3 use 0/1/3 — the familiar "skill N unlocks
at ascension N" — but it is read from the data, not assumed: 30 servants gate
their 3rd skill on `4` (final ascension only, e.g. 102200), Siegfried
100800's sits at `0` (both copies of 竜殺し, usable from ascension 1), and
Mash uses `0` on skill 2 and `2` on skill 3. NPs carry no `condLimitCount`.

### Resolving ascensions and costumes

`Skill` and `NoblePhantasm` carry `ascensions` / `costumes`: the stages the
entry is usable in, keyed exactly like the servant's assets — ascensions are
the keys of `assets.faces.ascension` (1–4), costumes the keys of
`assets.faces.costume`. Mystic-code skills have neither and carry empty
lists.

`pipeline._resolve_stages` resolves per slot `num`, identically for skills and
NPs (NPs have no threshold):

- a gated entry is usable exactly where one of its gates applies: an ascension
  gate `k` in every ascension whose limitCount reaches `k` — so gate 3 covers
  3 *and* 4, "the 4th follows the 3rd" — and a costume gate in that costume;
- an ungated entry wherever it is unlocked **and no slot sibling is gated**,
  so a gated kit replaces the base kit instead of adding to it;
- costumes sit at the final ascension, so unlock thresholds are not applied
  to them;
- an ascension gate other than 3 or 4 has never occurred in Atlas data. It is
  resolved by the same rule and logged as a warning
  (`pipeline.KNOWN_ASCENSION_GATES`): the "from that ascension on" reading is
  verified for gate 3 alone, and 5–10 — neither an ascension nor a costume id
  — matches no ascension at all.

This derives from Atlas data alone what Chaldea ships as a hand-maintained
hide-list in its own dataset (`ConstData.svtLimitHides`) — compared with it
stage by stage (see "Where Laplace and this parser differ" for where
Chaldea's list is behind). JP spot-checks (`ascensions` / `costumes`):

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
3rd skill, Ptolemaios' forward transform and Melusine's transform skill are
never usable in a plain ascension. The last is still usable in her costumes 11
and 12, which are her 1st/2nd-ascension looks as dresses
(簡易霊衣：妖精騎士ランスロット), while costume 13 is the dragon look — exactly
what the rule predicts. And NP `num` is 1 for every servant except 9 special
entries (Mash's `8`, NP-type-change `97`/`98`); they resolve as ordinary
ungated slots, so a consumer still picks the player-facing NP from slot 1, as
Chaldea does.

### Costume ids and the lore link

`equipWithTargetCostume condNum` 11+ is a costume *id*, while
`assets.*.costume` is keyed by the costume's `battleCharaId` (`800140` …), and
nothing in `nice_servant.json` links the two: `voicePrefix.costume` is a voice
index, and there is no formula (Mash's costume 18 is `800151`, not `800180`).
The link comes from `profile.costume` of `export/JP/nice_servant_lore.json`
(`pipeline.build_costume_lore`): 154 costumes on 120 servants on 2026-12-14.
Costume ids are region-independent master data and JP is the superset, which
is why one JP download resolves every region. A costume gate the export has
no costume for raises instead of silently misplacing the slot. Costume assets
the export lists no costume for — Hyde 600710 shares Jekyll's costume — belong
to no gate, so ungated entries stay usable in them. Both sides of the link are
emitted per costume (`Costume.battle_chara_id` / `Costume.costume_id`, the
latter 0 in Hyde's case).

### Servant.costumes and kit lookup

`Servant.costumes` holds one `Costume` per `faces.costume` asset key
(`pipeline._build_costumes`):

- `battle_chara_id` — the asset key, as in `assets.*.costume` and
  `Skill.costumes`.
- `costume_id` — the Atlas costume id, as in `SkillLocked.costume` and in the
  `ascensionAdd` maps keyed by it.
- `ascensions` — the ascensions with the same gated skills and NPs. The
  comparison ignores skill unlock thresholds because costumes have all
  unlocks. The list is empty if there are no ascension gates or no match.
- `skill_ids` and `np_ids` — IDs of entries whose `costumes` include the
  asset key, in the order they appear on the regional servant.
- `appearance_ascensions` — the face keys matching this look.

For example, Mélusine's costumes 304830 and 304840 both have
`ascensions: [1, 2]`. Their `appearance_ascensions` are `[1]` and `[2]`
respectively. Always use the appearance field when choosing a face.

| Servant | `battle_chara_id` (`costume_id`) | Matching skill IDs | Matching NP IDs |
| --- | --- | --- | --- |
| 304800 | 304830 (11), 304840 (12) | `[886450, 887450, 888550]` | `[304801]` |
| 304800 | 304850 (13) | `[886450, 887450, 888575]` | `[304802]` |
| 4000100 | 4000130 (11) | `[2516650, 2517450, 2518650]` | `[4000101]` |
| 800100 | 800140 (12) | `[457000, 459550, 460250, 744450, 2162350]` | `[800105, 800106, 800108]` |
| 800100 | 800190 (17) | `[2476450, 2550, 133550]` | `[800107, 800108]` |
| 600710 | 600740 (0) | his 5 skills | `[]` |

### Failure modes and edge cases

- **A costume gate without a costume raises.** If the lore export is missing
  or stale, `Servant …: entry … is gated to costume id(s) … that none of its
  costume assets resolve to` (`ValueError`) stops the run instead of silently
  misplacing the slot; the message points at the stale
  `nice_servant_lore.json` cache and `--force`.
- **A costume asset without a costume id is tolerated.** Hyde's `600740`
  belongs to no gate, so every ungated entry is usable in it and
  `costume_id` is 0.
- **No face assets** (unreleased servants — none in the outputs of
  2026-12-14): the servant is resolved against all four ascensions and simply
  has no costumes.
- **Mystic-code skills** never reach `_resolve_stages`: `locked`,
  `ascensions` and `costumes` stay empty.
- **Entries with empty `functions`** are dropped before resolution
  (docs/fga_data_parser.md, "Not-yet-live entries"). In JP these are six
  entries: Mash's base NP 800100 (Lord Chaldeas), both of Hyde's NPs
  600711/600712, the placeholder NP 106099 and the pending upgrades 2511650
  (106300) and 2660550 (605300) — the Hyde pair is why his costume has no
  NP, in every region.
- **Off-slot NPs** (Mash's `num` 8, NP-type-change `97`/`98`) have no gated
  sibling and stay usable everywhere.

## Transforms and alternate forms

### transformServant svals

The transform target's servant id lives in `svals[0]["Value"]` — capitalized,
never lowercase — and its ascension in `svals[0]["SetLimitCount"]`. The
self-targeting transform skills (Ptolemaios, Melusine) change the ascension;
the Prelati (505600/505700) and Flora (1002000/1002100) pairs transform into
each other. The skill's `priority` (the ascension its slot belongs to) is not
part of the model.

`SetLimitCount` is the game's internal limitCount (0–4);
`TransformDetail.ascension` carries it converted to the 1–4 ascension key the
asset maps use (`skill.LIMIT_COUNT_ASCENSION`). `0` means the transform keeps
the current stage: either `UseUserSpecifiedLimitCount: 1` (the Prelati pair)
or no `SetLimitCount` at all (the Flora pair and every NP transform). In
practice only Ptolemaios' back-transform differs from the raw value
(`SetLimitCount: 1` -> ascension 2). An unmapped limitCount raises a
`ValueError` that names the skill.

### The transform inventory

Every `transformServant` function in JP, with where its entry is usable:

| Servant | Entry | Target | `transform.ascension` | Usable in (ascensions / costumes) |
| --- | --- | --- | --- | --- |
| 304800 Melusine | skill 888550 (num 3) | self | 3 | `[]` / `[304830, 304840]` |
| 205000 Ptolemaîos | skill 2281650 (num 3) | self | 3 | `[]` / `[]` |
| 205000 Ptolemaîos | skill 2281675 (num 3) | self | 2 | `[3, 4]` / `[]` |
| 505700 Francesca Prelati | skill 2620550 (num 1) | 505600 | 0 | `[1,2,3,4]` / `[505730]` |
| 505600 François Prelati | skill 2619550 (num 1) | 505700 | 0 | `[1,2,3,4]` / `[]` |
| 1002100 Flora (hidden form) | skill 2589675 (num 3) | 1002000 | 0 | `[3, 4]` / `[]` |
| 1002000 Flora | skill 2589650 (num 3) | 1002100 | 0 | `[3, 4]` / `[]` |
| 600700 Jekyll & Hyde | NPs 600701, 600702 | 600710 | — | `[1,2,3,4]` / `[600730]` |
| 2501400 Aoko | NP 2501401 | 2501500 | — | `[1,2,3,4]` / `[]` |

Only Melusine's and Ptolemaios' transforms move the ascension, and only
Melusine has costumes to lose.

### What a transform does to the stage

- **A self-transform with an ascension** overwrites the stage: the servant is
  afterwards in that ascension, and any costume is left behind. Melusine's
  888550 is usable in costumes 304830/304840 only and lands on ascension 3,
  so she becomes the plain 3rd ascension. `TransformDetail.ascension`
  determines the destination independently of appearance compatibility.
- **Ascension `0` keeps the stage**, costume included. For a self-transform
  that is all there is to it.
- **A cross-form transform** lands on another servant (`target` is not the
  servant's own id). Re-resolve against that form's data. The stage value is
  kept unless an ascension is recorded, but a kept **costume does not
  transfer as a key**: costume asset keys belong to one form, so the new form
  never lists the old key. Hyde owns Jekyll's costume 600730 under his own
  key 600740, and François owns no costume at all for Francesca's 505730. No
  alternate form has a single gate, so its final-ascension kit is its whole
  kit: read a kept costume the new form does not list as ascension 4.

### NP transforms

A handful of NPs swap the servant into an alternate form after firing (Aoko
2501400's 逆行銀河・赤方偏移, Jekyll & Hyde's 密やかなる罪の遊戯 in both its
base and strengthened copies). The mechanism is the same `transformServant`
funcType used by skills, but inside the NP's `functions`; the target id lives
in svals `Value` (NP functions carry five per-level entries plus `svals2`–
`svals5` per-overcharge lists — the value is constant across all of them).
Their svals carry no `SetLimitCount` either, so the stage is kept exactly as
by a skill transform's ascension `0`, a costume included.
Such NPs are marked in `NoblePhantasm.targets`; unlike `SkillTarget` the
`NoblePhantasmTarget` enum is not UI-facing, so it only carries the transform
value for now — no `TransformDetail`, hence the `—` in the inventory.

### Alternate forms

Servants that transform into a *different* servant id are alternate forms:
the skill-based Prelati pair (505600↔505700) and Flora pair
(1002000↔1002100), plus the NP-based Aoko (2501400→2501500) and Jekyll & Hyde
(600700→600710) pairs. Self-transforms (Ptolemaios, Melusine — svals `Value`
equals the servant's own id) are ascension swaps, not alternate forms. The
references in `alternate_forms_id` are written bidirectionally even when the
raw data only transforms one way: the hidden alternate entries all have
`collectionNo: 0` but are `type: normal`, so they are parsed, and
2501500/600710 get synthesized back-references. Atlas's only dedicated field,
`script.transformInfo` (`saveTransform`/`saveTransformDefault`), exists solely
on the Prelati pair and is not used; `svtChange`/`overwrites` are
quest-conditional variants, not forms.

## Special servants

### Melusine 304800 — costumes are ascension forms

Her three costumes are her forms as dresses: 11 and 12 are her 1st and 2nd
ascension looks (簡易霊衣：妖精騎士ランスロット（第一再臨） and （第二再臨）),
13 is the dragon look (簡易霊衣：赤熱偏位). The gates say the same:

| Entry | ascensions | costumes | note |
| --- | --- | --- | --- |
| skills 886450, 887450 | `[1,2,3,4]` / `[2,3,4]` | all three | ordinary unlock thresholds |
| skill 888550 | `[]` | `[304830, 304840]` | the transform (-> ascension 3) |
| skill 888575 | `[3,4]` | `[304850]` | replaces 888550 in the dragon form |
| NP 304801 (Arts) | `[1,2]` | `[304830, 304840]` | |
| NP 304802 (Buster) | `[3,4]` | `[304850]` | |

Costumes 304830/304840 match `[1]` and `[2]`, 304850 matches `[3, 4]`. Her trait
overrides agree: the costume's trait list equals that of the matching
ascensions.

### Mash 800100 — costumes are kits

Mash has no ascension gate at all; her stages differ by *costume kit*: the
base kit (shield and walls), the Ortinacos kit (オルテナウス), and the Paladin
kit (パラディーン, which also changes rarity, cost, stats and class passives).
Filtering her entries by costume gives these nine kits:

| `costume_id` | Costume | `battle_chara_id` | Matching skill IDs | Matching NP IDs |
| --- | --- | --- | --- | --- |
| 11 | 常夏の水着 | 800130 | 1000, 2000, 133000, 236000 | 800101, 800104, 800108 |
| 12 | オルテナウス | 800140 | 457000, 459550, 460250, 744450, 2162350 | 800105, 800106, 800108 |
| 13 | オルテナウス（改修型） | 800150 | same as 12 | same as 12 |
| 14 | 常夏の水着Ver.02 | 800160 | same as 11 | same as 11 |
| 15 | Bright Voyager | 800170 | same as 11 | same as 11 |
| 17 | パラディーン | 800190 | 2476450, 2550, 133550 | 800107, 800108 |
| 18 | オルテナウス (story variant) | 800151 | 460250, 744450, 2162350 | 800108, 800196 |
| 19 | パラディーン (story variant) | 800200 | 970660, 2476450, 133550 | 800108, 800197 |
| 20 | 常夏の水着Ver.03 | 800210 | 2476450, 2550, 133550 | 800107, 800108 |

- The base kit is skills 1000 (slot 1), 2000 (slot 2), 133000 (slot 3, unlocks
  at ascension 2) and 236000 (slot 1, unlocks at ascension 3); base NPs are
  800101 and 800104. NP 800108 (slot 8) belongs to every costume.
- A slot can hold several entries of one kit — the original and its
  strengthened copy (459550/744450, 457000/2162350). The consumer picks the
  best available.
- Costumes 18 and 19 are story variants (`costumeCollectionNo` 0) that the
  player cannot own; they are listed because they have assets.
- Costume 20 is a swimsuit with the Paladin kit — not visible from its name,
  only from the gates.

### U-Olga Marie 4000100, Ptolemaîos 205000, Elisabeth Báthory 306200

Ascension swaps without costumes (Ptolemaios, Elisabeth) or with one costume
that keeps the base kit (U-Olga Marie):

- **U-Olga Marie:** the base kit 2516650/2517450/2518650 is usable in
  ascensions 1–2 and in costume 4000130 — the costume keeps the pre-swap kit;
  the gated kit 2512650/2513450/2514650 takes over from ascension 3. Her base
  3rd skill never becomes usable in a plain ascension.
- **Ptolemaîos:** skill 2281675 and NP 205002 exist from ascension 3 on; his
  forward transform 2281650 is never usable in a plain ascension (see the
  inventory). No costumes.
- **Elisabeth Báthory (Lancer) 306200:** collection No. 457, a different
  servant from the long-standing Lancer Elisabeth (300500). NPs only —
  306202/306204 from ascension 3 on, replacing 306201. No costumes.

### Regional differences — Typhon Ephemeros 2801100

Which of the gated servants exist differs by region. JP and CN have all five
— and CN one more: Typhon Ephemeros 2801100 carries an ascension-gated
skill-3 variant (2504900, from ascension 3 on) that JP does not have yet;
TW, KR and NA do not have her at all. The rule needs no special case: her
costume 2801130 (11) keeps the base kit in CN and matches appearance `[1]`.
TW, KR and NA have only Ptolemaios, Melusine and Mash so far (no
Elisabeth 306200, no U-Olga Marie 4000100), and NA has seven of Mash's
fourteen gated entries, TW thirteen.

### The transform pairs

- **Jekyll & Hyde (600700 -> 600710):** Jekyll owns costume 600730; Hyde, the
  hidden form, carries a second costume asset `600740` that the lore export
  does not register. It is the one costume with `costume_id` 0.
- **Prelati (505600 <-> 505700):** skill transforms that keep the stage
  (`UseUserSpecifiedLimitCount: 1`). Francesca 505700 owns costume 505730;
  her transform is usable in it. They are the only pair with
  `script.transformInfo`, which Chaldea uses for a pre-battle switch.
- **Flora (1002000 <-> 1002100):** skill-3 transforms without
  `SetLimitCount`, so the stage is kept.
- **Aoko (2501400 -> 2501500):** an NP transform, one way in the data.

## Output reference

Every stage-related field, with its protobuf field number (JSON uses the
snake_case names):

| Field | Proto | Empty or zero means |
| --- | --- | --- |
| `Servant.assets.<group>.ascension` | `ServantAssetGroup.ascension = 1` | no such asset for the group |
| `Servant.assets.<group>.costume` | `ServantAssetGroup.costume = 2` | the servant has no costumes |
| `Skill.locked`, `NoblePhantasm.locked` | `Skill.locked = 8`, `NoblePhantasm.locked = 6` | not gated |
| `SkillLocked.costume`, `.ascension` | `SkillLocked.costume = 1`, `.ascension = 2` | `null` in JSON (0 on the wire) = not that kind of gate |
| `Skill.ascensions`, `.costumes` | `Skill.ascensions = 9`, `.costumes = 10` | usable in no ascension / no costume; both empty for mystic codes |
| `NoblePhantasm.ascensions`, `.costumes` | `NoblePhantasm.ascensions = 8`, `.costumes = 9` | the same |
| `Servant.costumes` | `Servant.costumes = 12` | the servant has no costumes |
| `Costume.battle_chara_id` | `Costume.battle_chara_id = 1` | — |
| `Costume.costume_id` | `Costume.costume_id = 2` | 0 = the lore export lists no costume for the asset |
| `Costume.ascensions` | `Costume.ascensions = 3` | no ascension gates or no ascension with the same gated kit |
| `Costume.skill_ids` | `Costume.skill_ids = 4` | no usable skills |
| `Costume.np_ids` | `Costume.np_ids = 5` | no usable NPs |
| `Costume.appearance_ascensions` | `Costume.appearance_ascensions = 6` | no verified matching face; keep the selected ascension |
| `ScriptFunction.transform` | `ScriptFunction.transform = 6` (optional) | the function carries no transform detail |
| `TransformDetail.target`, `.ascension` | `TransformDetail.target = 1`, `.ascension = 2` | `ascension` 0 = the transform keeps the stage |
| `NoblePhantasm.targets` | `NoblePhantasm.targets = 5` | not a transform NP |
| `Servant.alternate_forms_id` | `Servant.alternate_forms_id = 100` | no alternate form |

A gate reads `{"costume": null, "ascension": 3}` or
`{"costume": 13, "ascension": null}` in JSON; exactly one side is set.

## Consumer guide

Keep the selected base ascension and optional costume key together in the
editor. Use the active form's `assets.faces.ascension` keys for plain choices
and its `costumes` for dressed choices. List each costume once.

| Edit | Base ascension | Equipped costume |
| --- | --- | --- |
| Choose a plain ascension with no costume | Selected key | None |
| Choose costume `100230` with `[]` | Keep current | `100230` |
| Choose `304840` with `[2]` | 2 | `304840` |
| Choose `304850` with `[3, 4]` | Keep 3 or 4, otherwise 3 | `304850` |
| Manually choose an ascension while dressed | Selected key | Keep if the list is empty or includes the key; otherwise clear |
| Clear costume | Keep current | None |

Save the base separately when equipped. For example, equipping `304850` at
4, saving, reopening and removing the costume should restore face 4. Editing
only the base under a compatible costume preserves the costume's skills and
NP. A manual ascension edit never selects another costume automatically.

A stage is one value: an ascension key (`1`–`4`) or a `battle_chara_id`.
An entry is usable in it when the stage appears in the entry's `ascensions`
or `costumes`:

```python
def usable(entries, stage):
    key = "ascensions" if stage <= 4 else "costumes"
    return [entry for entry in entries if stage in entry[key]]

skills = usable(melusine["skills"], 304830)   # -> 886450, 887450, 888550
```

For a costume, read `skill_ids` and `np_ids` directly or pass its
`battle_chara_id` to `usable()` to get the full entries. Always resolve
from the original servant. For a battle editor assuming all skills are
unlocked, use the per-slot `locked` gates for plain-stage skills.
`Skill.ascensions` also includes leveling thresholds and can hide a
transform skill at an early appearance. See the example below.

A transform moves the stage:

```python
ascension = transform["ascension"]   # ScriptFunction.transform of the skill just used
if ascension:
    stage = ascension                # a costume no longer applies
if transform["target"] != servant["id"]:
    servant = by_id(transform["target"])   # another form: re-resolve on its data
    if stage > 4 and str(stage) not in servant["assets"]["faces"]["costume"]:
        stage = 4                    # a kept costume the new form does not list
skills = usable(servant["skills"], stage)
```

- **A kept costume does not survive a cross-form transform.** With
  `transform.ascension` 0 and another form as `target`, the stage value is
  still the old costume's `battle_chara_id`, which the new form never lists:
  François has no costume for Francesca's 505730, and Hyde lists the costume
  he shares with Jekyll as 600740, not 600730. Looking the stage up as it
  stands returns an empty kit, hence the fallback above. NP transforms record
  no ascension and keep the stage the same way, so apply the same rule with
  the stage from before the NP.
- **A self-transform that lowers the stage ignores unlock thresholds.**
  `ascensions` folds in the entry's unlock threshold, which the game checks
  against the servant's ascension, not against a stage a transform set.
  Ptolemaios' back-transform lands on ascension 2, and `usable()` drops his
  forward transform 2281650 (it unlocks at 3) although the game offers it
  again there; Laplace, which never applies `condLimitCount` in battle,
  shows it. After a transform, read the kit of the new stage from `locked`
  instead: the entries one of whose gates applies there, plus the ungated
  ones of every slot no sibling is gated to there.
- **Pick one entry per slot yourself.** `num` is the slot; a slot can hold an
  entry and its strengthened copy, which the player only gains through a
  rank-up quest (`condQuestId`, not emitted), or — without a gate — several
  ranks. `servant_data` records neither priority nor `strengthStatus`;
  Chaldea sorts a slot by priority and preselects the last.
- **The player-facing NP is slot 1.** Ignore `num` 8 and 97/98 unless you
  need them.
- **Sprite assets:** for `commands` and `status`, look up ascension 4 under
  key `3`.
- **Story costumes** (`costumeCollectionNo` 0 in the lore export, e.g. Mash's
  800151/800200) are listed like any other; the id is not emitted, so filter
  by `battle_chara_id` if a player-selectable list is needed.
- **Regions:** every region is resolved with JP's costume id link. A gate
  for a costume the link does not know stops the run.

## How Chaldea's Laplace handles stages

Laplace is the battle simulator of the
[Chaldea](https://github.com/chaldea-center/chaldea) app: a headless engine
in `lib/app/battle/` (models, function executors, interactions) driven from
the formation and quest UI in `lib/app/modules/battle/`. It was the reference
for this parser's stage model, and the two agree on the rule while differing
in where the data comes from. Paths below are relative to the Chaldea
repository at commit `99989d0` (cloned 2026-12-14); `path:lines` points at the
code being described.

**What it reads.** Chaldea's own dataset (`chaldea-data/dist`), rebuilt from
Atlas: the `servants.N.json` shards hold each servant with `limits`,
`ascensionAdd`, `extraAssets` and `profile.costume`; `baseSkills.json` and
`baseTds.json` hold the skills and NPs with their
`skillSvts[].releaseConditions`; and `constData.json` holds a hand-maintained
`svtLimitHides` table. Laplace therefore sees the same gates this parser
resolves, plus a curated list that encodes their result.

### One integer for ascensions and costumes

Laplace has no costume concept next to an ascension. A servant's stage is a
single `int limitCount`: 0–4 is an ascension (the internal limitCount),
anything else is a costume and holds its `battleCharaId`. The small costume
id (11+) is accepted as an alias.

- `Servant.getLimitName` (`lib/models/gamedata/servant.dart:708-713`) calls
  anything below 10 an ascension and everything else a costume.
- `Servant.getCostume` (`lib/models/gamedata/servant.dart:703-706`) finds a
  costume by `battleCharaId` or by small id.
- `Servant.getAscended` (`lib/models/gamedata/servant.dart:715-736`) resolves
  every per-stage override: `ascension[stage]`, then `costume[stage]`, then
  — for a small id — the costume map under that costume's `battleCharaId`,
  and the reverse. This is why the two key spaces of `ascensionAdd` never
  matter to Laplace.
- `Servant.battleCharaToLimitCount` (`lib/models/gamedata/servant.dart:553-555`)
  maps a `battleCharaId` to the small id, for `traitAdd` rows keyed by it.

`Servant.limits` (`lib/models/gamedata/servant.dart:193-194`) lists the
ascension rows only (`SvtLimitEntity`, :1302-1346, commented "until
2024/7/7, only limit 0-4, no costume"). Costumes are not rows of it; they
exist as `profile.costume` and as asset keys.

### Choosing a stage before battle

The stage lives on `PlayerSvtData.limitCount`
(`lib/app/battle/models/user.dart:12-49`, default 4). Every place it is
written:

- **Default** — 4, the final ascension (`user.dart:17`, reset at :81).
- **Battle-sim defaults** for servants the user does not track —
  `defaultLvs.limitCount` (`user.dart:178`), an ascension only:
  `PlayerSvtDefaultData.validate()` clamps it to 0–4
  (`lib/models/userdata/battle.dart:755`).
- **An owned servant's plan** — `plan.ascension`, an ascension only:
  `SvtPlan.ascension` is documented `// 0-4` and clamped to that range in
  `validate()` (`lib/models/userdata/userdata.dart:513-522`, :608-612).
  Costume *ownership* is a separate map, `SvtPlan.costumes`
  (`battleCharaId -> 0/1`), and never feeds the battle stage.
- **A saved team** — `SvtSaveData.limitCount`, an untyped int that
  round-trips whatever was saved, `battleCharaId` included (`user.dart:377`,
  :450; `lib/models/userdata/battle.dart:422-431`).
- **A support servant** — `useLimitCount ?? limitCount` of the support entry
  (`lib/app/modules/battle/formation/svt_option_editor.dart:1518`).
- **The picker** (below).
- **A transform** — `SetLimitCount` (below).

Enemies read theirs live from the quest: `niceEnemy!.limit.useLimitCount`
(`lib/app/battle/models/svt_entity.dart:51`,
`lib/models/gamedata/quest.dart:1374`).

**The picker.** The formation editor's stage button lists ascensions and
costumes as one menu (`svt_option_editor.dart:553-616`): the ascensions from
`{0, ...faces.ascension.keys}` (:595-598), then one entry per
`faces.costume` key, named from the lore costume (:600-607). Picking one
stores the value in `limitCount` (:583) — for a costume, its `battleCharaId`
— and re-selects the slot's skill and the NP only where the shown list
changed (:568-587), so a manual rank-up choice survives a stage switch that
does not affect it.

### The kit of a stage

Skills and NPs are never filtered by stage at grouping time.
`Servant.preprocess` (`servant.dart:437-461`) groups all skills by
`skillSvt.num`, sorted by priority, and all NPs by `svt.num` (dropping the
NPs a `svtChange` replaces). Stage filtering is purely subtractive, at lookup
time:

- `BattleUtils.getShownSkills(svt, limitCount, skillNum)`
  (`lib/app/battle/utils/battle_utils.dart:557-571`): the slot's grouped
  skills minus every id listed under `activeSkills[skillNum]` in the
  servant's `svtLimitHides` rows that match the stage.
- `BattleUtils.getShownTds(svt, limitCount)` (`battle_utils.dart:547-555`):
  the same for `groupedNoblePhantasms[1]`, the player-facing NP slot, against
  the rows' `tds`.
- `ConstData.getSvtLimitHides(svtId, limitCount)`
  (`lib/models/gamedata/const_data.dart:181-187`) keeps the rows whose
  `limits` contain the stage (or -1). A row is
  `{limits, tds, activeSkills, classPassives, addPassives}` (:1270-1288);
  `classPassives` is never read, and `addPassives` only to hide append
  skills.

```dart
// battle_utils.dart:565-569
final hideActives = ConstData.getSvtLimitHides(
  svt.id,
  limitCount,
).expand((e) => e.activeSkills[skillNum] ?? []).toList();
shownSkills.removeWhere((niceSkill) => hideActives.contains(niceSkill.id));
```

The rows' `limits` mix all three encodings side by side — ascension
limitCounts, small costume ids and `battleCharaId`s; `-1` matches every
stage. As shipped in `constData.json` (2026-12-13), read as "in these stages,
hide these":

| Servant | `limits` | Hidden skills (slot: ids) | Hidden NPs |
| --- | --- | --- | --- |
| all servants | `-1` | — | — (append passives only) |
| 106000 | `-1` | — | 106099 |
| 304800 | `0,1,2,11,304830,12,304840` | 3: 888575 | 304802 |
| 304800 | `3,4,13,304850` | 3: 888550 | 304801 |
| 800100 | `0,1,2,3,4,11,800130,14,800160,15,800170` | 1: 459550, 744450, 2476450 · 2: 460250, 2550, 970660 · 3: 457000, 2162350, 133550 | 800105, 800106, 800107, 800108, 800196, 800197 |
| 800100 | `12,800140,13,800150,18,800151` | 1: 1000, 236000, 2476450 · 2: 2000, 2550, 970660 · 3: 133000, 133550 | 800100, 800101, 800104, 800102, 800107, 800108, 800196, 800197 |
| 800100 | `17,800190,19,800200` | 1: 1000, 236000, 459550, 744450 · 2: 2000, 460250, 970660 · 3: 133000, 457000, 2162350 | 800100, 800101, 800104, 800102, 800105, 800106, 800108, 800196, 800197 |
| 205000 | `0,1,2` | 3: 2281675 | 205002 |
| 205000 | `3,4` | 3: 2281650 | 205001 |
| 4000100 | `0,1,2` | 1: 2512650 · 2: 2513450 · 3: 2514650 | — |
| 4000100 | `3,4` | 1: 2516650 · 2: 2517450 · 3: 2518650 | — |

What is left after the hides is the stage's kit. The parser derives stage
availability from gates (see "Where Laplace and this parser differ").

**Preselection.** `PlayerSvtData.updateRankUps` (`user.dart:219-283`) picks
the active skill of each slot and the NP for the current stage: the *last*
shown entry, the highest priority (`tds.last` :227, `validSkills.last` :264),
restricted to what the player's region has released. `condLimitCount` plays
no part in battle; it only decorates the servant page with an info icon
(`hasUnusualLimitCond`, `lib/app/modules/servant/tabs/skill_tab.dart:21-26`).

**In battle**, `BattleServantData.fromPlayerSvtData`
(`svt_entity.dart:202-304`) takes the preselected `settings.skills[num - 1]`
as each slot's base skill. Its rank-up provision is the slot's whole
*grouped* list plus the `script.skillRankUp` ids (:256-290) — the hide-list
is not applied there; only the base skill reflects the stage.

### Everything else that depends on the stage

The stage is not only about kits. Each of these is resolved for the current
`limitCount` through `getAscended` — costume map, then ascension map, then
the servant-wide value:

- **Stats:** `Servant.growCurveForLimit` (`servant.dart:246-262`) applies the
  stage's `overwriteAtkBase/Max`, `overwriteHpBase/Max` and
  `overwriteExpType`; HP and ATK at battle start come from it
  (`svt_entity.dart:219`).
- **Class passives:** `activateClassPassive` (`svt_entity.dart:437-488`)
  replaces the servant's passives with `overwriteClassPassive` for the stage
  when it has one (:441), else uses `classPassive` (:453).
- **Traits:** `getBasicSvtTraits` (`svt_entity.dart:854-897`) takes
  `ascensionAdd.individuality2.all[limitCount]` when non-empty (:860), else
  the base traits; adds the `traitAdd` rows whose `limitCount` is the stage
  or — bridged through `costume[limitCount]?.id` — the small costume id
  (:869-871); and swaps the attribute trait when `attribute.all[limitCount]`
  overrides the attribute (:879).
- **Rarity, attribute and cost:** the getters at `svt_entity.dart:334-336`
  and :360-372, and the team cost's `overwriteCost` (`user.dart:625-633`).
- **Name and icon:** the battle-log name (`lBattleName`,
  `svt_entity.dart:37-49`) and `Servant.ascendIcon` (`servant.dart:579-605`),
  which picks from `faces.ascension`, or from `faces.costume` by
  `battleCharaId` or small id — and falls back to the first ascension face
  when the stage exists on no map of the servant (:596, :601).

In practice only Mash's Paladin costumes (17/19/20) use the stat, rarity,
cost and class-passive overwrites, and only they override the attribute;
trait overrides are common — Atlas's `ascensionAdd.individuality` carries a
non-empty list for 56 costumes on 47 servants.

### Stage to display mappings

Chaldea keeps five tables for the internal limitCount. Each row maps the
value in the column header to the cell; ours is the first row:

| Mapping | 0 | 1 | 2 | 3 | 4 |
| --- | --- | --- | --- | --- | --- |
| internal -> our ascension key (`skill.LIMIT_COUNT_ASCENSION`) | 1 | 2 | 2 | 3 | 4 |
| internal -> stage (`BattleUtils.limitCountToStage`, `battle_utils.dart:543-545`) | 1 | 2 | 2 | 3 | 3 |
| internal -> display (`Servant.limitCountToDispLimitCount`, `servant.dart:557-559`) | 1 | 2 | 2 | 3 | 3 |
| internal -> display (`BattleUtils.limitCountToDisp`, `battle_utils.dart:539-541`) | 0 | 2 | 2 | 3 | 4 |
| display -> internal (`Servant.dispLimitCountToLimitCount`, `servant.dart:561-563`) | 0 | 0 | 2 | 4 | 4 |
| display -> lowest internal (`Servant.dispLimitCountToMinLimitCount`, `servant.dart:565-567`) | 0 | 0 | 1 | 3 | 4 |

The last three take or return a *displayed* ascension. Of the three
internal-to-display tables (rows 2–4), two collapse the 4th ascension onto the
3rd, as our `commands`/`status` maps do; only `limitCountToDisp` keeps a 4th
key, as our `faces` map does — and it maps 0 to 0, which `ascendIcon` resolves
by falling back to the first face. All of them pass costume values through
unchanged.

### Transforms in battle

A `transformServant` function reaches `TransformServant.transformServant`
(`lib/app/battle/functions/transform_servant.dart:12-31`), which loads the
target servant from `svals.Value` and, for an ally, calls
`BattleServantData.transformAlly` (`svt_entity.dart:1426-1508`):

- **The servant is swapped first:** `niceSvt = targetSvt` (:1428). For a
  self-transform that changes nothing.
- **The stage is overwritten:** `playerSvtData.limitCount = SetLimitCount`,
  unless `UseUserSpecifiedLimitCount == 1` (:1429-1436). A costume stage is
  simply replaced by an ascension.

```dart
// svt_entity.dart:1429-1436
final limitCount = dataVals.SetLimitCount;
if (limitCount != null) {
  if (dataVals.UseUserSpecifiedLimitCount == 1) {
    // limitCount unchanged
  } else {
    playerSvtData!.limitCount = limitCount;
  }
}
```

- **Skills are rebuilt** for the new servant and stage: each slot's grouped
  skills minus the hides for `limitCount` (:1440-1446). The slot's base skill
  is carried over by id, else by `strengthStatus`, else the highest priority,
  and the cooldown already charged is kept (:1448-1467).
- **The NP is rebuilt** the same way, in the slot of the current NP
  (:1474-1482).
- **Stats and passives follow** (:1488-1507) — except for Jekyll & Hyde, which
  returns before that (:1484).

Three things are worth knowing here. The rebuilt ATK/HP come from the raw
`atkGrowth`/`hpGrowth` (:1488-1496), not from `growCurveForLimit`, and the
passives are re-applied from `targetSvt.classPassive` (:1502), not from
`overwriteClassPassive` — after a transform, stage overwrites are skipped.
A transform without `SetLimitCount` hands `null` down, for which
`getSvtLimitHides` returns *every* row of the servant (:1442-1446, :1476) —
harmless today, because only Melusine and Ptolemaios carry `SetLimitCount`
and no other transform servant has a row. And a kept costume stage that the
new servant does not have (`UseUserSpecifiedLimitCount`, cross-form) simply
matches no row and no map.

Command cards are re-fetched after a transform because "the actor might have
transformed" (`lib/app/battle/models/battle.dart:1080-1081`); each card is
stamped with the stage it was built for (`svtLimit: limitCount`,
`svt_entity.dart:668`). Enemies transform through the quest's
`DeckType.transform` deck instead (`transform_servant.dart:46-55`).

**The worked example, in Chaldea's own tests:** `transformSvt 304800 asc 11`
(`test/app/battle/functions/function_executor_test.dart:1192-1217`) puts
Melusine in costume `304830` — the name says "asc 11", the code stores the
`battleCharaId` — checks that her NP is Arts, fires skill 3, and checks that
the NP is now Buster. That is the whole story in one test: the costume stage
selects NP 304801 and skill 888550; the skill overwrites the stage with
ascension 3; the rebuilt NP is 304802.

**Before the battle**, a separate switch covers the servants that start
transformed — the Prelati pair, through `script.transformInfo.saveTransform`.
`PlayerSvtData.loadTransformSvt` (`user.dart:113-129`) resolves the other
form and `updateRankUps` re-selects from it *at the same `limitCount`*; the
switch is only offered when `saveTransform > 0`
(`svt_option_editor.dart:239-292`). Enemy break-gauge shifts and order-change
swaps replace the whole `QuestEnemy` (`shift`, `skillShift`, `changeServant`,
`svt_entity.dart:1385-1424`), so the stage changes with it.

### Other places stages show up

- **Servant page, Mash:** `TransformSvtProfileTabber`
  (`lib/app/modules/servant/tabs/_transform_tabber.dart:13-39`) builds one
  tab per costume kit from hard-coded groups — `[12, 13, 18]` Ortinacos,
  `[17]` Paladin, `[19]` story; costume 20 is in none, as in the hide-list —
  by collecting the skills and NPs whose `equipWithTargetCostume` conditions
  name one of them (:57-104), and derives the normal tab by subtracting
  those. Every other servant gets one tab per `transformServant` target
  instead (:41-53).
- **NP-damage ranking**
  (`lib/app/modules/battle/td_damage/model.dart:100-155`) enumerates
  `svt.limits.keys` and `svt.costume.keys` as one list, drops stages whose
  trait set repeats, and adds a variant with skill 3 removed — for
  Melusine's first two ascensions and costumes 11/12, for Ptolemaios in every
  ascension (:120-135).
- **Account faker:** an NP is offered only when its release conditions pass, a
  costume gate meaning "the costume is owned" (`_isTdAvailable`,
  `lib/app/faker/enhance/svt_combine.dart:919-934`); skills are filtered by
  `limitCount >= condLimitCount` and not by costume at all (:574-583).
  Ownership stores small costume ids, negative while locked
  (`lib/models/gamedata/mst_tables.dart:713-717`).
- **Upload validation** re-checks the chosen skills, NP and traits against
  `getShownSkills`/`getShownTds` (`lib/app/battle/utils/battle_logger.dart:262`,
  :304-330).

### Mapping Laplace onto servant_data

| Laplace | servant_data |
| --- | --- |
| `limitCount` 0–4 | the ascension key, a key of `assets.faces.ascension` |
| `limitCount` = `battleCharaId` | the key of `assets.faces.costume`, `Costume.battle_chara_id` |
| small costume id (`condNum`, `profile.costume[].id`) | `Costume.costume_id`, `SkillLocked.costume` |
| `faces.ascension.keys` and `faces.costume.keys` | the same two key sets, verbatim |
| `getShownSkills` / `getShownTds` | the entries whose `ascensions` or `costumes` contain the stage |
| `svtLimitHides` rows (`limits`) | `Skill.locked` and `NoblePhantasm.locked` resolved by `_resolve_stages` |
| `updateRankUps` (the `.last` entry) | not modelled — the consumer picks; entries keep Atlas order |
| `transformAlly` with `SetLimitCount` | `TransformDetail.ascension` on the `transform` function (0 = kept) |
| pre-battle `saveTransform` switch | `Servant.alternate_forms_id` |
| `growCurveForLimit`, `overwriteClassPassive`, `individuality2`, `attribute`, `overwriteCost` | not emitted |

A Laplace-style consumer written against `servant_data` needs one stage value
— an ascension key or a `battle_chara_id` — and nothing else: filter `skills`
and `nps` by it.

### Where Laplace and this parser differ

- **Source of the tie.** Chaldea curates `svtLimitHides`; the parser derives
  the same grouping from the gates. Compared stage by stage (leaving out
  unlock thresholds, which Laplace does not apply), the two give the same kit
  for every stage of Melusine and Ptolemaios, for the ascensions of U-Olga
  Marie and for every obtainable costume of Mash but one. They part ways in
  five places — the list is behind the data:
  - it has no row for Elisabeth 306200, so Laplace offers all three of her
    NPs in every ascension where the gates replace 306201 from ascension 3;
  - no row names U-Olga Marie's costume 4000130 either: her two rows cover
    limitCounts 0–4 only, so nothing is hidden in the costume and Laplace
    shows both kits where the gates give it the base kit of ascensions 1–2;
  - it predates costume 20 (常夏の水着Ver.03, `800210`): Chaldea's
    dataset lists the costume, but no row names it, so nothing is hidden for
    it and all three kits are shown; the gates put it in the Paladin kit;
  - it lumps the story variants with their obtainable counterparts (18 with
    12/13, 19 with 17), whereas the gates give them entries of their own: for
    costume 19 Laplace shows skill 2550 and NP 800107 where the gates give
    970660 and 800197, and for costume 18 it shows the Ortinacos NPs
    800105/800106 and the un-strengthened 459550/457000 where the gates give
    NP 800196 and neither skill.
- **Unlock thresholds.** Laplace never checks `condLimitCount` in battle;
  the parser records it in `ascensions`.
- **Look ascension.** The parser exports verified matches in
  `Costume.appearance_ascensions`.
- **After a transform,** Laplace's stats and passives skip the stage
  overwrites; `servant_data` carries no stats at all.

## Verifying the data

The queries used for this document, run against the parser's outputs:

```bash
# every costume with verified appearance keys
jq -c '.[] | .id as $id | .costumes[] | select(.appearance_ascensions != [])
  | {servant: $id, battle_chara_id, costume_id, appearance_ascensions}' servant_data.json

# one costume's kit
jq '.[] | select(.id == 800100) | .costumes[] | select(.battle_chara_id == 800190)
  | {ascensions, skill_ids, np_ids}' servant_data.json

# every skill transform and where its skill is usable
jq -r '.[] | .id as $id | .skills[] | . as $s | .functions[] | select(.transform)
  | "\($id)\t\($s.id)\t-> \(.transform.target) ascension \(.transform.ascension)\t\($s.ascensions)\t\($s.costumes)"' servant_data.json

# consistency: every matching appearance has a face asset (prints nothing)
jq -r '.[] | . as $s | .costumes[] | . as $c
  | .appearance_ascensions[] | tostring as $key
  | select($s.assets.faces.ascension[$key] == null)
  | [$s.id, $c.battle_chara_id, $key]' servant_data.json
```

## Related reading

- docs/fga_data_parser.md — "Servant assets" (the asset maps), "The lore
  export is the plain export plus `profile`" (why one JP download serves
  every region), "Not-yet-live entries", the schema decisions and the future
  ideas on costumes.
- plans/costume-locked-skills-and-nps.md — how the raw gates were found and
  why they are a `SkillLocked` message.
- plans/np-transform-and-alternate-forms.md — transform NPs and
  `alternate_forms_id`.
- plans/ascension-and-costume-skill-availability.md — the resolution rule,
  `Servant.costumes`, and the measurements behind them.
