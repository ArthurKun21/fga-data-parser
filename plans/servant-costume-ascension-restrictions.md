# Match costumes to ascensions in Teams and Script Maker

- **Status:** Preview handoff. The parser exports all six costume fields. Editor changes belong to FGA Preview.
- **Repository:** FGA Preview, inspected at `902a6d7c4`.
- **Producer:** [fga-data-parser implementation plan](fga-data-parser-costume-appearance-ascensions.md).
- **Prerequisite for shipping:** a reviewed `ArthurKun21/fga-data` release containing
  `Costume.appearance_ascensions` and the first release tag with that field.

This extends the [servant stage model](../docs/ascension_and_costume.md).
Application paths below are relative to the FGA Preview repository.
Keep the existing editor replay and skill selection behavior. Leave the `scripts` module,
game automation, screen recognition, command syntax and Preferred Support matching unchanged.

## User-visible decisions

- Show **Ascension** and **Costume** as two related selections for owned servants. Keep
  every available costume selectable. Include **No costume**. Omit the costume group for
  servants without costumes.
- Choosing a costume keeps the current ascension when compatible. Otherwise, automatically
  switch to the lowest compatible ascension and select the costume in the same draft edit.
- Manually choosing an ascension keeps a compatible costume. An incompatible choice clears
  the costume and uses the requested plain ascension. Never equip a different costume implicitly.
- **No costume** returns to the underlying ascension. Remember that ascension across saves,
  including the difference between ascensions 3 and 4 under the same costume.
- A costume with no verified restriction preserves the current ascension. Its own portrait,
  skills and Noble Phantasm (NP) remain authoritative. These choices describe the in-game
  party for the editor; they do not establish ownership or change the player's game settings.

## Data contract and release order

The parser owns classification for all servants, including future releases. Implement and
validate the producer plan first. FGA can develop against synthetic fixtures in parallel.
Mirror the parser's [Costume schema](../protos/fga_data_parser/servant.proto)
in `data/src/commonMain/proto/servant.proto`:

```proto
message Costume {
  int32 battle_chara_id = 1;
  int32 costume_id = 2;
  repeated int32 ascensions = 3;
  repeated int32 skill_ids = 4;
  repeated int32 np_ids = 5;
  repeated int32 appearance_ascensions = 6;
}
```

Keep the existing mappings for fields 1–5. The proposal to reserve fields 3–5
has been superseded. Preserve FGA's local `import "common.proto";` when
mirroring field 6. The parser uses a different import root.

| Field | Meaning and use |
| --- | --- |
| `battle_chara_id` (1) | Effective costume key for the portrait, skill and NP lookups. |
| `costume_id` (2) | Small ID scoped to its servant. Used for labels and raw gates. |
| `ascensions` (3) | Ascensions with matching gated skills and NPs, ignoring unlock thresholds. |
| `skill_ids` (4), `np_ids` (5) | Eligible entries in servant order, including upgrades and off-slot NPs. |
| `appearance_ascensions` (6) | Sorted, distinct compatible portrait keys in `1..4`. `[]` means no forced switch. |

For an equipped costume, use its skill and NP IDs or filter the original entries
by membership of `battle_chara_id` in `entry.costumes`. Preserve order and all
eligible upgrades. Select the primary NP from slot 1. For plain ascensions,
preserve the existing battle skill resolver using `locked` gates per slot.
`Skill.ascensions` includes leveling thresholds; relying on it alone would hide
Mélusine's `888550` at ascensions 1–2 even when fully unlocked. Keep existing
NP stage filtering.

Use real face keys for plain choices. A costume with an empty field 6 keeps
the current base; a nonempty field 6 restricts compatible choices. Mélusine's
two early costumes share skills and have distinct appearances. Never derive
field 6 from field 3, translated names, ID arithmetic, trait equality or image
URLs. No runtime Atlas API calls or servant-specific compatibility table in the app.

### 1. Load appearance metadata in `data`

1. In `data/atlas/model/ServantForm.kt`, add `CostumeData.appearanceAscensions` with an
   empty immutable default. Map it in `AtlasProtoMapping.kt`. Keep generated Wire types in
   `data`. Validate values, remove duplicates, and sort before selecting a default. Log invalid
   values and treat an unusable list as unknown.
