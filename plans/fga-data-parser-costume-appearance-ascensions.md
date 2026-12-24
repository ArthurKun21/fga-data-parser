# Export costume appearance ascensions for every servant

- **Status:** Implemented and verified locally. Fields 1–6 are populated. Successful builds overwrite the requested servant files. Release and Preview handoff pending.
- **Repository:** [ArthurKun21/fga-data-parser](https://github.com/ArthurKun21/fga-data-parser), inspected at `6e79f6b4b`.
- **Consumer:** [FGA Preview costume selection plan](servant-costume-ascension-restrictions.md).
- **Release target:** `ArthurKun21/fga-data`, using the existing `servant_data.pb` asset.

All implementation paths and commands below are relative to `fga-data-parser`. Recheck the current schema and Atlas catalog
before implementing. The parser work can be developed and verified independently of the app.

## 1. Goal and output contract

Export the ascension appearances associated with each costume. FGA's editor will keep a
compatible ascension, switch to the lowest compatible one when needed, and preserve the
current ascension when there is no verified association. This is an editor policy. The source
describes appearance, without establishing ownership, skill unlocks or player progression.

Add one field to `Costume` in [servant.proto](https://github.com/ArthurKun21/fga-data-parser/blob/6e79f6b4b2caea04a4528f90fc364795fecbb109/protos/fga_data_parser/servant.proto):

```proto
// Ascension face keys matching this costume's appearance, sorted and unique.
// Empty means no verified association. Consumers should not force an ascension change.
repeated int32 appearance_ascensions = 6;
```

Preserve all existing field numbers and semantics:

- `battle_chara_id` (1) identifies the costume in face assets and skill/NP availability.
- `costume_id` (2) is the small Atlas ID scoped to its owning servant. Reuse the existing
  `build_costume_ids` relationship. Joining on the small ID alone would mix servants.
- `ascensions` (3) describes which ascensions share the costume's gated skills and Noble
  Phantasms (NPs). It cannot distinguish two different looks with the same skills.
- `skill_ids` (4) and `np_ids` (5) stay in the servant's existing order.
- `appearance_ascensions` (6) holds only compatible appearance keys in `1..4`. Emit an
  explicit `[]` in JSON when unclassified. Old protobuf readers can ignore field 6; a new
  reader decoding a file from before this change sees an empty repeated field.

### Acceptance examples from JP

| Servant | Asset key | Costume ID | `ascensions` | `appearance_ascensions` | Evidence |
| --- | ---: | ---: | --- | --- | --- |
| Mélusine `304800` | 304830 | 11 | `[1, 2]` | `[1]` | Base 1 and first-ascension title |
| Mélusine `304800` | 304840 | 12 | `[1, 2]` | `[2]` | Base 2 and second-ascension title |
| Mélusine `304800` | 304850 | 13 | `[3, 4]` | `[3, 4]` | Base 3 |
| U-Olga Marie `4000100` | 4000130 | 11 | `[1, 2]` | `[2]` | Base 2 |
| Mash `800100` | 800190 | 17 | `[]` | `[3, 4]` | Base 3 |
| Mash `800100` | 800210 | 20 | `[]` | `[3, 4]` | Reference to costume 17 |
| Shiki `102800` | 102850 | 13 | `[]` | `[3, 4]` | Explicit third-ascension title only |
| Hyde `600710` | 600740 | 0 | `[]` | `[]` | No costume registered on this form |

## 2. Collect JP metadata once

The [JP lore export](https://api.atlasacademy.io/export/JP/nice_servant_lore.json) supplies
`profile.costume`, including the small ID, title and `battleCharaId`. It omits the raw
costume script. Atlas exposes `mstSvtCostume` inside **raw servant responses**. Check
[Mélusine](https://api.atlasacademy.io/raw/JP/servant/304800),
[U-Olga Marie](https://api.atlasacademy.io/raw/JP/servant/4000100),
[Mash](https://api.atlasacademy.io/raw/JP/servant/800100) and
[Shiki](https://api.atlasacademy.io/raw/JP/servant/102800). Update the older API availability
statement in [Ascensions and costumes](https://github.com/ArthurKun21/fga-data-parser/blob/6e79f6b4b2caea04a4528f90fc364795fecbb109/docs/ascension_and_costume.md).

### Source and cache changes

1. In `src/fga_data_parser/cli.py::_parse_servants`, index all playable JP owners with face
   costumes or profile costumes before stripping `profile`, including on non-JP runs.
   Include both `normal` and `heroine` and all forms with `collectionNo == 0`.
   `build_costume_lore` indexes the canonical JP title and `(svtId, costume.id) → battleCharaId`
   relationship. Reject missing mappings and titles, conflicting duplicate IDs and noncanonical
   face keys. An explicit empty `profile.costume` is valid for asset-only forms.
2. Add `src/fga_data_parser/costume_source.py` for downloading and validating the raw input.
   Fetch only required `(type, className)` pairs in deterministic order via
   `https://api.atlasacademy.io/raw/JP/servant/search?type={type}&className={className}`.
   `type=heroine&className=shielder` returned Mash with nine costumes in the audit.
   Index results by `mstSvt.id`; extract `mstSvtCostume[].{svtId,id,script}` for expected
   owners. Discard unrelated data between groups.
3. An unfiltered search can exceed the API's 100-result cap. On a capped or unsupported
   query, use `/raw/JP/servant/{svtId}` for outstanding owners. Also retry an owner directly
   if a successful batch omits that owner or any registered costume. Validate owner and row
   IDs, response shape and coverage. An unregistered asset-only form can have zero rows.
4. Reuse the timeout and bounded retry policy in `utils.py`, `jiter` and temporary-file
   replacement. Validate a response before replacing a known-good cache entry. Distinguish
   the API's search-limit response from network, rate-limit and server failures. Preserve
   useful error context. A failed acquisition must never silently erase associations.
5. Place versioned caches under `--output-dir`, e.g. `raw_costumes_jp_v1_normal_lancer.json`
   and `raw_costumes_jp_v1_svt_800100.json`. Validate filename components. Respect `--force`
   for both lore and raw inputs. Check complete cached individual responses before repeating
   a capped query. A warm repeat run must work offline. A fresh search that omits
   registered rows requires a fresh direct lookup even if an older individual cache exists.
6. Build the index once per CLI invocation, including `--regions NA` runs. Use JP evidence
   for matching regional costumes because some servers omit the raw base values. Only emit
   assets present on that form in the requested region. Keep the region's skill and NP data.

## 3. Resolve associations in a pure function

Add `src/fga_data_parser/costume.py`. Accept the validated owner-local rows and JP titles;
return a lookup keyed by `(servant_id, battle_chara_id)` and internal evidence for the audit.
No downloads, file access or release decisions belong in the resolver.

| `mstSvtCostume.script.supportBaseLimitCount` | Rule |
| --- | --- |
| `1` | `[1]` |
| `2` | `[2]` |
| `3` | `[3, 4]` because the third battle appearance also covers the final portrait |
| A registered costume ID ≥ 11 on this servant | Resolve that costume's base recursively. Inherit only the appearance association. |
| Absent or null | Look for an explicit JP ascension title. Otherwise return `[]`. |

- The base numbers already distinguish the first and second appearances. Applying the skill
  transform `LIMIT_COUNT_ASCENSION` mapping here would incorrectly convert 1 to 2.
- Use a visited path to detect cycles and memoize per owner. Resolve chains independently
  of row order. Mash `20 → 17 → 3` keeps asset `800210`, its own skills and its own NPs.
  Never follow references to another servant or derive the target from `groupIndex`.
- Check the canonical JP `profile.costume.name` for an anchored explicit suffix such as
  `（第一再臨）`, `（第二再臨）` or `（第三再臨）`. Use it as a fallback when the raw
  base is absent and as a consistency check when present. Ignore free-form descriptions,
  unlock notices, translated names, voice indexes, trait equality, URL patterns and ID offsets.
- A registered costume with an empty script is valid. An asset without a lore registration
  keeps `costume_id = 0` and `[]`. Do not borrow another form's ID or infer a default of 3.
- Reject invalid types, unsupported numbers, broken references, cycles, contradictory evidence
  and missing registered rows after fallback. Include owner, costume ID, asset key and reason
  in the diagnostic. Use the existing CLI logging and fail before publishing incomplete data.
- Intersect the result with each region's available face stages using `_servant_stages`.
  Sort and deduplicate. Flag a verified association with no matching regional stage for review.
  Preserve the costume entry even when no compatible appearance is known.

## 4. Integrate and serialize

| File | Planned change |
| --- | --- |
| `src/fga_data_parser/servant.py` | Add `appearance_ascensions: list[int] = Field(default_factory=list)` to `Costume`. Existing model constructors and old JSON remain readable. |
| `src/fga_data_parser/cli.py` | `_parse_servants` shares JP evidence across the requested regions. Stage their inputs, JSON and JP protobuf together before replacement. |
| `src/fga_data_parser/pipeline.py` | Add an optional keyword argument to `build_servants`. Pass the owner and lookup through `_build_costumes`. Populate field 6 independently of `_resolve_stages`. Preserve all existing gates, ordering and transform targets. |
| `protos/fga_data_parser/servant.proto`, `src/fga_data_parser/pb.py` | Add field 6 and copy it in `_costume_message`. Preserve deterministic protobuf serialization. Regenerate the ignored bindings. |
| `docs/ascension_and_costume.md`, `docs/fga_data_parser.md`, `README.md` | Document the raw source, two lists, reference rules, cache refresh, region behavior, diagnostics and compatibility. |
| `.github/workflows/release.yml` | Add `raw_costumes_jp_v1_*.json` to `DATA_FILES` and bump the cache key version. Keep the existing time bucket. Do not upload raw responses as release artifacts. |

Keep `servant_data.json` and `servant_data.pb` for JP and the existing region-suffixed JSON
for CN, TW, KR and NA. Keep all four published protobuf filenames unchanged. No modification
to the FGA application, translation content or automation runner is part of this repository's work.

## 5. Tests and full-export audit

### Offline test suite

- `tests/test_costume.py` (new): parameterize the acceptance examples, absent scripts,
  unknown servants, two owners using ID 11, reversed chains, loops, invalid values, title-only
  cases, contradictory titles and misleading descriptions. Include costumes with identical
  skill lists and different looks, and different skills sharing a look.
- `tests/test_cli.py` and source tests: mock the raw requests separately from the exports.
  Test JP/NA in both orders, NA alone, `heroine`, hidden forms, no costumes,
  capped searches, partial batches, fallback coverage, `--force`, offline reuse and interrupted
  refreshes. Verify one JP load per run. Use synthetic fixtures and mocked HTTP only.
- `tests/test_pipeline.py`: retain the `_costume_kits` assertions for fields 1–5 and
  assert appearance keys separately. Test missing face maps, missing regional costumes and
  region-specific skill gates. Check that skill and NP reverse lists are unchanged.
- `tests/test_pb.py`: verify populated and empty field 6, decoding old bytes, field numbers,
  deterministic serialization and JSON/protobuf agreement.
- `tests/test_fgo_translate.py`: verify the numeric field contributes no translatable text
  and leaves the regional join unchanged.

Use the repository's pinned Python and lockfile. At the inspected revision `.python-version`
and `pyproject.toml` specify Python 3.15. Regenerate bindings after changing the schema.

```sh
uv sync --locked
uv run python scripts/generate_proto.py
uv run ruff format .
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

### Real-data review before publication

Run the parser against all five regions in a scratch output directory, with `--force` on
the first run. Compare with the baseline parser using the same cached exports. Removing only
`appearance_ascensions` from the new JSON must reproduce the old output. Compare decoded
protobufs likewise. Re-run offline from cache and check byte-for-byte reproducibility.
Run `uv run fgo-translate` with `--atlas-data`, `--chaldea-data`, `--output-dir` and a scratch
copy of `--overwrite-translations`, which that CLI rewrites in place.

The audit found 157 costume assets on 123 servant entries, with 156 raw matches.
The following is a review fixture for the first export. Never use it as a production lookup
or require all future releases to keep these counts.

| Evidence | Count | Expected `battleCharaId` values |
| --- | ---: | --- |
| Base 1 | 26 | `100830`, `102830`, `104440`, `104730`, `105230`, `202330`, `204130`, `304030`, `304830`, `306430`, `306530`, `403530`, `601230`, `601830`, `603630`, `604740`, `702030`, `901330`, `1000130`, `1000730`, `1100330`, `2300930`, `2301130`, `2501130`, `2501330`, `2801130` |
| Base 2 | 32 | `100130`, `100530`, `100550`, `101240`, `102840`, `102930`, `104430`, `200130`, `204330`, `204730`, `205330`, `300440`, `300830`, `304840`, `400130`, `403730`, `403830`, `500840`, `600730`, `603130`, `603640`, `604230`, `604730`, `701330`, `702730`, `900230`, `1101630`, `2300230`, `2300940`, `2800130`, `2801030`, `4000130` |
| Base 3 | 8 | `304850`, `605030`, `705530`, `800140`, `800150`, `800190`, `2501730`, `2801330` |
| Same-owner reference | 1 | `800210` |
| Explicit third-ascension title only | 4 | `102850`, `403840`, `603140`, `2300240` |
| Unclassified | 86 | Remaining assets, including Hyde `600740` |

Expected total: **71 mapped costumes across 56 servants**. All 14 explicit JP ascension
titles should agree with the resolver; ten also have a direct base. Investigate differences
against the current JP input during a manual audit.

## 6. Release and handoff

1. Validate current inputs and generated models for every requested region. Replace
   outputs without loading previous JSON. This applies to local builds and clean CI jobs.
2. Keep the existing release trigger and tags. Do not run a publication just to test parsing.
   Leave generated bindings, scratch data, raw caches and local Chaldea checkouts untracked.
3. After a reviewed release, give FGA Preview the **first release tag carrying field 6**,
   the matching `servant.proto`, representative decoded rows and the catalog audit. The tag
   lets the app distinguish a legacy cache from a current record with an intentionally empty
   list. Verify the released `servant_data.pb` decodes with both the previous and updated
   schemas and that the other release assets remain available. Compare the `Costume` message
   across repositories; preserve the parser's `fga_data_parser/common.proto` import and
   FGA's `common.proto` import.

## 7. Review fixes and verification (2026-12-24)

The proposals to retire fields 3–5 and compare generated data against an
earlier export are superseded. The parser requires explicit kit lists, even
when empty. Field 6 controls appearance selection independently. Preview
can offer plain ascension faces, costumes that preserve the selected base and
costumes that restrict the base to the listed faces.

The CLI stages the requested servant JSON, JP protobuf and refreshed inputs
together. Invalid current data or a failed write stops publication. Existing
outputs are retained for rollback only. Changed and removed associations
are valid. NA-only runs can refresh JP evidence for the next offline JP build.

Ran `master` (`6e79f6b`) and the revised parser on identical Atlas inputs in
scratch directories. Checked each costume's skill and NP lists by filtering
the original entries in order using `battle_chara_id in entry.costumes`.

| Region | Servants | Costume assets | Classified | Owners with matches | Kit mismatches |
| --- | ---: | ---: | ---: | ---: | ---: |
| JP | 481 | 157 | 71 | 56 | 0 |
| CN | 451 | 138 | 56 | 42 | 0 |
| TW | 429 | 127 | 50 | 38 | 0 |
| KR | 432 | 125 | 50 | 38 | 0 |
| NA | 424 | 120 | 47 | 37 | 0 |

- All **667** regional costume records had matching faces. Removing field 6
  reproduced the `master` JSON in all five regions. Mystic codes and craft
  essences were byte-identical.
- JP matched the section 5 fixture by asset and evidence: 26/32/8 direct
  bases, one reference, four title-only matches and 14 consistent explicit
  suffixes. Of 86 unclassified assets, 85 had registrations; Hyde's `600740`
  remained unregistered. These are snapshot results, not runtime thresholds.
- The `master` reader decoded the generated JP protobuf. Discarding its
  unknown field 6 reproduced the original bytes. The current reader matched
  all six fields against JSON for every JP costume.
- `fgo-translate` produced identical JSON, protobuf and scratch overwrite
  tables before and after the fixes, covering 11,567 keys.
- Offline runs of JP, NA, both region orders and all five regions reproduced
  the same 50 files, including after truncating the old JP JSON. Tests cover
  stale individual caches, missing lore evidence and rollback on write or
  replacement failures.
- Applying the selection rules to all 628 JP starting combinations yielded
  344 with no restriction, 84 compatible selections and 200 automatic base
  changes. This checks the exported data independently of the Preview UI.
- All 339 parser and translation repository tests passed, along with Ruff
  lint, formatting and `git diff --check master`.

**Pending handoff:** Verify the [Preview implementation](servant-costume-ascension-restrictions.md)
with the actual six-field artifact. Supply the first field-6 release tag and
verify the released assets as described in section 6.3.
