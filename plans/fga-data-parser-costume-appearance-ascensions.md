# Export costume appearance ascensions for every servant

- **Status:** Review fixes implemented and verified locally. See sections 8–9 for the current schema, release behavior and results. Release and Preview handoff pending.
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

1. In `src/fga_data_parser/cli.py::_load_lore`, index all playable JP owners with face
   costumes or profile costumes before stripping `profile` and before the early return for
   non-JP runs. Include both `normal` and `heroine` and all forms with `collectionNo == 0`.
   Retain the canonical JP title and `(svtId, costume.id) → battleCharaId` relationship.
   Reject conflicting duplicate IDs and asset keys.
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
   a capped query. A warm repeat run must work offline.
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
| `src/fga_data_parser/cli.py` | Pass the index through `_load_lore`, `main`, `_parse_region` and both calls to `build_servants`. Keep JP output conditional on the requested regions. |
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
- `tests/test_cli.py` and source tests: extend `_stub_download` or stub the raw loader
  separately. The current stub assumes `/export/{region}/…`. Update exact costume dictionary
  assertions. Test JP/NA in both orders, NA alone, `heroine`, hidden forms, no costumes,
  capped searches, partial batches, fallback coverage, `--force`, offline reuse and interrupted
  refreshes. Verify one JP load per run. Use synthetic fixtures and mocked HTTP only.
- `tests/test_pipeline.py`: retain the existing `_costumes` assertions for fields 1–5 and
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
against the current JP input. Include owner and asset IDs in a report of added, removed and
changed associations.

## 6. Release and handoff

1. In the existing `data-update` job, preserve the preceding `ArthurKun21/fga-data`
   `servant_data.json` outside the working tree before the new artifact overwrites it.
   Compare the two mappings before the commit and publication steps. Allow the initial
   migration from an export with no field 6. Report additions and require review for unexpected
   losses or changed values. Test that a failed check blocks publication.
2. Keep the existing release trigger and tags. Do not run a publication just to test parsing.
   Leave generated bindings, scratch data, raw caches and local Chaldea checkouts untracked.
3. After a reviewed release, give FGA Preview the **first release tag carrying field 6**,
   the matching `servant.proto`, representative decoded rows and the catalog audit. The tag
   lets the app distinguish a legacy cache from a current record with an intentionally empty
   list. Verify the released `servant_data.pb` decodes with both the previous and updated
   schemas and that the other release assets remain available. Compare the `Costume` message
   across repositories; preserve the parser's `fga_data_parser/common.proto` import and
   FGA's `common.proto` import.

## 7. Integrate the appearance check into `build_servants`

This supersedes the separate comparison step in section 6.1. The published JP
export remains the release baseline. Validate the new JP models before writing
any region's output, including when JP comes last in `--regions`.

1. Move mapping validation and comparison from `scripts/check_appearances.py`
   into the parser. Use `(servant_id, battle_chara_id)` keys and validate every
   list, including empty ones, before comparing verified associations.
2. Have the CLI read the previous `servant_data.json` from `--output-dir`
   for JP builds and pass the mapping to `build_servants`. Keep file access
   out of the pipeline. Allow a first run and a wholly legacy export; reject
   a partially migrated or malformed baseline. Skip JP comparison on other regions.
3. Report additions, changes and removals with owner and asset IDs. Permit
   additions and unchanged mappings. Fail on any change or loss of an existing
   association, including a missing costume or servant. `--force` refreshes
   inputs without bypassing this check.
4. In the release job, obtain the previous `ArthurKun21/fga-data` JP JSON
   before parsing. Fail if it cannot be retrieved, and guard against a change
   to the baseline before `data-update` writes the artifacts. Remove the
   comparison script and its artifact. Preserve the release triggers and filenames.
5. Migrate the tests, update the documentation and run lint, formatting and
   the full suite. Exercise the integrated check on cached real data, including
   a deliberate regression in a scratch copy. Record results here after verification.

### Implementation and verification results

