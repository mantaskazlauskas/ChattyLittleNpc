# Collected data (saved variables)

When **Track NPC Dialog Data** is on, the addon records what the player sees in game: NPC names, sex,
race and zone, gossip lines, quest texts, and item and game-object texts such as books. The data app
(`chatty-little-npc-data-v2`) imports this to build voiceover lines, so the layout below is a
**contract with that app**. If you change it, change the importer too (its
`docs/05-data-sources.md`, "Saved-variables layouts").

## Who owns it

Since 3.8 the recording lives in the load-on-demand `ChattyLittleNpc_Collector` module. Players who
don't record never load it or its saved variables.

| Piece | File | Job |
|-------|------|-----|
| Loader | `ChattyLittleNpc/src/Collector.lua` | loads the module at login when recording is on, and as soon as the box is ticked. `Collector:Active()` returns the tracker, or nil when recording is off |
| Layout and migration | `ChattyLittleNpc/Core/CollectedData.lua` | the shared helpers: `Npcs()`/`Units()` accessors, `Bucket`, `FillMissing`, `MoveInto`, `MigrateTable` |
| Adoption | `ChattyLittleNpc_Collector/Collector.lua` | on first load, moves the old main-addon tables into the module's own and clears the old globals |
| Recording | `ChattyLittleNpc_Collector/NpcDialogTracker.lua` | writes the entries, including the expansion stamp |

An addon can't be unloaded. After the box is unticked, the module stays loaded but `Active()` returns nil,
so nothing more is recorded.

## Layout across versions

| Addon version | Saved in | Globals | Shape |
|---------------|----------|---------|-------|
| 3.8 and later | `SavedVariables/ChattyLittleNpc_Collector.lua` | `ChattyLittleNpc_NpcInfoDB`, `ChattyLittleNpc_UnitInfoDB`, `ChattyLittleNpc_UnknownRaceModelsDB` | `[locale][id]` |
| 3.7 | `SavedVariables/ChattyLittleNpc.lua` | `NpcInfoDB`, `UnitInfoDB`, `UnknownRaceModelsDB` | `[locale][id]` |
| before 3.7 | `SavedVariables/ChattyLittleNpc.lua` | `NpcInfoDB`, `UnitInfoDB` | `[id][locale]` |

The main `.toc` still declares the old globals so that data from 3.7 and earlier isn't lost before the
collector has adopted it. Remove them from the `.toc` once players have had time to update.

Why is the locale first? Each client records in one language. Grouping by locale keeps one client's writes
in one bucket and lets the importer treat each language separately.

### Entries

```lua
ChattyLittleNpc_NpcInfoDB[locale][npcId] = {
    name, sex, hasMultipleGenders, race, creatureType, modelFileId,
    zone, subzone, quest_greeting,
    gossipOptions = { [md5(npcId .. text)[_gender]] = text },
    quests = { [questId] = { quest_detail, quest_progress, quest_complete, expansion } },
    expansion,          -- see below
}

ChattyLittleNpc_UnitInfoDB[locale][unitId] = {     -- items and game objects
    unitName, unitType,
    unitTexts = { [md5(unitId .. text)] = text },
    quests = { [questId] = { quest_detail, quest_progress, quest_complete, expansion } },
    expansion,
}
```

- Ids are stored as **numbers**. A book's id comes from its GUID as a string, and `"123"` and `123` are
  different keys, so `CollectedData.ToId` normalises them. Migration merges string ids into the numeric one.
- The gossip and unit-text keys are hashes of the cleaned text. The data app recomputes them
  (`AddonTextHash`), so the hashing is part of the contract too.
- **NPC 0** is a fake "Player" NPC. It holds quests that start or complete on their own (popups), and the
  narrator voices it.

### Migration rules

`CollectedData.MigrateTable` moves id-first entries into the locale-first layout and is safe to run on every load:

- An entry already present in the new layout wins. The old copy only fills in fields that are missing or
  empty (`FillMissing`).
- The old entry is deleted only after everything in it has moved. Anything not recognised stays where it is.
- An old entry with no locale level is filed under the client's locale, because it can only have been
  collected on this client.

## The expansion stamp (3.8.1)

The data app needs each NPC's and quest's expansion to pick voice packs. Scraping Wowhead for this is slow
and sometimes wrong. A **1.x client** (TOC interface below 20000: Classic Era `11509`, WoW Forever `16001`)
can only show vanilla content, so whatever it records is known to be Classic. In that case the tracker
writes `expansion = 1` on:

- NPC entries (`EnsureNpcInfoInitialized`), **except NPC 0**, which appears in every expansion;
- NPC quest entries when quest text is stored (`StoreQuestInfo`);
- unit entries (`EnsureUnitInfoInitialized`) and unit quest entries (`StoreUnitInfo`).

Rules and their reasons:

- **The numbers are the data app's `Expansions` enum**, where 1 = Classic. The app files WoW Forever
  as Classic too, so Forever doesn't get its own value.
- **Season of Discovery is skipped.** It runs a 1.x client, but it adds NPCs and quests that aren't
  Classic. It's detected with `C_Seasons.GetActiveSeason() == Enum.SeasonID.SeasonOfDiscovery`, falling back to
  2 when the client lacks the enum. Hardcore realms (season 3) are plain Classic content and do stamp.
- **Later clients don't stamp.** A TBC or Retail client shows older content as well, and no API says when
  something was added.
- **The version** comes from `CLN.gameVersion` or, when the main addon hasn't set it yet,
  `select(4, GetBuildInfo())`. The result is cached for the session.
- **A stamp is never cleared**, so an entry also seen in a later client keeps it.
- Data collected on Forever before 3.8.1 was stamped by hand on 2026-12-02 (backups in
  `SavedVariablesBackups/data/_forever_/manual-backups/`).

Tests: `TestCollectorModule` in `ChattyLittleNpc/tests/run_tests.py` covers Classic Era, Forever, Hardcore,
SoD (with and without the enum), 2.x+ clients, NPC 0, quest entries and the `GetBuildInfo` fallback. The
harness stubs `GetBuildInfo` as a Retail client, so other tests never stamp.

## What players are asked to send

**Both** `ChattyLittleNpc_Collector.lua` and `ChattyLittleNpc.lua`, after a logout or `/reload` (the game only
writes saved variables then). The collector file has the recorded dialog. The main file has
`VoicedNpcContributions`, which stays there because the whitelist reads it, and any pre-3.8 dialog the
collector hasn't adopted yet.

The instructions are repeated in several places. If the files change, update all of them:

- `ChattyLittleNpc/src/AddonInfo.lua`: the missing-voiceover `?` tooltip, the About tab and the welcome window
- `README.md`, `ChattyLittleNpc/README.md` and `CURSEFORGE.md`
- `CURSEFORGE.md` in every voiceover pack repository

## Who reads the files

- **The data app** imports `ChattyLittleNpc_Collector.lua` when an account has one, and otherwise
  `ChattyLittleNpc.lua`. It reads every layout above and the expansion stamp.
- **`SavedVariablesBackups` (svbackup)** merges SavedVariables into `data/<flavor>/ChattyLittleNpc_merged.lua`.
  Known gap: its `DATA_GLOBALS` only lists the `ChattyLittleNpc.lua` globals, so it doesn't back up the
  3.8+ collector file yet.