2. Refresh the ignored `data/src/commonMain/composeResources/files/atlas/` assets from the
   reviewed release in the implementation checkout and build environment. The existing
   `DownloadAtlasDataTask` skips downloading if **any** `.pb` already exists. Verify the
   bundled `servant_data.pb` by decoding a known restricted costume. Do not commit the assets.
3. In `AtlasDataManagerImpl`, keep the downloaded servant snapshot authoritative. For a
   confirmed pre-field-6 cache, load the new bundled metadata once per snapshot and supplement
   only `appearanceAscensions` on exact `(servantId, battleCharaId, costumeId)` matches.
   Never replace cached names, portraits, skills, NPs or lists of available costumes.
4. Repeated fields have no presence bit. Use the producer's first field-6 release tag to
   identify older caches; compare the date and numeric daily version, including `.10` versus
   `.2`. Never fill an individual empty list in a current export. A snapshot already carrying
   field-6 data wins over a stale tag. If the version is unknown or the matching bundle is
   unavailable, preserve the cached behavior and allow selection without a forced switch.
   Keep the existing tag-based invalidation and avoid writing to `data/atlas`.

### 2. Preserve the effective stage and underlying ascension

Keep the existing `BattleScriptServantProto.stage` (field 3) as the effective appearance,
and `startingFormId` (field 4) as the optional alternate servant. In
`data/src/commonMain/proto/battle_common.proto`, add a field to
`BattleScriptServantProto` after confirming tag 5 is still free:

```proto
optional int32 costumeBaseAscension = 5;
```

Mirror the optional value in `BattleScriptServantData` and both directions of `TeamConversion.kt`.
Keep JSON defaults and unknown Wire fields compatible. A slot with Mélusine wearing `304850`
can start at either 3 or 4. The existing `stage = 304850` alone cannot distinguish them.

- **Plain ascension:** `stage` is `1..4`; the optional base is absent.
- **Costume:** `stage` is the costume's `battleCharaId`. The default base is the lowest
   compatible ascension, or the first available face for an unrestricted costume. Leave it
   unset when there are no ascension faces. Persist a non-default base, including
  4 for a `[3, 4]` costume. Keep the value absent when the default suffices.
- **Legacy costume:** derive the default base when absent. Ignore invalid or incompatible
  bases on read. Keep legacy null stages and unresolved keys intact. Merely opening a party
  or downloading a new snapshot must never dirty or rewrite it.
- **Replacement, removal or Support:** clear the old appearance and base. Moves, swaps, copies
  and exports carry them together. Revalidate costume ownership when changing Prelati's
  starting form. Keep the original collected servant reference.

### 3. Centralize the edit rules

Implement the compatibility and default-base calculation in the owning `data` models.
Give `BattleScriptServantData` distinct operations for selecting an ascension, choosing a
costume, clearing a costume and changing starting form. Use the current draft for every edit.
The current `withAppearance` accepts only the resulting effective stage and cannot by itself
distinguish those intents.

1. Resolve the active starting form and check that the slot is owned. Reject stale events for
   another servant or form, nonexistent costume keys and invalid ascension values.
2. Resolve the current base from the plain stage, a valid stored base, or the default described
   above. With no prior stage, use the first compatible key or 1 when making an explicit edit.
3. Apply the user's choice according to the rules above. Compute the next effective stage,
   base and skill selections atomically. Return the existing draft on a no-op.
4. Reuse `ServantData.atStage` on the original Atlas entry for the effective stage. Keep valid
   manual rank-ups, replace incompatible versions using the existing highest-ID default and
   leave genuinely unavailable slots generic. A base-only change under the same costume must
   not disturb the selected skills or NP.

### 4. Wire both editors and preserve replay

- In `teams/utils/TeamMapping.kt`, expose the selected base, selected costume key and
  compatible ascensions with the existing labels and thumbnails. In
  `teams/screens/TeamServantScreen.kt`, render two independently accessible selection groups.
  Show a localized hint such as “Ascensions 3 and 4” for restricted options. Selecting an
  option must visibly update both groups, the header, the skill rows and the NP in one edit.
