<div style="display: flex; justify-content: space-between;">
    <span><h1>Chatty Little NPC </h1></span>
    <span style="display: inline-block;">
        <a href="https://www.paypal.com/donate/?hosted_button_id=CZGQYKYFRURMW" target="_blank">
            <img src="https://www.paypalobjects.com/en_US/i/btn/btn_donate_LG.gif" alt="Donate with PayPal">
        </a>
    </span>
</div>

Chatty Little NPC gives a voice to World of Warcraft's quest givers and NPCs. It plays AI-generated voiceovers for quest text, gossip, books and letters, with voices matched to each NPC's race and gender, and shows the NPC speaking in a small conversation frame.

**Download:** [CurseForge](https://www.curseforge.com/wow/addons/chatty-little-npc)  
**Discord:** [discord.gg/dVjTXBgNb](https://discord.gg/dVjTXBgNb)

## Demo

[![Chatty Little NPC demo video](https://img.youtube.com/vi/3VhY3L3A5Dg/hqdefault.jpg)](https://www.youtube.com/watch?v=3VhY3L3A5Dg)

Watch the demo on [YouTube](https://www.youtube.com/watch?v=3VhY3L3A5Dg).

## Getting Started

The addon itself contains no audio. The voices come in separate voiceover packs, one per expansion:

1. Install **Chatty Little NPC** from [CurseForge](https://www.curseforge.com/wow/addons/chatty-little-npc).
2. Install the voiceover packs for the content you play (see the list below).
3. `/reload` or log in. A welcome screen walks you through the main settings the first time.

| Expansion | Pack |
| --- | --- |
| Vanilla quests (Classic / Classic Era) | [CurseForge](https://www.curseforge.com/wow/addons/chatty-little-npc-vanilla) |
| Vanilla books & gossip (install with the quests pack) | [CurseForge](https://www.curseforge.com/wow/addons/chatty-little-npc-classic-forever-books-and-gossip) |
| The Burning Crusade | [CurseForge](https://www.curseforge.com/wow/addons/chatty-little-npc-the-burning-crusade) |
| Wrath of the Lich King | [CurseForge](https://www.curseforge.com/wow/addons/chatty-little-npc-wrath-of-the-lich-king) |
| Cataclysm | [CurseForge](https://www.curseforge.com/wow/addons/chatty-little-npc-cataclysm) |
| Mists of Pandaria | [CurseForge](https://www.curseforge.com/wow/addons/chatty-little-npc-mists-of-pandaria) |
| Warlords of Draenor | [CurseForge](https://www.curseforge.com/wow/addons/chatty-little-npc-warlords-of-draenor) |
| Legion | [CurseForge](https://www.curseforge.com/wow/addons/chatty-little-npc-legion) |
| Battle for Azeroth | [CurseForge](https://www.curseforge.com/wow/addons/chatty-little-npc-battle-for-azeroth) |
| Shadowlands | [CurseForge](https://www.curseforge.com/wow/addons/chatty-little-npc-shadowlands) |
| Dragonflight | [CurseForge](https://www.curseforge.com/wow/addons/chatty-little-npc-dragonflight) |
| The War Within | [CurseForge](https://www.curseforge.com/wow/addons/chatty-little-npc-the-war-within-en-us) |
| Midnight | [CurseForge](https://www.curseforge.com/wow/addons/chatty-little-npc-midnight-english-ai-voiceover) |

The About tab in the settings window shows which packs you have installed.

## Features

- **Voiced dialog**: quest greetings, descriptions, progress and completion text, NPC gossip, and readable items such as books and letters.
- **Distinct voices**: separate voices by race and gender, so different NPCs sound different.
- **Conversation frame**: an animated portrait of the speaking NPC with subtitles and a queue of upcoming lines. Choose from minimal, panel and cinematic styles, dock the portrait above, below or beside the text, and move it with Edit Mode.
- **Play button and keybind**: replay any line from the quest log or dialog window, or bind a key or controller button to play and stop voiceovers (Key Bindings > Chatty Little NPC).
- **Voiceover library**: browse, search and play every voiceover in your installed packs.
- **Plays well with Blizzard voice acting**: pauses for NPCs that already have Blizzard voice acting, with a whitelist you can manage.
- **Language-aware packs**: choose a voiceover language when packs for more than one language are installed.
- **Profiles**: per-character or shared settings profiles.
- **Compatible with** DialogueUI and ElvUI.

## Supported Game Versions

Retail (including Midnight), Mists of Pandaria Classic, Cataclysm Classic, Wrath Classic, Burning Crusade Classic, Classic Era and WoW Forever.

## Commands

| Command | What it does |
| --- | --- |
| `/clnsettings` | Open or close the settings window |
| `/clnlibrary` | Browse and play every installed voiceover |
| `/clnwelcome` | Show the welcome screen again |
| `/clnlogs` | Open the addon log window |

## For Addon Authors

Other addons can play, stop and react to voiceovers through `ChattyLittleNpc.API`. See the [API documentation](ChattyLittleNpc/docs/API.md).

## Help Expand the Database

Missing a voiceover? The addon can record the quest and NPC dialog you see while playing (**Track NPC Dialog Data** in Settings > Developer, on by default). New voiceovers are made from this data.

To share it, log out or `/reload` so the game saves the data, then post your `ChattyLittleNpc_Collector.lua` and `ChattyLittleNpc.lua` files in the **#data-gathering-chat** channel on [Discord](https://discord.gg/dVjTXBgNb). You'll find them in your game folder (`_retail_`, `_classic_` or `_classic_era_`) under:

```
WTF\Account\<ACCOUNT>\SavedVariables\
```

`ChattyLittleNpc_Collector.lua` holds the recorded dialog (since version 3.8). `ChattyLittleNpc.lua` holds the NPCs you marked as already voiced by Blizzard, and any dialog recorded before 3.8 that hasn't been moved yet.

## Roadmap

- (DONE) Different narrator voices for male and female NPCs.
- (DONE) Voiceovers for all dialog types: gossip, quest greeting, description, progress and completion.
- (DONE) Record dialog while playing so that missing voiceovers can be generated.
- (DONE) Distinct voices for different races and body types.
- (DONE) Voiceover packs for every expansion.
- (DONE) Voiceovers for books, letters and other readable items.
- (IN PROGRESS) Keep upgrading the voice engine to reduce hallucinations and improve voice quality.
- (IN PROGRESS) Voiceover packs in more languages.

## A Note on AI Use

Chatty Little NPC started in May 2024 as a hand-written experiment, and I spent roughly the first year building and learning by hand. From mid-2025, once models like Claude Opus 4 and Sonnet 4 became accurate enough and available in VS Code, I started using AI more and more to help maintain the addon and build new features. That work is currently done with Anthropic's Claude Opus 5.5 model.
