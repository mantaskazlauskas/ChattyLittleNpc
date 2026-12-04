# Voiceover frame customization (Customize tab, Frame Designer)

The voiceover frame (in code `ReplayFrame`: the NPC portrait plus the playback queue) has a
**Customize** tab in the settings window. It holds two option groups:

| Group | File | What it sets |
|-------|------|--------------|
| Appearance (`FrameAppearance`) | `ChattyLittleNpc/src/Options/Customize.lua` | frame style, colour + opacity overrides for that style, and the **Open Frame Designer** button |
| Frame Layout (`FrameLayout`) | `ChattyLittleNpc/src/Options/FrameLayout.lua` | Edit Mode, text size, scale, portrait height/position, docking, exact X/Y position, play button |

The **Display** tab keeps the behaviour settings (enable, compact mode, combat hide, idle fade, badges,
history), subtitles and the model renderer.

## Colour overrides

A frame style (`ReplayFrame/FrameStyles.lua`, `STYLES`) is a table of colours and shape/behaviour
flags. The player may override only the colour fields listed in `ReplayFrame.FrameStyleColorKeys`;
`Options/Customize.lua` builds one swatch per entry, so adding a colourable field means adding it to
that list (and making `ApplyFrameStyle` / the row and progress helpers read it from the style).

Saved per profile:

```lua
profile.frameStyleColors = {
    panel   = { frameBg = { r, g, b, a }, accent = { r, g, b, a } },
    minimal = { frameBg = { 0, 0, 0, 0.4 } },
}
```

- `GetFrameStyle()` returns the style with the active style's overrides laid on top. The merged table is
  cached and rebuilt when the style key, the profile's override table (profile switch) or an override
  changes. With no overrides it returns the `STYLES` entry itself.
- A style that has no such element (Minimal has no `frameBg`) reports transparent `{0,0,0,0}`; setting
  a colour for it adds the element (e.g. a background behind Minimal).
- A border draws whenever its colour is set, with or without a fill (since the Frame Designer; before,
  `frameBorder` only drew while the window had a `frameBg`). The presets look the same: Minimal and
  Cinematic have no `frameBorder`.
- Writes are copy-on-write (`SetFrameStyleColor`, `ResetFrameStyleColors`): the profile accessor in
  `Core/Database.lua` can return the shared defaults table for an unset key, which must never be
  mutated.

**Decision: overrides are per style, not global.** The styles start from very different colours
(Minimal is frameless, Panel is opaque dark, Cinematic is translucent black), so a colour tuned for one
would look wrong after switching to another. Switching styles therefore shows that style's own colours,
and switching back restores the player's tuning.