- Extend `TeamsTeamServantAction` in `TeamsAction.kt`. Route the same intents through
  `TeamsViewModel` and `ScriptManagementScreen` / `ScriptManagementViewModel`. Retain each
  host's existing draft, Apply, Back and discard behavior. Use `core:ui` controls, wrapping
  layouts and `core:i18n` strings in the base and five translated locales.
- Keep `TeamPreview`, `FieldServantMapping`, `FieldReplay`, attack selection, routing and
  history keyed to the effective stage. The base helps edit the starting appearance only.
  A positive transform ascension still replaces a costume with a plain stage. A zero
  ascension keeps the existing transfer rules. Replay never equips a costume automatically
  or overwrites the saved starting party.

## Acceptance cases

| Starting state and action | Expected result |
| --- | --- |
| Mélusine `304800`, select `304830` or `304840` from any ascension | Base 1 or 2 respectively. Both use skill 3 `888550` and Arts NP `304801`. |
| Mélusine, select `304850` from 1, 2, 3 or 4 | Bases 3, 3, 3, 4 respectively. Skill 3 `888575`, Buster NP `304802`. |
| Base 4 with `304850`, save, reopen and clear | Base 4 and its distinct portrait return. Switching 3 ↔ 4 while equipped retains the costume. |
| `304840` equipped, manually choose ascension 1 | Clear the costume; use plain 1. Do not select `304830`. |
| Record skill 3 in either early Mélusine costume | History shows the original appearance. The next action sees plain 3 and the Buster NP. Deleting the skill restores the exact costume. |
| U-Olga Marie `4000100`, select `4000130` | Base 2; keep the three early skills available in `4000130`. |
| Mash `800100`, select `800210` from base 1 | Base 3; keep costume key `800210` and its Paladin skills and NP. |
| Shiki `102800`, select `102850` from base 4 | Keep 4. The parser supplies `[3, 4]` through the explicit title rule. |
| Unrestricted costume selected at base 2 | Preserve 2 across save, reopen and removal. |
| Unknown future servant with a synthetic `[2]` costume | Switch to 2 without changing any app-side ID list. |

## Verification and completion

- Extend `AtlasProtoMappingTest`, `AtlasDataManagerTest` and `PartyAppearanceTest` for field
  6, legacy/current caches, missing bundles, invalid IDs, stale bases, JSON and Wire round
  trips, no-op reads, skill selection and Support. Verify both schemas against the same
  producer artifact and its reviewed report.
- Enumerate every costume against every available ascension in a data-layer test, including
  alternate forms. The 2026-12-24 audit found 157 assets on 123 entries: 71 mapped costumes
  across 56 servants, 86 unclassified, and 628 combinations. Use the actual catalog at test
  time. Test inaccessible alternate forms at the model level without making them selectable.
- Extend `TeamMappingTest`, `TeamServantScreenTest`, `ScriptMakerTeamMappingTest` and the
  relevant view-model tests. Cover all twelve Mélusine combinations, direct costume changes,
  drafts in both hosts, saved team copies, Prelati, swaps and restoration. Inspect affected
  compact/tablet and accessibility snapshots before accepting any new local goldens.
- Run the repository's Android and JVM compilation, scoped host/JVM tests, filtered
  `:composeApp:verifyPaparazziAndroidMain`, localization checks and `spotlessCheck`. Run one
  Gradle build at a time.
- In an isolated `:desktopApp:hotRun` session, use `compose-hot-reload-desktopApp` to exercise
  both editors. Check the selected buttons, portraits, NP and skill changes, save/reopen,
  costume removal and transformation deletion. Decode the saved party to confirm that replay
  leaves the starting stage and optional base unchanged.
- Update `docs/battle-setup/teams.md` and
  `docs/battle-setup/script-team-and-field-display.md` in FGA Preview.
  Record the producer release tag, observed catalog totals, test results and live checks in
  this plan. Verify that `git diff` against the implementation baseline is empty for `scripts/`.