- `cli._load_lore` reads the previous JP JSON once when JP is requested.
  `costume.py` validates the mapping and computes differences. `build_servants`
  checks the completed JP models before returning. The standalone script and
  its workflow artifact were removed.
- The release job fetches `ArthurKun21/fga-data/servant_data.json` through
  the GitHub Contents API. The downloaded file's Git blob ID matched the
  published metadata. `data-update` verifies that ID against the checkout
  before downloading replacement files.
- The published baseline had 481 servants and no appearance fields. A cached
  five-region run with JP last logged **71 additions across 56 owners**.
  Mélusine 304800 emitted `304830 → [1]`, `304840 → [2]`, `304850 → [3, 4]`.
  All 15 JSON files and three parser protobufs matched the pre-integration
  outputs byte-for-byte. An offline repeat reported no association changes.
- In a scratch baseline, setting asset 304830 to `[2]` produced
  `changed servant 304800 asset 304830: [2] -> [1]`. The CLI exited with
  status 1 and preserved all 18 files. Tests also cover removals, duplicates,
  invalid lists, partial migration, `--force`, and runs without JP.
- `uv run pytest -q`: **271 passed**. Ruff lint and formatting checks passed.
  No release was triggered. The first published tag and released-asset
  verification in section 6.3 remain pending a reviewed release.

## 8. Review fixes and schema cleanup (2026-12-24)

**Status: implemented.** The pre-implementation plan below was written against
`412abdd`. This section
supersedes the earlier instructions to preserve `Costume` fields 3–5 and
download or compare a published baseline in CI. Sections 1–7 describe the
original implementation and its verification. FGA Preview integration is
still in progress and will be updated separately.

1. **Retire redundant costume fields.** Reserve both numbers `3, 4, 5` and
   names `ascensions`, `skill_ids`, `np_ids` from `8bcfe09`. Keep
   `battle_chara_id = 1`, `costume_id = 2`, `appearance_ascensions = 6`.
   Remove the kit-equivalence calculation and reverse lists from the parser,
   JSON model and protobuf converter. Resolve skills and NPs in servant order
   through each entry's `ascensions` and `costumes`. Preserve raw gates,
   transforms and alternate forms. Coordinate the consumer change before
   release: older readers see empty retired lists, and the JSON keys disappear.
2. **Migrate local baselines.** Allow a whole export predating `costumes`
   (e.g. `20261211.1`) or predating field 6 (`20261213.1`). Ignore retired
   fields. Reject mixed schemas, malformed records, duplicate IDs and invalid
   lists. Compare verified JP appearances before writing any region, including
   under `--force`. Keep non-JP-only runs independent of the local JP output.
3. **Protect the caches.** Stage lore, grouped and individual raw inputs on
   the output filesystem. Promote only after acquisition, validation and the
   requested JP build and comparison succeed. Recover the previous files on
   a promotion failure. Refresh existing individual caches from successful
   group responses. Exercise offline recovery after rejection and group loss.
4. **Validate the catalog and joins.** Reject empty playable JP catalogs,
   duplicate owners and invalid lore shapes with contextual diagnostics.
   Match each `profile.costume` key to its `battleCharaId`, check registrations
   and share the minimum costume ID. Keep strict enum handling.
5. **Use actual face assets.** Intersect appearance evidence with regional
   face keys. Warn and keep the costume with `[]` when no keys match. Preserve
   the four-stage fallback for skill and NP availability.
6. **Simplify the release workflow.** Relative to `master`, keep only the
   raw costume cache glob and v2 cache key. Remove the published JP download,
   blob output, verification step and associated workflow test. Clean CI runs
   validate the current catalog independently. Keep triggers and assets intact.
7. **Verify and document.** Update offline regression tests, parser docs and
   Preview handoff. Regenerate bindings; run formatting, lint and the full
   suite. Compare five regional exports on identical inputs, reconstruct old
   kit lists, check both protobuf schemas, exercise a failed refresh and
   offline replay, and verify translation stability using scratch outputs.
   Record results and new findings below. Do not publish a release.

