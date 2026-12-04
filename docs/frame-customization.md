# Voiceover frame customization (Customize tab)

The voiceover frame (in code `ReplayFrame`: the NPC portrait plus the playback queue) has a
**Customize** tab in the settings window. It holds two option groups:

| Group | File | What it sets |
|-------|------|--------------|
| Appearance (`FrameAppearance`) | `ChattyLittleNpc/src/Options/Customize.lua` | frame style, and colour + opacity overrides for that style |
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
- `frameBorder` only draws while the window has a background (`frameBg`), as before.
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
