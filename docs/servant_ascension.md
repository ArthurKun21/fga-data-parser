# Servant ascension, costumes and transforms — findings and references

Evidence behind the ascension-stage skill data (`Skill.unlock_ascension`,
`locked`, `TransformDetail.ascension`) and its coordination with
the asset maps. [fga_data_parser.md](./fga_data_parser.md) explains the output;
this file keeps where each fact comes from, the data it was checked against and
the edge cases. When the data moves, re-check it with the queries in the last
section.

Statements are marked **inferred** where they follow from the data rather than
being documented by Atlas or Chaldea; everything else was read from the cited
source or produced by one of the listed queries.

## Snapshots

| Source | Version | Note |
|---|---|---|
| Atlas `nice_servant.json` (JP) | cached 2026-11-15 | 490 entries: 477 `normal`, 1 `heroine` (Mash), 12 `enemyCollectionDetail` |
| Atlas `basic_servant.json` (JP) | cached 2026-12-07 | 487 entries: 474 `normal`, 1 `heroine`, 12 `enemyCollectionDetail` |
| Atlas `nice_servant.na.json` | cached 2026-11-15 | cross-check only |
| [chaldea](https://github.com/chaldea-center/chaldea) | `a05e5b04534b02ca57f7c117a90f82981ffac424` (2026-12-03) | every `path:line` below refers to this commit |
| [chaldea-data](https://github.com/chaldea-center/chaldea-data) | `dc4281fba6382dfe68ffa1367a1d48a691cbef4b` (2026-12-06) | game data timestamp 1796569579 (2026-12-06 15:06 UTC) |
| [fgo-game-data](https://git.atlasacademy.io/atlasacademy/fgo-game-data) (JP) | `b1f02ade2f00893c9e9aa0583061b0e107b91819` (2026-12-07) | `master/mstSvtCostume.json` for the costume ascension bases |

The chaldea clone used for the investigation lived in `/tmp`, so cite it by
commit:
`https://github.com/chaldea-center/chaldea/blob/a05e5b04…/<path>#L<start>-L<end>`.

## The stage model

| Raw `limitCount` | 0 | 1 | 2 | 3 | 4 |
|---|---|---|---|---|---|
| ascension stage (output; key of `faces`, `chara_graph`, `transform_group`) | 1 | 2 | 2 | 3 | 4 |
| sprite stage (raw key of `commands`, `status`) | 1 | 2 | 2 | 3 | 3 |

- A **stage** is 1–4. It is the key of every `ascension` asset map and the value
  of every ascension in the stage data. The parser copies sprite `"3"` under
  `"4"` so all four groups answer all four stages.
- A **costume stage** is the costume id (11+). Its assets are keyed by figure id
  (`costumes[].battle_chara_id`), which is the bridge.
- **Lookup:** stage → `assets.<group>.ascension[str(stage)]`; costume id →
  `costumes[id].battle_chara_id` → `assets.<group>.costume[str(figure)]`.
- **Code:** `ASCENSION_STAGE_BY_LIMIT_COUNT`, `ascension_stage()` and
  `COSTUME_ID_MIN` in `src/fga_data_parser/skill.py`; `_ASCENSION_GATE_STAGES`,
  `_parse_skills`, `_equip_costume_locks`, `_gate_stages`, `_build_costumes`,
  `_resolve_costume_ascension` and `_build_servant_assets` in
  `src/fga_data_parser/pipeline.py`; `load_costume_bases` in
  `src/fga_data_parser/game_data.py`.

## Atlas references

Atlas has no field documentation this work relied on; the references are the
export files themselves. `https://api.atlasacademy.io/` renders its page with
JavaScript and cannot be fetched statically.

### Endpoints (`src/fga_data_parser/cli.py`)

- `https://api.atlasacademy.io/export/{region}/nice_servant.json` (`SERVANT_URL`)
- `https://api.atlasacademy.io/export/{region}/basic_servant.json` (`BASIC_SERVANT_URL`)
- Images: `https://static.atlasacademy.io/{region}/…`

### Image URL patterns

| Map | Pattern | Example |
|---|---|---|
| `faces.ascension` | `Faces/f_<svtId><figure 0–3>.png` | `f_3048000.png` … `f_3048003.png` (keys `"1"`–`"4"`) |
| `charaGraph.ascension` | `CharaGraph/<svtId>/<svtId>a@1.png`, `a@2`, `b@1`, `b@2` | `304800a@1.png` … `304800b@2.png` |
| `commands.ascension` | `Servants/Commands/<svtId>/card_servant_<1–3>.png` | `card_servant_1.png` … `card_servant_3.png` |
| `status.ascension` | `Servants/Status/<svtId>/status_servant_<1–3>.png` | `status_servant_1.png` … `status_servant_3.png` |
| `*.costume` | the same shapes under the **figure** id | Mash's costume 12 → `Faces/f_8001400.png`, `CharaGraph/800140/800140a.png`, `Commands/800100/card_servant_12.png` |
| `faces.transformGroup` | `Faces/f_<svtId><figure>_group.png` | `f_5056000_group.png` |
| `spriteModel.ascension` | `Servants/<svtId or figure>/manifest.json`, keyed by `limitCount` | 304800 → 304810 → 304820 |

### Fields of `nice_servant.json`

| Field | Holds | On the JP snapshot | Read by |
|---|---|---|---|
| `type` | servant kind | `normal` 477, `heroine` 1, `enemyCollectionDetail` 12 | `PLAYABLE_TYPES` |
| `collectionNo` | 0 = not obtainable | 4 playable servants (the hidden forms) | sorting; empty `chara_graph` rule |
| `limits` | stats per ascension | 5 entries (keys 0–4) on every playable servant | nothing |
| `ascensionMaterials` | cost per ascension step | keys `"0"`–`"3"` on 475 playable servants; empty for Mash and two hidden forms | nothing |
| `ascensionImage` | conditions for showing an ascension's art | no conditions on any playable servant (JP and NA) | nothing |
| `ascensionAdd` | per-stage overrides, 29 keys | present on every servant | nothing |
| `extraAssets.<group>.<map>` | image URLs | [Assets](#assets) | `charaGraph`, `faces`, `commands`, `status` |
| `skills[].condLimitCount` | `limitCount` a skill unlocks at | all raw entries, non-playable included: 0 → 605, 1 → 596, 2 → 7, 3 → 568, 4 → 31 | `unlock_ascension` |
| `skills[].skillSvts[].releaseConditions[]` | skill stage gates | 78 conditions on 4 servants (72 of them Mash's, over every row) | `Skill.locked` |
| `noblePhantasms[].releaseConditions[]` and `npSvts[]` | NP stage gates | 10 + 13 conditions on 4 servants | `NoblePhantasm.locked` |
| `…releaseConditions[]`: `condType`, `condTargetId`, `condNum`, `condGroup` | one gate | `condNum` ∈ {3, 12, 13, 17, 18, 19, 20}; `condTargetId` is always the owning servant | `_equip_costume_locks` |
| `functions[]` with `funcType: "transformServant"` | a transform | 10 functions: 7 in skills, 3 in NPs | `transform.ascension`, `NoblePhantasm.targets` |
| `svals[]`: `Value`, `SetLimitCount`, `UseUserSpecifiedLimitCount`, `ActSelectIndex` | transform target and stage | [Transforms](#transforms) | `TransformDetail`, `act_select_index` |
| `script.transformInfo` | `saveTransform`, `saveTransformDefault` | Prelati pair only | nothing |
| `svtChange` | quest-conditional variants | 12 servants | nothing |
| `overwrites` | per-servant overrides | 106000 only | nothing |

### Fields of `basic_servant.json`

| Field | Holds | On the JP snapshot | Read by |
|---|---|---|---|
| `costume` | map keyed by `battleCharaId` | rows `{id, costumeCollectionNo, battleCharaId, shortName}` | `_build_costumes` |
| row `id` ≥ 11 | costume id = the costume stage | largest is 20 | `Costume.id`, gate ids |
| row `id` < 11 | ascension-form row (empty `shortName`) | sets vary, see [Costumes](#costumes) | skipped |
| `costumeCollectionNo` | release number; 0 = story-only | Mash's 18 and 19 | `Costume.costume_collection_no` |

The file has no entry for the four hidden forms, so they get no `costumes`.
There is no ascension binding here.

### Fields of `mstSvtCostume.json` (game data)

| Field | Holds | Read by |
|---|---|---|
| `svtId` | owning servant id | key of the costume map |
| `id` | costume id 11+ | `Costume.id` |
| `script.supportBaseLimitCount` | stage 1–4, or another costume id | `Costume.ascension` via `_resolve_costume_ascension` |
| `shortName`, `costumeCollectionNo`, `groupIndex`, `releaseInfo`, ... | names, release data, kit group | nothing (names come from `basic_servant`) |

The file exists for every region, but only the JP branch has
`supportBaseLimitCount` values.

## Chaldea references

All paths are in the chaldea repository at the commit above.

| `path:lines` | What it shows | What this project took from it |
|---|---|---|
| `lib/models/gamedata/servant.dart:25-30` | `kSuperAokoSvtId`, `kHydeSvtId`, `kFrancescaSvtId`, `kPlayableTransformSvtIds` (the four hidden forms) and a hand-picked icon for Super Aoko | the list of transform-only forms |
| `lib/models/gamedata/servant.dart:491-499` | `shouldBordered`: hidden forms and `script.transformInfo` servants are treated like obtainable ones | confirmation that these forms are meant to be played |
| `lib/models/gamedata/servant.dart:503-530` | `customIcon`: `faces.transformGroup[ascension] ?? faces.ascension[ascension] ?? icon`; a quest-gate fallback through `ascensionImage` | `transformGroup` is preferred over the plain face |
| `lib/models/gamedata/servant.dart:553-555` | `battleCharaToLimitCount`: figure id → costume id | the figure ↔ costume bridge |
| `lib/models/gamedata/servant.dart:557-567` | `limitCountToDispLimitCount`, `dispLimitCountToLimitCount`, `dispLimitCountToMinLimitCount` | the game's display numbering |
| `lib/models/gamedata/servant.dart:579-605` | `ascendIcon`: index < 10 is a limitCount, 10–99 a costume id, ≥ 100 a figure id | one stage index for ascension and costumes |
| `lib/models/gamedata/servant.dart:703-713` | `getCostume` accepts a costume id or a figure id; `getLimitName` labels anything below 10 an ascension | the 10/11 boundary |
| `lib/models/gamedata/servant.dart:1193-1212` | `ExtraAssets` key comments: `charaGraph`/`faces` 1,2,3,4; `charaFigure`/`commands`/`status` 1,2,3 "dispLimitCount" | the two key schemes |
| `lib/app/battle/utils/battle_utils.dart:539-545` | `limitCountToDisp = {0:0, 1:2, 2:2, 3:3, 4:4}`, `limitCountToStage = {0:1, 1:2, 2:2, 3:3, 4:3}` | the stage model table |
| `lib/app/battle/utils/battle_utils.dart:547-571` | `getShownTds` / `getShownSkills` remove what the hide table lists for a limitCount | which skill ids belong to which stage |
| `lib/models/gamedata/skill.dart:1189-1202` | `SvtSkillRelease`: `equipWithTargetCostume` "for Mash and Melusine"; `condNum` is the "display limitCount"; `questClear` and `svtLimit` are ignored | the meaning of `condNum`; ignoring other condition types |
| `lib/models/gamedata/skill.dart:306` | append passives are removed through the hide table's `addPassives`, which is what the global `-1` row carries | out of scope |
| `lib/app/battle/models/svt_entity.dart:1426-1508` | `transformAlly`: reads `Value`, `SetLimitCount`, `UseUserSpecifiedLimitCount`, rebuilds skills and NPs on the target, early-returns for 600700 | the transform svals semantics |
| `lib/models/gamedata/const_data.dart:181-187`, `:1270-1288` | `getSvtLimitHides` merges the global `-1` row with the servant's rows and filters by limitCount; `SvtLimitHide {limits, tds, activeSkills, classPassives, addPassives}` | the shape of Chaldea's table |
| `lib/models/gamedata/mst_tables.dart:487-507` | a user servant's `limitCount`, `dispLimitCount`, `imageLimitCount`, `commandCardLimitCount`, `iconLimitCount`, `portraitLimitCount`, each with a `2` copy for the transformed form | the game keeps one display limitCount per asset kind |
| `lib/models/gamedata/quest.dart:1355-1374` | an enemy's same fields; `useLimitCount` prefers `dispLimitCount` when `limitCount` is 0 | enemies report the stage differently |
| `lib/app/modules/battle/formation/svt_option_editor.dart:554-607` | the ascension/costume picker; on pick it recomputes skills and NPs through `getShownSkills` | the consumer flow |
| `lib/app/modules/import_data/sniff_details/report/report.dart:536-548` | support image: `status.ascension[dispLimitCount] ?? status.costume[dispLimitCount]`, costume fallback through the figure id, then `values.last` | the three-key gap the stage-4 alias closes |
| `lib/app/modules/battle/quest/enemy_edit.dart:196-231` | enemy limitCount normalisation: `dispLimitCount` when `limitCount` is 0, costume id → figure id | stage values can arrive as costume ids |
| `lib/app/faker/enhance/svt_combine.dart:828-866` | "ascension stage (battle model)" picker built from `limitCountToDispLimitCount` plus obtainable costumes (`costumeCollectionNo > 0`) | the obtainable-costume test |
| `lib/app/modules/bond/servant_bond_ce_table.dart:324-330` | bond CE art: below 10 is an ascension, mapped with `limitCountToStage` | the three-key scheme elsewhere |
| `lib/models/userdata/userdata.dart:50-51`, `:126-127`, `:517` | `svtAscensionIcon` is 1–4 (-1 = the servant's own); `SvtPlan.ascension` is 0–4 | Chaldea keeps both numberings on purpose |
| `lib/app/modules/servant/tabs/illustration_tab.dart:24-27`, `:66-73` | gallery options from `faces.ascension` keys; `transformGroup` shown with the ascension art | `transformGroup` is gallery material |
| `lib/app/modules/servant/servant.dart:100-105` | servant page art: `charaGraph.ascension[ascension] ?? first` | a call site that mixes the two numberings |

chaldea-data:

- `dist/constData.json` → `svtLimitHides`: the hand-authored hide table,
  reproduced in [Chaldea's hide table](#chaldeas-hide-table).
- `mappings/costume_names.json`: translated costume names, unread (see Future
  ideas in fga_data_parser.md).

## Findings

### Unlock

`skills[].condLimitCount` is the `limitCount` a skill unlocks at: 0, 1 and 3
for slots 1, 2 and 3. The parser converts it to a stage, so the output reads
1, 2 and 3: 605 skills at stage 1, 602 at stage 2, 567 at stage 3 and 31 at
stage 4.

Exceptions to the slot rule:

| Case | Servant | Skills |
|---|---|---|
| slot 3 at `limitCount` 4 (quest-gated interlude skills) | 31 skills, e.g. Arash's 232550 | stage 4 |
| slot 3 at `limitCount` 0 | Siegfried 100800 | 103550, 103552 |
| any slot at `limitCount` 2 | Mash 800100 | 133000, 457000, 2162350, 970660, 2476450, 2550, 133550 |

Mystic-code skills also carry `condLimitCount` (always 0, 84 skills); they keep
`unlock_ascension` 0 because mystic codes have no ascensions.

### Gates

- A gate is a `releaseConditions` entry with `condType: "equipWithTargetCostume"`.
  `condTargetId` is the owning servant and `condNum` the stage.
- Skills gate through `skills[].skillSvts[].releaseConditions`; NPs through
  both `noblePhantasms[].releaseConditions` and `npSvts[]`.
- `condNum` is the id of a row of the servant's `costume` map in
  `basic_servant.json`: a costume id (11+) for a costume stage, or an
  ascension-form id. Chaldea calls it the "display limitCount"
  (`skill.dart:1201`); the two are the same numbers.
- Only ascension-form id 3 is observed. It covers stages 3 and 4, which
  Chaldea's hide table confirms for U-Olga Marie, Ptolemaîos and Melusine.
  Atlas does not document the mapping, so any other id raises.
- **Inferred:** an ascension-form row's id is the `limitCount` from which that
  battle sprite is shown (rows 0, 1, 3 → sprite for limitCounts 0 / 1–2 / 3–4,
  as `spriteModel` shows). Row 9 on Angra Mainyu does not fit and is unexplained.

Gate counts on JP: 78 skill conditions (205000: 1, 304800: 2, 4000100: 3,
800100: 72) and 23 NP conditions (205000: 2, 304800: 4, 306200: 4, 800100: 13).
Observed `condNum` values: 3, 12, 13, 17, 18, 19, 20.

### Displacement

In a slot, at a stage where a gated entry applies, the gated entries replace
the ones not gated to that stage. This reproduces Chaldea's table for U-Olga
Marie, Ptolemaîos, Melusine and Mash. Priority is not the signal: Elisabeth's
gated NPs have a lower priority than the NP they replace.

### Per-servant result on JP

| Servant | Stages | Skills / NPs |
|---|---|---|
| U-Olga Marie 4000100 | 1–2 | 2516650 / 2517450 / 2518650 |
| | 3–4 | 2512650 / 2513450 / 2514650 (gated to 3) |
| Ptolemaîos 205000 | 1–2 | skill 2281650, NP 205001 |
| | 3–4 | skill 2281675, NP 205002 |
| Melusine 304800 | 1–2, costumes 11 and 12 | skill 888550, NP 304801 |
| | 3–4, costume 13 | skill 888575, NP 304802 |
| Elisabeth Báthory 306200 | 1–2 | NP 306201 |
| | 3–4 | NPs 306202, 306204 (both gated to 3) |
| Mash 800100 | 1–4, costumes 11, 14, 15 | base kit: 1000 / 2000 / 133000 |
| | costumes 12, 13, 18 | Ortinax kit: 459550, 744450 / 460250 / 457000, 2162350 |
| | costumes 17, 19, 20 | Paladin kit: 2476450 / 2550, 970660 / 133550 |

### Transforms

All 10 `transformServant` functions on playable servants (JP):

| Owner | Entry | `Value` | `SetLimitCount` | `UseUserSpecifiedLimitCount` | `ActSelectIndex` | Result |
|---|---|---|---|---|---|---|
| 205000 | skill 2281650 | 205000 | 3 | – | – | own id, stage 3 |
| 205000 | skill 2281675 | 205000 | 1 | – | – | own id, stage 2 |
| 304800 | skill 888550 | 304800 | 3 | – | – | own id, stage 3 |
| 505600 | skill 2619550 | 505700 | 0 | 1 | 1 | form change, keeps stage |
| 505700 | skill 2620550 | 505600 | 0 | 1 | 1 | form change, keeps stage |
| 1002000 | skill 2589650 | 1002100 | – | – | 1 | form change, keeps stage |
| 1002100 | skill 2589675 | 1002000 | – | – | 0 | form change, keeps stage |
| 600700 | NP 600701 | 600710 | – | – | – | form change, keeps stage |
| 600700 | NP 600702 | 600710 | – | – | – | form change, keeps stage |
| 2501400 | NP 2501401 | 2501500 | – | – | – | form change, keeps stage |

Skill transforms carry 10 `svals` entries (one per level); NP transforms carry
5 plus `svals2`–`svals5`. The value is the same in all of them, so the parser
reads `svals[0]`.

### Costumes

The JP output has 153 costume rows on 119 servants, ids 11–20. Two are
story-only (`costumeCollectionNo` 0): Mash's 18 and 19.

Ascension-form rows (row `id` below 11) and `spriteModel` keys per playable
servant:

| Form-row ids | `spriteModel` keys | Servants |
|---|---|---|
| none | `0` | 138 |
| `0` | `0,1,2,3,4` | 55 |
| `0,1` | `0,1,2,3,4` | 3 |
| `0,1,3` | `0,1,2,3,4` | 256 |
| `0,3` | `0,1,2,3,4` | 15 |
| `1` | `0,1,2,3,4` | 1 (Nitocris 602800) |
| `1,3` | `0,1,2,3,4` | 1 (Artoria Pendragon Alter 402700) |
| `3` | `0,3,4` | 4 (102800, 202600, 501900, 503200) |
| `9` | `0,9` | 1 (Angra Mainyu 1100100, figure 1100110) |
| no `basic_servant` entry | `0,1,2,3,4` | 4 (the hidden forms) |

The parser skips these rows; they matter only as the meaning of a gate's
`condNum`.

### Costume ascension bases

`Costume.ascension` (the stage 1–4 a costume's appearance is tied to) is not in
any Atlas export. It is `mstSvtCostume.script.supportBaseLimitCount` in the JP
game master data, which the parser reads from a `fgo-game-data` checkout.

| Servant | Costume | Value | Cross-check |
|---|---|---|---|
| 304800 Melusine | 11 （第一再臨） | 1 | wiki: 「第一・第二段階扱い」 |
| | 12 （第二再臨） | 2 | |
| | 13 赤熱偏位 | 3 | wiki: 「第三段階扱い」 |
| 100100 Artoria | 11 風王結界 | 2 | wiki: 第二再臨の鎧姿 |
| 4000100 U-Olga Marie | 11 地球大統領 | 2 | wiki: 「第2段階と同じ扱い」 |
| 800100 Mash | 12, 13, 17 | 3 | |
| | 20 常夏の水着Ver.03 | 17 | costume-id chain → 17 is 3 |

- Values are stages 1–4 directly, not limitCounts: Melusine's first-ascension
  costume is 1 (not 0) and U-Olga's stage-2 costume is 2.
- 66 of the 153 JP costumes have a value (25×`1`, 32×`2`, 8×`3`, one costume
  id); the other 87 are not tied to an ascension.
- One value points at another costume id: Mash's 20 → 17 → 3. The parser
  resolves the chain, and an unknown target or a cycle raises.
- **Non-JP master data is empty** (NA 0/122, CN 0/139, TW 0/123, KR 0/122), so
  the JP map is applied to every region by costume id. Costume ids are global.
- Kit gates and this field differ: only 7 costume stages appear in an
  `equipWithTargetCostume` gate (Mash 12/13/17/18/19/20, Melusine 13), and 5 of
  them carry a base value. Mash 18/19 are gated but have no base; Melusine
  11/12 have a base but no gate.

### Assets

Key schemes of `extraAssets` on the 478 playable servants:

| Group | `ascension` keys | Other maps | Exported |
|---|---|---|---|
| `charaGraph`, `faces`, `narrowFigure` | `1`–`4` | `costume`; `transformGroup` on the Prelati pair | first two |
| `charaFigure`, `commands`, `status` | `1`–`3` | `costume`; `charaFigure` also has `story` | `commands`, `status` |
| `spriteModel` | `0`–`4` (`limitCount`) | `costume` | no |
| `charaGraphEx`, `charaGraphName`, `charaFigureForm`, `charaFigureMulti*`, `equipFace`, `image`, `*Change` | – | `image` has `story`; the `*Change` groups only on 403800 | no |

- 614 costume asset keys in the JP output. 6 of them have no `costumes` row:
  the hidden forms 505700 and 600710, three groups each. (The raw export has
  8, four groups each; their `chara_graph` is emptied, see edge case 12.)
- `transformGroup` exists only for 505600 (keys `1`–`4`) and 505700 (`1`–`4`
  plus `505730`), under `faces` and `narrowFigure`.

## Edge cases and special cases

Each item says what happens in the data and how the parser treats it.

1. **limitCounts 1 and 2 share stage 2.** A skill with `condLimitCount` 2 reads
   as unlocked from stage 2, which is one ascension early at her first. Only
   Mash's seven skills are affected.
2. **Unlock exceptions** are listed under Unlock; none of them breaks the
   `unlock_ascension <= stage` comparison.
3. **Ascension-form rows vary** (see Costumes): ids are usually `0, 1, 3`, but
   `0,3`, `0,1`, `1,3`, `1`, `3` and `9` occur. A gate on any id but 3 raises
   `ValueError` on purpose.
4. **NP gates differ between the two sources.** Mash's NP 800105 shows
   `[13]` at the top level but `[12, 13]` in `npSvts`; NP 800107 shows `[20]`
   but `[17, 20]`. Both lists are scanned.
5. **`skillSvts`/`npSvts` rows belong to other servants too.** Melusine's 888575
   also has a row for 9943330; Mash's entries have rows for 800101 and 800102.
   Only rows whose `svtId` is the owner are read. On JP the filter changes no
   output: the NPC rows either repeat the owner's conditions (Mash) or carry
   none (9943330).
6. **Conditions in one `condGroup` are AND'd.** Mash's 744450 has rows
   requiring costume 12 or 13 *and* `questClear` 3000607 phase 4 (Ordeal Call),
   and rows requiring only costume 18. The quest half is ignored, so the skill
   reads as available at 12 and 13 without the quest.
7. **Two gated NPs in one slot.** Elisabeth's 306202 (priority 102) and 306204
   (priority 104) are both gated to stage 3–4 next to the ungated 306201
   (priority 103). All three are emitted; which of the gated pair applies is
   not modelled.
8. **Mash is the densest case:** 72 skill gate conditions over every row,
   `type: "heroine"`, no `ascensionMaterials`, and NP 800108 has `num: 8`
   (its own slot). Her costume 18 gates only 744450,
   so slot 1 has a single skill there, where Chaldea's table shows two. Slot 2
   is 2550 at costumes 17 and 20 but 970660 at 19. Costumes 11, 14 and 15 have
   no gates and use the base kit.
9. **Chaldea's hide table is stale** — see the next section.
10. **Transform stages come in three shapes.** `SetLimitCount` without
    `UseUserSpecifiedLimitCount` sets the stage (Ptolemaîos, Melusine);
    `SetLimitCount` 0 with `UseUserSpecifiedLimitCount: 1` keeps it (the
    Francesca pair); no `SetLimitCount` keeps it (the Flora pair, all NPs). The
    Francesca and Flora skills are choice-gated (`ActSelectIndex` 1 on 505600,
    505700 and 1002000; 0 on 1002100).
11. **Hidden alternate forms** (505700, 600710, 1002100, 2501500) have
    `collectionNo` 0 but `type: "normal"`, so they are parsed. `basic_servant`
    has no entry for them, so `costumes` is empty, and their costume assets are
    keyed by figure id only (505730, 600740) although the URL names
    `card_servant_11.png`. Chaldea lists exactly these four as
    `kPlayableTransformSvtIds` and gives Super Aoko a hand-picked icon.
    `script.transformInfo` exists only on the Prelati pair.
12. **The empty `chara_graph` for `collection_no == 0` is this project's
    rule**, not missing data: Atlas ships the art for 1002100 and 2501500.
13. **Sprite maps have three keys.** The parser aliases `"4"` to `"3"`.
    Chaldea instead falls back to the last value (`report.dart:548`).
14. **Battle sprites are sparse.** 138 servants have a single sprite
    (`spriteModel` keyed `0` only), four have keys `0,3,4`, one has `0,9`.
    Nothing reads `spriteModel` today.
15. **Chaldea's call sites mix the numberings.** The ascension picker lists 0
    plus the `faces.ascension` keys and stores them as limitCounts
    (`svt_option_editor.dart:595`); the servant page indexes
    `charaGraph.ascension` with a 1–4 setting or the user's limitCount
    (`servant/servant.dart:100-105`). `ascendIcon` is the consistent one.
16. **`transformGroup`** is not "the face while transformed": Chaldea prefers
    it over the plain face wherever the key exists (`customIcon`). Its exact
    in-game meaning is **inferred** to be a group variant of the face.
17. **Non-playable entries** in `nice_servant.json`: 12 `enemyCollectionDetail`
    servants whose faces are keyed `"0"`, and Goetia 9935500 with two `limits`.
    `PLAYABLE_TYPES` filters them out.
18. **Placeholders have empty `functions`.** Mash's base NP 800100 and Iori's NP
    106099 are dropped for that reason, which also covers Chaldea's only rule
    for 106000.
19. **Other regions lag behind.** The cached NA export has the same shapes
    (422 servants, unlock values 0–4) but only 205000, 304800 and 800100 carry
    gates, with `condNum` 3, 12 and 13. Their game-data `mstSvtCostume` has no
    `supportBaseLimitCount` values at all, so the JP bases are carried over by
    costume id.
20. **Costume ascension bases are not gate data.** 66 of 153 JP costumes have a
    base stage and 87 do not; only 7 costume stages appear in kit gates. Mash's
    story costumes 18/19 are gated but unbounded, and Melusine's 11/12 are
    bounded but ungated. One base points at another costume (Mash 20 → 17 → 3);
    the parser resolves the chain and raises on unknown targets and cycles.

## Chaldea's hide table

`svtLimitHides` in `chaldea-data/dist/constData.json`, at the snapshot above.
`limits` mixes limitCounts, costume ids and figure ids.

| Servant | `limits` | Hides |
|---|---|---|
| `-1` (every servant) | `-1` | addPassives 940274, 940321, 940284, … (21 ids) |
| 800100 | 0, 1, 2, 3, 4, 11, 800130, 14, 800160, 15, 800170 | NPs 800105, 800106, 800107, 800108, 800196, 800197; skills 459550, 744450, 2476450 / 460250, 2550, 970660 / 457000, 2162350, 133550 |
| 800100 | 12, 800140, 13, 800150, 18, 800151 | NPs 800100, 800101, 800104, 800102, 800107, 800108, 800196, 800197; skills 1000, 236000, 2476450 / 2000, 2550, 970660 / 133000, 133550 |
| 800100 | 17, 800190, 19, 800200 | NPs 800100, 800101, 800104, 800102, 800105, 800106, 800108, 800196, 800197; skills 1000, 236000, 459550, 744450 / 2000, 460250, 970660 / 133000, 457000, 2162350 |
| 304800 | 0, 1, 2, 11, 304830, 12, 304840 | NP 304802; skill 888575 |
| 304800 | 3, 4, 13, 304850 | NP 304801; skill 888550 |
| 205000 | 0, 1, 2 | NP 205002; skill 2281675 |
| 205000 | 3, 4 | NP 205001; skill 2281650 |
| 106000 | `-1` | NP 106099 |
| 4000100 | 0, 1, 2 | skills 2512650 / 2513450 / 2514650 |
| 4000100 | 3, 4 | skills 2516650 / 2517450 / 2518650 |

Where it disagrees with the raw gates, the parser follows the gates:

- **Costume 20 is missing.** Mash's newest costume (800210) gates the Paladin
  kit and NP 800107 in the raw data; the table has no row for it.
- **NP 800102 no longer exists** in the JP export but is still listed.
- **Elisabeth has no row**, although her NPs 306202 and 306204 are gated to
  stage 3–4.
- **106000 is not an ascension case.** Its row hides NP 106099, an empty-
  `functions` placeholder that the parser drops anyway.
- **Mash at costume 18.** The table shows 459550 and 744450; the gates give
  only 744450.

The table is only about which kit applies at a stage. U-Olga Marie's rows hide
whole kits at limitCounts 0–2, third skills included, although those are still
locked there: unlock (`condLimitCount`) is not part of the table.

## Atlas data related to ascension that the parser does not read

| Data | On the JP snapshot | Why it may matter later |
|---|---|---|
| `ascensionAdd` (29 keys) | each key holds an `ascension` object keyed by `limitCount` 0–4 and a `costume` object; per-stage servant names differ on 28 servants, NP names on 23, skill names on 3; Mash's rarity and class passives differ | battle scripts may want the per-stage name |
| `extraAssets.charaGraphChange`, `facesChange`, `narrowFigureChange` and `ascensionAdd.faceChange` | Odysseus 403800 only: an alternate second-ascension art (`403800d@2.png`, `f_4038001d.png`) | a second art set for one stage |
| `charaFigure.story` | 427 of 478 servants | story-only battle figures |
| `narrowFigure` | `1`–`4` on all servants | another full-figure art set |
| `spriteModel` | keyed by `limitCount`, sparse | battle sprite models |
| `ascensionImage` | no conditions in JP or NA | Chaldea has a fallback for quest-gated art (`servant.dart:519-525`) |
| `svtChange` | 12 servants | quest-conditional variants |
| `overwrites` | 106000 only | unknown |
| `limits`, `ascensionMaterials` | 5 and 4 entries | ascension costs |

## Re-checking

Run from the parser's output directory, which caches the exports. `N` is
`nice_servant.json`, `B` is `basic_servant.json`, `S` is `servant_data.json`,
`G` is `fgo-game-data/master/mstSvtCostume.json`.

```sh
N=nice_servant.json; B=basic_servant.json; S=servant_data.json; G=fgo-game-data/master/mstSvtCostume.json
```

Asset key shapes per playable servant (`nice_servant.json`):

```sh
jq -c '[.[] | select(.type=="normal" or .type=="heroine")
  | [(.extraAssets.faces.ascension|keys|sort|join(",")),
     (.extraAssets.commands.ascension|keys|sort|join(","))] | join(" | ")]
  | group_by(.) | map({shape: .[0], servants: length})' $N
```

Unlock values in the output and Mash's third skill:

```sh
jq -c '[.[] | .skills[] | .unlock_ascension] | group_by(.) | map({stage: .[0], skills: length})' $S
jq -c '.[] | select(.id==800100) | .skills[] | select(.id==133000) | .unlock_ascension' $S
```

Every gate condition, with its source:

```sh
jq -c '. as $all | [$all[] | select(.type=="normal" or .type=="heroine") | . as $s
  | (.skills[] | .skillSvts[]? | .releaseConditions[]? | select(.condType=="equipWithTargetCostume") | {owner: $s.id, where: "skill", condNum: .condNum}),
    (.noblePhantasms[] | (.releaseConditions[]? | select(.condType=="equipWithTargetCostume") | {owner: $s.id, where: "np", condNum: .condNum}),
                           (.npSvts[]? | .releaseConditions[]? | select(.condType=="equipWithTargetCostume") | {owner: $s.id, where: "np", condNum: .condNum}))]
  | group_by([.owner, .where]) | map({owner: .[0].owner, where: .[0].where, conditions: length})' $N
```

Every `transformServant` function:

```sh
jq -c '. as $all | [$all[] | select(.type=="normal" or .type=="heroine") | . as $s
  | (.skills[] | . as $e | .functions[] | select(.funcType=="transformServant") | {owner: $s.id, entry: $e.id, svals: (.svals[0] | {Value, SetLimitCount, UseUserSpecifiedLimitCount, ActSelectIndex})}),
    (.noblePhantasms[] | . as $e | .functions[] | select(.funcType=="transformServant") | {owner: $s.id, entry: $e.id, svals: (.svals[0] | {Value, SetLimitCount, UseUserSpecifiedLimitCount, ActSelectIndex})})]' $N
```

Form-row ids against `spriteModel` keys:

```sh
jq -s -c '([.[1][] | {key: (.id|tostring), value: ([.costume // {} | .[] | .id | select(. < 11)] | sort)}] | from_entries) as $fig
  | [.[0][] | select(.type=="normal" or .type=="heroine")
     | {rows: ($fig[.id|tostring] | if . == null then "no entry" else join(",") | if . == "" then "none" else . end end),
        sprite: (.extraAssets.spriteModel.ascension | keys | sort | join(","))}]
  | group_by([.rows, .sprite]) | map({rows: .[0].rows, sprite: .[0].sprite, servants: length})' $N $B
```

Costume asset keys without a `costumes` row (prints `505700 505730` and
`600710 600740`, three groups each):

```sh
jq -c '[.[] | . as $s | (.assets.chara_graph.costume, .assets.faces.costume, .assets.commands.costume, .assets.status.costume)
  | keys[] as $fig | select(($s.costumes | map(.battle_chara_id|tostring) | index($fig)) == null) | "\($s.id) \($fig)"]
  | group_by(.) | map({key: .[0], groups: length})' $S
```

The stage-4 sprite alias (prints `true`) and the output invariant (prints `0`
when every ascension stage has a face):

```sh
jq -c '[.[] | .assets.commands.ascension["4"] == .assets.commands.ascension["3"]] | all' $S
jq -c '[.[] | . as $s
  | (.skills[] + .nps[]) | .locked[] | select(. < 11) as $a
  | select($s.assets.faces.ascension[$a|tostring] == null) | {svt: $s.id, stage: $a}] | length' $S
```

Chaldea's hide table:

```sh
jq -c '.svtLimitHides' chaldea-data/dist/constData.json
```

Costume stages that appear in a gate, against the `costumes` rows:

```sh
jq -c '[.[] | . as $s | (.skills[] + .nps[]) | .locked[] | select(. >= 11)
  | {svt: $s.id, costume: ., known: (($s.costumes | map(.id) | index(.)) != null)}]
  | group_by([.svt, .costume, .known]) | map({svt: .[0].svt, costume: .[0].costume, known: .[0].known})' $S
```

Costume ascension bases in the JP game data (values 1, 2, 3 and one costume id)
and in the parser output (66 of 153 rows, all 1–3 after resolution):

```sh
jq -c '[.[] | select(.script.supportBaseLimitCount != null) | .script.supportBaseLimitCount]
  | group_by(.) | map({value: .[0], costumes: length})' $G
jq -c '[.[] | .costumes[] | select(.ascension != null) | .ascension]
  | group_by(.) | map({stage: .[0], costumes: length})' $S
jq -c '[.[] | . as $s | .costumes[] | select(.id == 20) | {svt: $s.id, ascension}]' $S
```