**Opacity** is the alpha of each colour (the picker's opacity slider). The whole-window alpha is not a
setting here: the fade system (`WindowFade.lua`) owns it, fading to 1 when active and to
**Idle Opacity** (Display tab) when idle.

## Frame Designer

`ChattyLittleNpc_Tools/FrameDesigner.lua` (load-on-demand Tools module, opened through
`CLN.Tools:Toggle("frameDesigner")`). A sidebar of sections, each an option group rendered by
`ConfigSystem:LayoutGroupsInFrame`, the same renderer as the settings window:

| Section | Sets | Saved in |
|---------|------|----------|
| Style & Layout | frame style, portrait position / height, **gap to window**, reset style | `frameStyle`, `portraitPosition`, `npcModelFrameHeight`, `portraitGap` |
| Queue Window / NPC Portrait / Subtitles | fill colour, gradient + end colour, border colour, thickness (0–8 px), each side on/off | `frameStyleColors`, `frameStyleParts` (per style) |
| Text & Rows | title, divider, accent, playing-row colours | `frameStyleColors` (per style) |
| NPC Model | zoom, camera height / side, model facing for the current shot | `portraitShotTuning` (per shot) |

The window only writes through `ReplayFrame` setters (`SetFrameStyleKey`, `SetFrameStyleColor`,
`SetFramePartSetting`, `ResetFrameStyle`, `SetPortraitPosition`, `SetPortraitHeight`, `SetPortraitGap`,
`SetShotTuning`). The settings window's Frame Layout and Appearance options call the same setters, so
neither reaches into the other's option tables. Everything is saved as it changes; closing the window
loses nothing.

### Part shapes

`ReplayFrame.FrameStyleParts` lists the painted parts and the colour keys they use for fill and border
(`window`: `frameBg` / `frameBorder`, `portrait`: `portraitBg` / `portraitBorder`, `subtitle`:
`subtitleBg` / `subtitleBorder`). Their shapes are saved per profile, per style:

```lua
profile.frameStyleParts = {
    panel = {
        window   = { gradient = "down", gradientEnd = { 0, 0, 0, 0 }, borderBottom = false },
        portrait = { borderTop = false, borderSize = 2 },
    },
}
```

| Field | Default | Meaning |
|-------|---------|---------|
| `gradient` | nil (solid) | `"down"`, `"up"`, `"right"`, `"left"`: the way the fill colour flows into `gradientEnd` |
| `gradientEnd` | fill colour at alpha 0 | where the gradient ends |
| `borderSize` | 1 | edge thickness in px; 0 hides it |
| `borderTop` / `borderBottom` / `borderLeft` / `borderRight` | true | draw that side |

Lookup order: the player's value, then the style's own (`STYLES[key].parts[part]`, none set yet), then
`ReplayFrame.FramePartDefaults`. `GetFramePartSpec(part)` turns that into what the painter needs. Writes
are copy-on-write at every level and an emptied part or style is removed, like the colours.
`ResetFramePart(part)` drops one part's shapes; `ResetFrameStyle()` drops both the colours and the shapes of the active style.

**Drawing.** `Widgets.CreateSkin` (UI kit) paints a region with one fill texture and four edge textures:
top and bottom span the full width, left and right fit between them so a translucent border doesn't
double up in the corners. It replaces the window's and the subtitle box's Backdrop (fixed 1 px, all four
sides, no gradient). `Widgets.SetGradient` uses `Texture:SetGradient(orientation, minColor, maxColor)`,
listed in both the Retail 12.1.0 and the Forever 1.60.1 API exports (its min end is the bottom or left),
with the pre-10.0 `SetGradientAlpha` as a fallback. A solid fill is the same call with one colour, so a
texture never keeps an old gradient.

**Gap.** `portraitGap` (px, 0–40, default 2, the old fixed value) is the space `AnchorModelContainer`
leaves between a docked portrait and the window. With 0 the two touch, so e.g. a portrait without a
bottom border rests on the window's top border.

### Live preview

Opening the designer calls `ReplayFrame:BeginPreview("designer", { subtitle = true })`
(`ReplayFrame/Preview.lua`): the real window is shown and kept from fading, with sample queue rows, a
sample subtitle and a model (the target if it is an NPC, else the player) wherever nothing real is
showing. Closing calls `EndPreview`. Blizzard Edit Mode uses the same service as owner `"editmode"`
(it had its own copy of the sample rows before). The window stays in preview until the last owner ends
it, and `_forceShow` stays on while any edit mode is active. While a preview is active the same gates
that protect Edit Mode apply (`IsPreviewActive()`): no idle fade, and the model checks
(`CheckAndShowModel`, the window's OnHide hook, the state machine's late hide) leave the portrait alone.
`BuildQueueEntries` returns the sample rows while they are active and the real queue is empty, because
every list rebuild (a style change, the subtitle making room) goes through it. Leaving Edit Mode doesn't
end another owner's preview.

### Model camera

The NPC Model section edits the shot tuning that the Portrait Tuner also writes
(`ReplayFrame:GetShotTuning` / `SetShotTuning`), for the shot the current style and portrait side use
(`GetPortraitRegion`). While the designer is open, a mouse layer over the live portrait turns a drag into
camera height/side changes and the mouse wheel into zoom, saved at most 20 times a second. Tuning saved
for a body type (`bust:tall_humanoid`, Portrait Tuner) still wins over the shot-wide value for those
models. Dragging the model sideways depends on the renderer's camera axes; `SIDE_SIGN` in
`FrameDesigner.lua` flips it if it moves the wrong way.

### Decisions (2026-12-04)

- **Preview on the real frame, not a copy inside the window.** It is exactly what will show in game, and
  there is only one implementation of the frame's drawing to keep up to date.
- **Shapes are saved per style**, like the colours and for the same reason: each preset is a starting
  point, and switching styles and back keeps the player's design.
- **Model movement and zoom are per framing shot**, reusing the Portrait Tuner's tuning: one setting
  covers every NPC with that framing. Per-NPC tuning was left out.

## Colour picker

`Widgets.OpenColorPicker` (UI kit) wraps Blizzard's `ColorPickerFrame`, which is FrameXML and not in
the `wow-api-docs` export. Two shapes exist across the supported clients: `SetupColorPickerAndShow`
with `GetColorAlpha()` (Retail 10.2.5+ and Classic clients rebuilt on it), and the legacy fields
(`func`, `opacityFunc`, `cancelFunc`, `hasOpacity`, `opacity`) whose `OpacitySliderFrame` holds
transparency (`1 - alpha`). It feature-detects the first and falls back to the second. Cancel re-applies
the starting colour. The config system exposes it as option `type = 'color'` (AceConfig shape: `get`
returns `r, g, b, a`, `set(info, r, g, b, a)`, plus optional `reset` and `isDefault`).

## Exact position

**Position X / Y** move the window's centre relative to the screen centre
(`ReplayFrame:GetFrameCenterOffset` / `SetFrameCenterOffset` in `Position.lua`). Setting one undocks the
window from the objectives tracker. The window keeps the anchor point it was saved with and only its
offsets shift, because that point decides which edge stays put when the window collapses or resizes.
The result goes through `SaveFramePosition`, so the active Edit Mode layout is updated too.

## Idle fade and Hide When Idle (Display tab)

`WindowFade.lua` runs an idle timer on the window (`_IdleFadeTick`, every 0.2 s while it is shown). When
nothing has played and the mouse hasn't been over it for **Idle Fade Delay** seconds, it either:

- fades to **Idle Opacity** (`idleFadeOpacity`) and stays shown, so hovering its spot brings it back; or
- with **Hide When Idle** (`hideWhenIdle`, off by default) fades out fully and hides.

Hide When Idle sets `ReplayFrame._idleHidden`. While that flag and the setting are on,
`UpdateVisibility` keeps the window hidden on queue, history and settings updates; only playback
(including the short deferred-playback grace period) or Edit Mode clears it. Restoring from the
minimized button also clears it, and so does every time `UpdateVisibility` shows the window, so a
stale flag can't hide it early when the setting is switched on. The flag starts `true`, so with the
setting on the window first appears with the first voiceover rather than at login. The idle timer
treats the deferred-playback gap (`CLN._playbackPendingAt`) as playing, so it can't hide the window just
before a line starts. A profile switch runs the same transition as the checkbox
(`OnHideWhenIdleChanged`).

**Decision: hidden means hidden, not see-through.** A frame at alpha 0 still covers its area: its queue
rows and scrollbar catch clicks meant for the game world, and moving the mouse across the spot pops it
back up. Players asked for the window to exist only during playback, so the hide uses the same full
fade-out as the Enable toggle (`_DisplayFrameFadeOut`, which ends in `Hide()`). The trade-off: the
history list can't be reached while idle. Turn the setting off, or open Edit Mode, to get at it.
