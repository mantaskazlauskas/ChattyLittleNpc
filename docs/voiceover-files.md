# Voiceover file lookup

[Index](README.md)

Voiceover packs list their files in `VoiceoverList.lua`; the addon finds a line **by file name**. The names are
a contract with the data app (`chatty-little-npc-data-v2`, `docs/06-voiceover-pipeline.md`) and the TTS app's
pack export, so a name that has shipped never changes.

## Quest files

| Name | What |
|------|------|
| `<questId>_<Phase>_<npcId>.ogg` | that NPC's line (`Phase` = `Desc` / `Prog` / `Comp`) |
| `<questId>_<Phase>.ogg` | narrator, object or item line (no NPC) |
| either name + `_C` / `_F` | the same line in **Classic Era** / **WoW Forever** wording, where that client's quest text differs |

`CLN:FindQuestVoiceover` (`src/VoiceoverPacks.lua`) tries packs in language order, and in each pack:

1. the NPC's tagged files (each tag in `CLN:GetTextEditionChain()`), then the NPC's untagged file;
2. the shared tagged files, then the shared file;
3. the lowest-named NPC file for that quest phase, tagged ones first, when the speaker is unknown (quest log
   play buttons, replays).

The speaker's own voice beats the client's wording: an NPC's untagged file wins over a shared `_C` file,
because the shared file is a different speaker (narrator or object). The data app tags every speaker of a
phase together, so this only matters when a file is missing.

## Edition chain

Some quests read differently on Classic Era or Forever than on retail (Cataclysm rewrote many, Forever reworded
some). The untagged file is the base wording; tags exist only where a client differs.

| Client (`GetBuildInfo` version) | Chain | Why |
|---|---|---|
| WoW Forever, `1.60`+ | `F`, `C` | most Forever quests read like Classic Era; `_F` only where Forever changed them |
| `1.x` (below 1.60), `2.x`, `3.x` (Classic Era, TBC/Wrath Classic and Anniversary) | `C` | pre-Cataclysm wording |
| `4.x` and later (retail, Cataclysm/Mists Classic) | none | they use the retail wording |

The chain is computed once per session. Addon versions before this lookup ignore tagged files and play the
untagged one, so packs and addon can be released in either order.
