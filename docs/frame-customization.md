# Voiceover frame customization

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
