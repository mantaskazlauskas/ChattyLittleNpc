# Developer documentation: Chatty Little NPC

Notes for whoever changes the addon next: how its parts fit together, the formats and contracts other
projects rely on, and why things work the way they do. One topic per file. When you change a format,
contract or workflow, update the matching page in the same change.

This folder isn't packaged (`pkgmeta.yaml` ignores `docs`). The player-facing description is in `README.md` and
`CURSEFORGE.md` at the repository root.

| Document | What it covers |
|----------|----------------|
| [collected-data.md](collected-data.md) | The `ChattyLittleNpc_Collector` module, the collected-data saved-variables layouts across versions, migration, the 1.x expansion stamp, and who reads the files |
| [voiceover-files.md](voiceover-files.md) | Pack file names the addon looks up, lookup order, and the `_C` / `_F` quest text edition tags per client |
| [frame-customization.md](frame-customization.md) | The settings window's Customize tab and the Frame Designer: per-style colours and part shapes (gradient, rounded corners, border thickness and sides) and how they are saved, the live preview, model camera per shot, the colour picker across clients, exact X/Y placement, idle fade and Hide When Idle |
| [../ChattyLittleNpc/docs/API.md](../ChattyLittleNpc/docs/API.md) | The public `ChattyLittleNpc.API` for other addons |
| [../ChattyLittleNpc/docs/ModelScene.md](../ChattyLittleNpc/docs/ModelScene.md) | ModelScene notes for the replay frame's model |
| [../ChattyLittleNpc/docs/C_ModelInfo.md](../ChattyLittleNpc/docs/C_ModelInfo.md) | `C_ModelInfo` reference notes |

## Modules

| Folder | Loaded | Job |
|--------|--------|-----|
| `ChattyLittleNpc/` | always | voiceover playback, the replay frame, settings |
| `ChattyLittleNpc_Collector/` | on demand, when **Track NPC Dialog Data** is on | records dialog for new voiceovers ([collected-data.md](collected-data.md)) |
| `ChattyLittleNpc_Tools/` | on demand, when one of its windows opens | logs, model inspection, portrait and item-prop tuning |

## Tests

`python ChattyLittleNpc/tests/run_tests.py` runs the Lua tests under lupa (Lua 5.4), and CI runs them on
every push (`.github/workflows/test.yml`). The harness stubs the WoW API. When code starts calling a new
global, add a stub there, or CI fails even though the code works in game.