## 9. Review fix results and findings (2026-12-24)

All seven review findings were addressed in the parser. The release workflow
diff against `master` (`6e79f6b`) contains only `raw_costumes_jp_v1_*.json`
and the `data-nice-v2` key. A clean release validates current inputs without
historical comparison. JP builds with a local `servant_data.json` still compare
verified appearances before writing outputs, even with JP last or `--force`.

### Catalog and schema verification

Ran `master`, the pre-fix branch (`412abdd`) and the revised parser on the
same Atlas snapshot in scratch directories. Compared all five servant JSON
exports and reconstructed the old skill and NP ID lists by filtering each
servant's entries in order using `battle_chara_id in entry.costumes`.

| Region | Servants | Costume assets | Classified | Owners with matches | Kit mismatches |
| --- | ---: | ---: | ---: | ---: | ---: |
| JP | 481 | 157 | 71 | 56 | 0 |
| CN | 451 | 138 | 56 | 42 | 0 |
| TW | 429 | 127 | 50 | 38 | 0 |
| KR | 432 | 125 | 50 | 38 | 0 |
| NA | 424 | 120 | 47 | 37 | 0 |

- All **667** regional costume records retained the same appearance values as
  `412abdd`. Every key had a matching face. All other servant fields agreed
  after accounting for the three retired fields and the addition of field 6
  relative to `master`. Mystic codes and craft essences were byte-identical.
- JP matched the section 5 fixture by asset and evidence: 26/32/8 direct
  bases, one reference, four title-only matches and 14 consistent explicit
  suffixes. Of 86 unclassified assets, 85 had registrations; Hyde's `600740`
  remained unregistered. These are snapshot results, not runtime thresholds.
- `Costume` now emits only `battle_chara_id` (1), `costume_id` (2) and
  `appearance_ascensions` (6). The pre-fix JP protobuf was 1,762,765 bytes;
  the revised file was 1,759,363 bytes. Discarding retired fields from the
  pre-fix data using the new descriptor reproduced the new bytes exactly.
  New readers decoded the old `master` file with empty field 6. The `master`
  reader decoded all 481 servants and 157 costumes from the new file with
  empty fields 3–5. JSON and protobuf matched for every costume.
- The old generated kit lists were fully reproducible. The retired kit
  equivalence field (3) conveyed a separate grouping that the parser no
  longer calculates. In particular, Mélusine's `304830` and `304840` share
  skills but still export `[1]` and `[2]` respectively.
- `fgo-translate` produced identical JSON, protobuf and scratch overwrite
  tables before and after the fixes, covering 11,567 keys.

### Migration, cache recovery and checks

- A live forced JP run upgraded the actual `20261211.1` JSON (479 servants,
  no `costumes`). All six JP outputs matched the five-region build. The raw
  cache comprised 15 groups and two individual fallbacks. A separate run
  upgraded `master` JSON with costumes predating field 6.
- Replayed captured inputs with a deliberate change to servant `100100`,
  asset `100130`, `[2] → [1]`. The forced build exited 1 and preserved all
  53 scratch files. A network-disabled repeat succeeded with identical hashes.
  A successful forced replay and subsequent offline run also matched.
- Offline tests cover partial migrations, malformed owners and registrations,
  empty playable catalogs, rejected enum changes, missing face keys, recovery
  from a mid-promotion error and reuse of an updated individual cache after
  removing its group. Promotion uses per-file atomic replacement with rollback
  on exceptions; it does not provide crash recovery across process termination.
- `uv sync --locked`, protobuf generation, `uv run ruff format .`,
  `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest -q`
  (**310 passed**) and `git diff --check master` passed.

**Pending handoff:** The [Preview plan](servant-costume-ascension-restrictions.md)
now describes the reserved fields and entry-based kit lookup. Verify the WIP
app uses that lookup before publishing. No app code was changed or tested here,
and no release was triggered. Supply Preview with the first field-6 release
tag and verify the released assets as described in section 6.3.
