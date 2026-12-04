---@class ChattyLittleNpc
local CLN = _G.ChattyLittleNpc
local Widgets = CLN.Widgets

---@class ReplayFrame
local ReplayFrame = CLN.ReplayFrame

-- ============================================================================
-- FRAME STYLES
-- Visual themes for the conversation frame and the NPC portrait docked above
-- it. A style only changes looks (backgrounds, borders, nameplate, progress
-- bars, header colors); layout, behaviour and Edit Mode are shared by all.
-- Row text colors are left alone: they carry meaning (playing, entry type,
-- high-contrast mode).
-- ============================================================================

local CIRCLE = "Interface\\CHARACTERFRAME\\TempPortraitAlphaMask"
local NAME_FONT = "Fonts\\MORPHEUS.TTF"

local GOLD = { 1.0, 0.82, 0.0, 1 }

local STYLES = {
    -- Frameless, like the objectives tracker (the original look).
    minimal = {
        label          = "Minimal",
        accent         = GOLD,
        frameBg        = nil,
        portraitBg     = nil,
        portraitBorder = nil,
        portraitShade  = false,  -- nothing behind the model: just the model
        letterbox      = false,
        nameplate      = nil,
        headerColor    = GOLD,
        divider        = { 1.0, 0.82, 0.0, 0.35 },
        buttons        = nil,
        subtitleBg     = { 0, 0, 0, 0.5 },
        subtitleBorder = nil,
        subtitleScale  = 1.0,
        rowTint        = nil,
        rowBar         = false,
        rowProgress    = 2,      -- px; 0 = none
        portraitProgress = false,
        portraitRegion = "bust", -- framing: "bust" (upper body), "portrait" (head and shoulders) or "head" (face)
        noCameraAnims  = false,  -- true keeps the framing still (no talk/emote camera moves)
    },
    -- Solid dark panel matching the settings window.
    panel = {
        label          = "Panel",
        accent         = { 1.0, 0.78, 0.20, 1 },
        frameBg        = { 0.055, 0.055, 0.07, 0.96 },
        frameBorder    = { 0.23, 0.23, 0.27, 1 },
        portraitBg     = { 0.03, 0.03, 0.045, 1 },
        portraitBorder = { 0.23, 0.23, 0.27, 1 },
        portraitShade  = false,
        letterbox      = false,
        nameplate      = "panel",
        headerColor    = { 1.0, 0.78, 0.20, 1 },
        divider        = { 1, 1, 1, 0.07 },
        buttons        = "box",
        subtitleBg     = { 0.09, 0.09, 0.115, 0.96 },
        subtitleBorder = { 0.23, 0.23, 0.27, 1 },
        subtitleScale  = 1.0,
        rowTint        = { 1.0, 0.78, 0.20, 0.08 },
        rowBar         = true,
        rowProgress    = 3,
        portraitProgress = false,
        portraitRegion = "bust",
        noCameraAnims  = false,
    },
    -- The portrait is the hero: head-and-shoulders shot and a big name.
    -- Portrait and list share one translucent backing so they read as a column.
    cinematic = {
        label          = "Cinematic",
        accent         = GOLD,
        frameBg        = { 0, 0, 0, 0.45 },
        frameBorder    = nil,
        portraitBg     = { 0, 0, 0, 0.45 },
        portraitBorder = nil,
        portraitShade  = true,
        letterbox      = false,
        nameplate      = "cinematic",
        headerColor    = { 0.66, 0.66, 0.68, 1 },
        divider        = nil,
        buttons        = "round",
        subtitleBg     = { 0, 0, 0, 0.62 },
        subtitleBorder = nil,
        subtitleScale  = 1.25,
        rowTint        = nil,
        rowBar         = false,
        rowProgress    = 0,
        portraitProgress = true,
        portraitRegion = "portrait", -- head and shoulders
        noCameraAnims  = true,
        portraitMinAspect = 0.75,    -- above/below: at least 75% of the window width tall
    },
}
ReplayFrame.FrameStyles = STYLES
ReplayFrame.FrameStyleOrder = { "minimal", "panel", "cinematic" }

local function rgba(c) return c[1], c[2], c[3], c[4] or 1 end

-- ----------------------------------------------------------------------------
-- Player colour overrides (Frame Designer)
-- profile.frameStyleColors = { [styleKey] = { [colorKey] = { r, g, b, a } } }
-- Kept per style on purpose: the styles start from very different colours
-- (Minimal has no background at all), so a colour tuned for one would look
-- wrong if it followed the player to another. See docs/frame-customization.md.
-- ----------------------------------------------------------------------------

-- The style fields a player may recolour, in the order the Frame Designer
-- lists them. Only colour fields: shapes and behaviour stay with the style.
ReplayFrame.FrameStyleColorKeys = {
    { key = "frameBg",        label = "Window Background",     desc = "Fill behind the queue list. Lower the opacity for a see-through window." },
    { key = "frameBorder",    label = "Window Border",         desc = "Edge around the window. Thickness and which sides are drawn are set in the Frame Designer." },
    { key = "portraitBg",     label = "Portrait Background",   desc = "Fill behind the NPC model." },
    { key = "portraitBorder", label = "Portrait Border",       desc = "Edge around the NPC portrait. Thickness and sides: Frame Designer." },
    { key = "headerColor",    label = "Header Text",           desc = "Colour of the window title." },
    { key = "divider",        label = "Header Divider",        desc = "Line under the window title." },
    { key = "accent",         label = "Accent",                desc = "Progress bars, the playing-row marker, the nameplate tab and the Cinematic name." },
    { key = "rowTint",        label = "Playing Row Highlight", desc = "Fill behind the queue entry that is playing." },
    { key = "subtitleBg",     label = "Subtitle Background",   desc = "Fill behind the subtitle box." },
    { key = "subtitleBorder", label = "Subtitle Border",       desc = "Edge around the subtitle box. Thickness and sides: Frame Designer." },
}

local TRANSPARENT = { 0, 0, 0, 0 }

-- GetFrameStyle runs for every queue row and every progress tick, so the
-- merged table is cached. It is rebuilt when the style, the profile's
-- override table (profile switch) or an override (setter below) changes.
local merged, mergedKey, mergedSrc, mergedDirty = nil, nil, nil, true

local function activeStyleKey()
    local key = CLN.db.profile.frameStyle
    return STYLES[key] and key or "minimal"
end

local function overridesFor(styleKey)
    local all = CLN.db.profile.frameStyleColors
    return type(all) == "table" and all[styleKey] or nil
end

--- The active style definition (falls back to Minimal), with the player's
--- colour overrides for that style applied on top.
function ReplayFrame:GetFrameStyle()
    local key = activeStyleKey()
    local over = overridesFor(key)
    if not over or next(over) == nil then return STYLES[key] end
    if merged and not mergedDirty and mergedKey == key and mergedSrc == over then return merged end
    local m = {}
    for k, v in pairs(STYLES[key]) do m[k] = v end
    for _, entry in ipairs(ReplayFrame.FrameStyleColorKeys) do
        local c = over[entry.key]
        if type(c) == "table" and c[1] then m[entry.key] = c end
    end
    merged, mergedKey, mergedSrc, mergedDirty = m, key, over, false
    return m
end

--- Switch the frame style ("minimal", "panel", "cinematic") and repaint.
function ReplayFrame:SetFrameStyleKey(key)
    CLN.db.profile.frameStyle = STYLES[key] and key or "minimal"
    self:ApplyFrameStyle()
end

--- Style choices for a dropdown: values table and display order.
function ReplayFrame:GetFrameStyleChoices()
    local values = {}
    for key, style in pairs(STYLES) do values[key] = style.label end
    return values, ReplayFrame.FrameStyleOrder
end

--- The colour in effect for `colorKey` in the active style (r, g, b, a).
--- A style without that element reports transparent.
function ReplayFrame:GetFrameStyleColor(colorKey)
    return rgba(self:GetFrameStyle()[colorKey] or TRANSPARENT)
end

--- True while `colorKey` has no player override in the active style.
function ReplayFrame:IsFrameStyleColorDefault(colorKey)
    local over = overridesFor(activeStyleKey())
    return not (over and over[colorKey])
end

--- Override one colour of the active style; r = nil removes the override.
--- Writes a fresh table instead of editing in place: the profile accessor can
--- hand back the shared defaults table, which must never be mutated.
function ReplayFrame:SetFrameStyleColor(colorKey, r, g, b, a)
    local styleKey = activeStyleKey()
    local all = {}
    for k, v in pairs(CLN.db.profile.frameStyleColors or {}) do all[k] = v end
    local over = {}
    for k, v in pairs(all[styleKey] or {}) do over[k] = v end
    over[colorKey] = r and { r, g, b, a or 1 } or nil
    all[styleKey] = next(over) and over or nil
    CLN.db.profile.frameStyleColors = all
    mergedDirty = true
    self:ApplyFrameStyle(true)
end

--- Drop every colour override of the active style.
function ReplayFrame:ResetFrameStyleColors()
    local styleKey = activeStyleKey()
    local all = {}
    for k, v in pairs(CLN.db.profile.frameStyleColors or {}) do
        if k ~= styleKey then all[k] = v end
    end
    CLN.db.profile.frameStyleColors = all
    mergedDirty = true
    self:ApplyFrameStyle(true)
end

-- ----------------------------------------------------------------------------
-- Part shapes (Frame Designer)
-- profile.frameStyleParts = { [styleKey] = { [partKey] = { [field] = value } } }
-- Per style, like the colours and for the same reason. A part's fill and
-- border colours stay in frameStyleColors (the keys below); this holds what a
-- colour can't say: gradient, border thickness and which sides are drawn.
-- ----------------------------------------------------------------------------

-- The painted parts, in the order the Frame Designer lists them.
ReplayFrame.FrameStyleParts = {
    { key = "window",   label = "Queue Window", fill = "frameBg",    border = "frameBorder" },
    { key = "portrait", label = "NPC Portrait", fill = "portraitBg", border = "portraitBorder" },
    { key = "subtitle", label = "Subtitles",    fill = "subtitleBg", border = "subtitleBorder" },
}

-- Field defaults when neither the player nor the style sets one. A style may
-- set its own in STYLES[key].parts[partKey]. gradient: nil = solid fill, else
-- "down" / "up" / "right" / "left" (the way the fill colour flows into
-- gradientEnd). gradientEnd nil = the fill colour fading to transparent.
-- cornerTopLeft / ...: each corner's radius in px, 0 = square.
local PART_DEFAULTS = {
    gradient     = nil,
    gradientEnd  = nil,
    cornerTopLeft     = 0,
    cornerTopRight    = 0,
    cornerBottomLeft  = 0,
    cornerBottomRight = 0,
    borderSize   = 1,
    borderTop    = true,
    borderBottom = true,
    borderLeft   = true,
    borderRight  = true,
}
ReplayFrame.FramePartDefaults = PART_DEFAULTS

local function partInfo(partKey)
    for _, p in ipairs(ReplayFrame.FrameStyleParts) do
        if p.key == partKey then return p end
    end
end

local function partOverridesFor(styleKey, partKey)
    local all = CLN.db.profile.frameStyleParts
    local style = type(all) == "table" and all[styleKey] or nil
    return type(style) == "table" and style[partKey] or nil
end

--- One part field in effect for the active style: player override, else the
--- style's own, else PART_DEFAULTS.
function ReplayFrame:GetFramePartSetting(partKey, field)
    local key = activeStyleKey()
    local over = partOverridesFor(key, partKey)
    if over and over[field] ~= nil then return over[field] end
    local own = STYLES[key].parts and STYLES[key].parts[partKey]
    if own and own[field] ~= nil then return own[field] end
    return PART_DEFAULTS[field]
end

function ReplayFrame:IsFramePartSettingDefault(partKey, field)
    local over = partOverridesFor(activeStyleKey(), partKey)
    return not (over and over[field] ~= nil)
end

--- Set one part field for the active style; value = nil removes the override.
--- Copy-on-write at every level, as for the colours.
function ReplayFrame:SetFramePartSetting(partKey, field, value)
    local styleKey = activeStyleKey()
    local all = {}
    for k, v in pairs(CLN.db.profile.frameStyleParts or {}) do all[k] = v end
    local style = {}
    for k, v in pairs(all[styleKey] or {}) do style[k] = v end
    local part = {}
    for k, v in pairs(style[partKey] or {}) do part[k] = v end
    part[field] = value
    style[partKey] = next(part) and part or nil
    all[styleKey] = next(style) and style or nil
    CLN.db.profile.frameStyleParts = all
    self:ApplyFrameStyle(true)
end

--- Drop every shape override of one part in the active style (its colours
--- are separate: SetFrameStyleColor).
function ReplayFrame:ResetFramePart(partKey)
    local styleKey = activeStyleKey()
    local all = {}
    for k, v in pairs(CLN.db.profile.frameStyleParts or {}) do all[k] = v end
    local style = {}
    for k, v in pairs(all[styleKey] or {}) do style[k] = v end
    style[partKey] = nil
    all[styleKey] = next(style) and style or nil
    CLN.db.profile.frameStyleParts = all
    self:ApplyFrameStyle(true)
end

--- What Widgets skin:Apply needs to paint a part in the active style.
function ReplayFrame:GetFramePartSpec(partKey)
    local info = partInfo(partKey)
    if not info then return {} end
    local s = self:GetFrameStyle()
    local fill = s[info.fill]
    local gradient = self:GetFramePartSetting(partKey, "gradient")
    local gradientEnd = self:GetFramePartSetting(partKey, "gradientEnd")
    if gradient and fill and not gradientEnd then
        gradientEnd = { fill[1], fill[2], fill[3], 0 }
    end
    return {
        fill     = fill,
        gradient = gradient,
        fillEnd  = gradientEnd,
        border   = s[info.border],
        size     = self:GetFramePartSetting(partKey, "borderSize"),
        top      = self:GetFramePartSetting(partKey, "borderTop"),
        bottom   = self:GetFramePartSetting(partKey, "borderBottom"),
        left     = self:GetFramePartSetting(partKey, "borderLeft"),
        right    = self:GetFramePartSetting(partKey, "borderRight"),
        radii    = {
            tl = self:GetFramePartSetting(partKey, "cornerTopLeft"),
            tr = self:GetFramePartSetting(partKey, "cornerTopRight"),
            bl = self:GetFramePartSetting(partKey, "cornerBottomLeft"),
            br = self:GetFramePartSetting(partKey, "cornerBottomRight"),
        },
    }
end

--- Everything the player changed in the active style (colours and part
--- shapes) back to the style's own.
function ReplayFrame:ResetFrameStyle()
    local styleKey = activeStyleKey()
    local all = {}
    for k, v in pairs(CLN.db.profile.frameStyleParts or {}) do
        if k ~= styleKey then all[k] = v end
    end
    CLN.db.profile.frameStyleParts = all
    self:ResetFrameStyleColors() -- also re-applies the style
end

-- ----------------------------------------------------------------------------
-- Layout shared by every style
-- ----------------------------------------------------------------------------

--- Pixels between the docked portrait and the window; 0 = touching, so a
--- portrait without a bottom border sits on the window's top border.
function ReplayFrame:GetPortraitGap()
    local gap = tonumber(CLN.db.profile.portraitGap)
    if not gap then return 2 end
    return math.max(0, math.min(40, gap))
end

--- The shot the portrait uses: the style's region, except that a side-docked
--- (tall, narrow) portrait swaps the waist-up "bust" for "side" (head to waist,
--- narrow width fit) so the model isn't shrunk to fit the narrow width.
function ReplayFrame:GetPortraitRegion()
    local region = self:GetFrameStyle().portraitRegion or "bust"
    local pos = self.GetPortraitPosition and self:GetPortraitPosition()
    if region == "bust" and (pos == "left" or pos == "right") then
        return "side"
    end
    return region
end

-- Camera tuning per shot, set in the Portrait Tuner (developer window) and
-- saved per profile; paste its Lua lines here to make them the defaults.
-- Key: shot ("bust", "side", ...) or "shot:bodyType" ("bust:wide_beast").
-- Fields: height / side (fractions of model height), zoom (x closer),
-- pitch / orbit (camera angle, degrees), facing (model turn, degrees).
ReplayFrame.ShotTuningDefaults = {}

--- Camera tuning for a shot: body-type specific first, then the whole shot.
---@param shot string
---@param bodyType string|nil morphology class, e.g. "tall_humanoid"
---@return table|nil
function ReplayFrame:GetShotTuning(shot, bodyType)
    local saved = CLN.db.profile.portraitShotTuning
    local defaults = ReplayFrame.ShotTuningDefaults
    if shot and bodyType then
        local key = shot .. ":" .. bodyType
        local t = (saved and saved[key]) or defaults[key]
        if t then return t end
    end
    return shot and ((saved and saved[shot]) or defaults[shot]) or nil
end

--- Save the camera tuning for a shot key ("bust" or "bust:tall_humanoid");
--- nil or an empty table drops it, back to the default. Copy-on-write: the
--- profile accessor can hand back the shared defaults table.
--- Used by the Portrait Tuner and the Frame Designer.
function ReplayFrame:SetShotTuning(key, values)
    local all = {}
    for k, v in pairs(CLN.db.profile.portraitShotTuning or {}) do all[k] = v end
    local t = nil
    if type(values) == "table" and next(values) then
        t = {}
        for k, v in pairs(values) do t[k] = v end
    end
    all[key] = t
    CLN.db.profile.portraitShotTuning = all
    self:RefitPortrait()
end

--- Drop every saved shot tuning.
function ReplayFrame:ResetShotTuning()
    CLN.db.profile.portraitShotTuning = {}
    self:RefitPortrait()
end

--- Re-frame the live portrait so a camera change shows right away.
function ReplayFrame:RefitPortrait()
    if self.NpcModelFrame and self.NpcModelFrame:IsShown() and self.ApplyDefaultFit then
        self:ApplyDefaultFit(nil)
    end
end

-- ----------------------------------------------------------------------------
-- Small drawing helpers
-- ----------------------------------------------------------------------------

--- Four 1px edge textures around `region`, returned so they can be toggled.
local function makeBorder(parent, region, layer)
    local lines = {}
    for i = 1, 4 do
        lines[i] = parent:CreateTexture(nil, layer or "BORDER")
    end
    lines[1]:SetPoint("TOPLEFT", region, "TOPLEFT");     lines[1]:SetPoint("TOPRIGHT", region, "TOPRIGHT");       lines[1]:SetHeight(1)
    lines[2]:SetPoint("BOTTOMLEFT", region, "BOTTOMLEFT"); lines[2]:SetPoint("BOTTOMRIGHT", region, "BOTTOMRIGHT"); lines[2]:SetHeight(1)
    lines[3]:SetPoint("TOPLEFT", region, "TOPLEFT");     lines[3]:SetPoint("BOTTOMLEFT", region, "BOTTOMLEFT");   lines[3]:SetWidth(1)
    lines[4]:SetPoint("TOPRIGHT", region, "TOPRIGHT");   lines[4]:SetPoint("BOTTOMRIGHT", region, "BOTTOMRIGHT"); lines[4]:SetWidth(1)
    return lines
end

local function showBorder(lines, color)
    for _, t in ipairs(lines) do
        if color then
            t:SetColorTexture(rgba(color))
            t:Show()
        else
            t:Hide()
        end
    end
end

--- 2px track + fill bar along the bottom of `parent`; returns { track, fill }.
local function makeProgressBar(parent, layer)
    local track = parent:CreateTexture(nil, layer or "OVERLAY", nil, 1)
    track:SetPoint("BOTTOMLEFT", parent, "BOTTOMLEFT")
    track:SetPoint("BOTTOMRIGHT", parent, "BOTTOMRIGHT")
    local fill = parent:CreateTexture(nil, layer or "OVERLAY", nil, 2)
    fill:SetPoint("BOTTOMLEFT", track, "BOTTOMLEFT")
    fill:SetPoint("TOPLEFT", track, "TOPLEFT")
    fill:SetWidth(1)
    track:Hide(); fill:Hide()
    return { track = track, fill = fill }
end

local function setProgress(bar, frac, height, accent)
    if not bar then return end
    if not frac or height <= 0 then
        bar.track:Hide(); bar.fill:Hide()
        return
    end
    frac = math.max(0, math.min(1, frac))
    bar.track:SetHeight(height)
    bar.track:SetColorTexture(1, 1, 1, 0.14)
    bar.fill:SetColorTexture(rgba(accent))
    local w = bar.track:GetWidth() or 0
    bar.fill:SetWidth(math.max(0.001, w * frac))
    bar.track:Show()
    bar.fill:Show()
end

-- ----------------------------------------------------------------------------
-- Decoration construction (lazy, once)
-- ----------------------------------------------------------------------------

function ReplayFrame:_EnsureStyleFrameBg()
    if self._styleFrameBg or not self.DisplayFrame then return self._styleFrameBg end
    local bg = CreateFrame("Frame", nil, self.DisplayFrame)
    bg:SetAllPoints(self.DisplayFrame)
    bg:SetFrameLevel(self.DisplayFrame:GetFrameLevel())
    bg:EnableMouse(false)
    bg.skin = Widgets.CreateSkin(bg, bg)
    self._styleFrameBg = bg
    return bg
end

--- The subtitle box is a BackdropTemplate frame from UI.lua; its backdrop is
--- cleared once and a skin paints it instead (gradient, border sides).
function ReplayFrame:_EnsureSubtitleSkin()
    local f = self.SubtitleFrame
    if not f then return nil end
    if not f._clnSkin then
        if f.SetBackdrop then f:SetBackdrop(nil) end
        f._clnSkin = Widgets.CreateSkin(f, f)
    end
    return f._clnSkin
end

function ReplayFrame:_EnsurePortraitDeco()
    local container = self.ModelContainer
    if self._portraitDeco or not container then return self._portraitDeco end

    local deco = {}

    -- Overlay above the model for borders, bars, nameplate and progress
    local over = CreateFrame("Frame", nil, container)
    over:SetAllPoints(container)
    over:SetFrameLevel(container:GetFrameLevel() + 20)
    over:EnableMouse(false)
    -- Tells ModelFrame's stray-model-frame cleanup to leave this overlay alone
    over._clnStyleOverlay = true
    deco.over = over

    -- Fill behind the model (the container's own texture draws under its
    -- children) and the border on the overlay above it. After every paint
    -- (style change or resize) the overlays are clipped to its corners.
    deco.skin = Widgets.CreateSkin(container, container, {
        fillParent = container, fillSublevel = -7, edgeParent = over,
        onApply = function() self:_ClipPortraitOverlays() end,
    })

    deco.shade = over:CreateTexture(nil, "BACKGROUND")
    deco.shade:SetPoint("BOTTOMLEFT", over, "BOTTOMLEFT")
    deco.shade:SetPoint("BOTTOMRIGHT", over, "BOTTOMRIGHT")
    deco.shade:SetHeight(48)
    Widgets.SetGradient(deco.shade, "up", { 0, 0, 0, 0.55 }, { 0, 0, 0, 0 })

    deco.barTop = over:CreateTexture(nil, "ARTWORK")
    deco.barTop:SetPoint("TOPLEFT", over, "TOPLEFT")
    deco.barTop:SetPoint("TOPRIGHT", over, "TOPRIGHT")
    deco.barTop:SetHeight(10)
    deco.barTop:SetColorTexture(0, 0, 0, 1)
    deco.barBottom = over:CreateTexture(nil, "ARTWORK")
    deco.barBottom:SetPoint("BOTTOMLEFT", over, "BOTTOMLEFT")
    deco.barBottom:SetPoint("BOTTOMRIGHT", over, "BOTTOMRIGHT")
    deco.barBottom:SetHeight(10)
    deco.barBottom:SetColorTexture(0, 0, 0, 1)

    -- Panel nameplate: dark strip along the bottom with accent tab, name, context
    local plate = CreateFrame("Frame", nil, over)
    plate:SetPoint("BOTTOMLEFT", over, "BOTTOMLEFT", 1, 1)
    plate:SetPoint("BOTTOMRIGHT", over, "BOTTOMRIGHT", -1, 1)
    plate:SetHeight(24)
    plate.bg = plate:CreateTexture(nil, "BACKGROUND")
    plate.bg:SetAllPoints()
    plate.bg:SetColorTexture(0.03, 0.03, 0.045, 0.78)
    plate.tab = plate:CreateTexture(nil, "ARTWORK")
    plate.tab:SetSize(3, 14)
    plate.tab:SetPoint("LEFT", plate, "LEFT", 8, 0)
    plate.name = plate:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
    plate.name:SetPoint("LEFT", plate.tab, "RIGHT", 7, 0)
    plate.sub = plate:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")
    plate.sub:SetPoint("LEFT", plate.name, "RIGHT", 8, 0)
    plate.sub:SetPoint("RIGHT", plate, "RIGHT", -8, 0)
    plate.sub:SetJustifyH("LEFT")
    plate.sub:SetWordWrap(false)
    plate:Hide()
    deco.plate = plate

    -- Cinematic title: large display name with a small context line, bottom-left
    local title = CreateFrame("Frame", nil, over)
    title:SetPoint("BOTTOMLEFT", over, "BOTTOMLEFT", 12, 16)
    title:SetPoint("RIGHT", over, "RIGHT", -12, 0)
    title:SetHeight(40)
    title.name = title:CreateFontString(nil, "OVERLAY", "GameFontNormalHuge")
    title.name:SetPoint("BOTTOMLEFT", title, "BOTTOMLEFT", 0, 14)
    -- WoW's display font; the font object above stays if it isn't available
    pcall(title.name.SetFont, title.name, NAME_FONT, 20, "OUTLINE")
    title.name:SetShadowOffset(1, -1)
    title.sub = title:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
    title.sub:SetPoint("BOTTOMLEFT", title, "BOTTOMLEFT", 1, 0)
    title.sub:SetPoint("RIGHT", title, "RIGHT")
    title.sub:SetJustifyH("LEFT")
    title.sub:SetWordWrap(false)
    title.sub:SetTextColor(0.82, 0.82, 0.85)
    title.sub:SetShadowOffset(1, -1)
    title:Hide()
    deco.title = title

    deco.progress = makeProgressBar(over, "OVERLAY")

    self._portraitDeco = deco
    -- Narrow side portraits need smaller/stacked name text
    container:HookScript("OnSizeChanged", function() self:_LayoutPortraitText() end)
    return deco
end

--- Clip the shade, letterbox bars, nameplate strip and progress bar to the
--- portrait's rounded corners (its skin's radii as drawn: clamped and grown
--- to the border), so nothing square covers a rounded corner. Masks rather
--- than skins of their own: these strips are often shorter than the radius.
function ReplayFrame:_ClipPortraitOverlays()
    local deco = self._portraitDeco
    if not deco then return end
    local over, R = deco.over, deco.skin.radii or {}
    for _, tex in ipairs({ deco.shade, deco.barTop, deco.barBottom, deco.progress.track, deco.progress.fill }) do
        Widgets.ClipToCorners(tex, over, over, R)
    end
    Widgets.ClipToCorners(deco.plate.bg, deco.plate, over, R)
end

local NARROW_PLATE_W = 200 -- below this the panel nameplate stacks name over context

--- Fit the nameplate / cinematic title text to the portrait's current width.
function ReplayFrame:_LayoutPortraitText()
    local deco = self._portraitDeco
    local container = self.ModelContainer
    if not (deco and container) then return end
    local w = container:GetWidth() or 0
    if w <= 0 then return end

    -- Cinematic: name font scales with width (12-20px), both lines truncate
    local title = deco.title
    local size = math.max(12, math.min(20, math.floor(w / 12)))
    if title._fontSize ~= size then
        title._fontSize = size
        pcall(title.name.SetFont, title.name, NAME_FONT, size, "OUTLINE")
    end
    title.name:SetWidth(math.max(20, w - 24))
    title.name:SetWordWrap(false)
    title.name:SetJustifyH("LEFT")

    -- Panel: one line when wide; name over context when narrow
    local plate = deco.plate
    plate.name:SetWordWrap(false)
    plate.name:ClearAllPoints()
    plate.sub:ClearAllPoints()
    if w < NARROW_PLATE_W then
        plate:SetHeight(34)
        plate.name:SetPoint("TOPLEFT", plate.tab, "TOPRIGHT", 7, 1)
        plate.name:SetPoint("RIGHT", plate, "RIGHT", -6, 0)
        plate.sub:SetPoint("TOPLEFT", plate.name, "BOTTOMLEFT", 0, -2)
        plate.sub:SetPoint("RIGHT", plate, "RIGHT", -6, 0)
        plate.tab:SetHeight(26)
    else
        plate:SetHeight(24)
        plate.tab:SetHeight(14)
        plate.name:SetPoint("LEFT", plate.tab, "RIGHT", 7, 0)
        -- Natural width, capped so the context still fits beside it
        local natural = (plate.name.GetUnboundedStringWidth and plate.name:GetUnboundedStringWidth())
            or plate.name:GetStringWidth() or 0
        plate.name:SetWidth(math.max(20, math.min(natural + 2, w * 0.6)))
        plate.sub:SetPoint("LEFT", plate.name, "RIGHT", 8, 0)
        plate.sub:SetPoint("RIGHT", plate, "RIGHT", -8, 0)
    end
    plate.name:SetJustifyH("LEFT")
end

--- Background, border or round backing behind a header icon button.
local function styleHeaderButton(btn, mode)
    if not btn then return end
    if not btn._styleBox then
        btn._styleBox = btn:CreateTexture(nil, "BACKGROUND")
        btn._styleBox:SetPoint("TOPLEFT", btn, "TOPLEFT", -2, 2)
        btn._styleBox:SetPoint("BOTTOMRIGHT", btn, "BOTTOMRIGHT", 2, -2)
        btn._styleBorder = makeBorder(btn, btn._styleBox, "BORDER")
        btn._styleRound = btn:CreateTexture(nil, "BACKGROUND")
        btn._styleRound:SetTexture(CIRCLE)
        btn._styleRound:SetPoint("CENTER")
        btn._styleRound:SetSize(24, 24)
        btn._styleRound:SetVertexColor(0, 0, 0, 0.55)
    end
    if mode == "box" then
        btn._styleBox:SetColorTexture(0.09, 0.09, 0.115, 1)
        btn._styleBox:Show()
        showBorder(btn._styleBorder, { 0.23, 0.23, 0.27, 1 })
        btn._styleRound:Hide()
    elseif mode == "round" then
        btn._styleBox:Hide()
        showBorder(btn._styleBorder, nil)
        btn._styleRound:Show()
    else
        btn._styleBox:Hide()
        showBorder(btn._styleBorder, nil)
        btn._styleRound:Hide()
    end
end

-- ----------------------------------------------------------------------------
-- Applying a style
-- ----------------------------------------------------------------------------

--- Apply the selected frame style to the conversation frame and portrait.
--- Safe to call repeatedly (on load, option change, profile switch).
--- colorsOnly skips the portrait re-layout and re-fit: a colour change can't
--- move anything, and the colour picker calls this on every drag step.
---@param colorsOnly boolean|nil
function ReplayFrame:ApplyFrameStyle(colorsOnly)
    if not self.DisplayFrame then return end
    local s = self:GetFrameStyle()

    -- Conversation frame background and border. The border no longer needs a
    -- background: Minimal with only a border colour set draws just the edge.
    local bg = self:_EnsureStyleFrameBg()
    if bg then
        local spec = self:GetFramePartSpec("window")
        bg.skin:Apply(spec)
        bg:SetShown(spec.fill ~= nil or spec.border ~= nil)
    end

    -- Header title, divider and icon buttons
    if self.HeaderText then self.HeaderText:SetTextColor(rgba(s.headerColor)) end
    if self.HeaderDivider then
        -- No divider: keep the texture (the queue list anchors to it) but make
        -- it transparent; its alpha is animated by collapse/expand.
        self.HeaderDivider:SetColorTexture(rgba(s.divider or { 0, 0, 0, 0 }))
    end
    for _, btn in ipairs({ self.CollapseButton, self.ClearButton, self.OptionsButton, self.EditModeButton, self.LockButton }) do
        styleHeaderButton(btn, s.buttons)
    end

    -- Subtitle box
    local subtitleSkin = self:_EnsureSubtitleSkin()
    if subtitleSkin then subtitleSkin:Apply(self:GetFramePartSpec("subtitle")) end

    -- Portrait decoration
    local deco = self:_EnsurePortraitDeco()
    if deco then
        deco.over:Show()
        deco.skin:Apply(self:GetFramePartSpec("portrait"))
        deco.shade:SetShown(s.portraitShade and true or false)
        deco.barTop:SetShown(s.letterbox and true or false)
        deco.barBottom:SetShown(s.letterbox and true or false)
        deco.plate.tab:SetColorTexture(rgba(s.accent))
        deco.title.name:SetTextColor(rgba(s.accent))
        if not s.portraitProgress then setProgress(deco.progress, nil, 0) end
    end

    -- Re-lay out (close-ups drop the model offset) and re-frame the portrait
    if not colorsOnly then
        if self.LayoutModelArea then self:LayoutModelArea(self.DisplayFrame) end
        if self._hasValidModel and self.ApplyDefaultFit then self:ApplyDefaultFit() end
    end

    -- Queue rows: re-render so tint/bar/progress follow the new style
    -- (a hidden frame redraws its list when it is next shown)
    if self.DisplayFrame:IsShown() and self.RefreshQueueDataProvider then self:RefreshQueueDataProvider() end
    self:UpdateFrameStyleNameplate()
end

--- Fill the nameplate / cinematic title from what is playing now.
function ReplayFrame:UpdateFrameStyleNameplate()
    local deco = self._portraitDeco
    if not deco then return end
    local s = self:GetFrameStyle()
    local cur = CLN.VoiceoverPlayer.currentlyPlaying
    local name = cur and cur.npcId and self.GetNpcNameById and self:GetNpcNameById(cur.npcId) or nil
    if (not name or name == "") and cur and cur.npcId and CLN.NpcMetadataCache then
        local cached = CLN.NpcMetadataCache:Lookup(cur.npcId)
        name = cached and cached.name
    end

    local context
    if cur and cur.questId then
        local questTitle = CLN.GetTitleForQuestID and CLN:GetTitleForQuestID(cur.questId) or nil
        context = questTitle and ("Quest · " .. questTitle) or "Quest"
    elseif cur and cur.entryType == "Gossip" then
        context = "Gossip"
    end

    local hasName = name and name ~= ""
    deco.plate:SetShown(s.nameplate == "panel" and hasName and true or false)
    deco.title:SetShown(s.nameplate == "cinematic" and hasName and true or false)
    if not hasName then return end

    deco.plate.name:SetText(name)
    deco.plate.sub:SetText(context or "")
    deco.title.name:SetText(name)
    deco.title.sub:SetText(context and string.upper(context) or "")
    self:_LayoutPortraitText()
end

--- Show/update style extras on one queue row (called from SetQueueData).
function ReplayFrame:ApplyFrameStyleToRow(row, element)
    local s = self:GetFrameStyle()
    if not row._styleTint then
        row._styleTint = row:CreateTexture(nil, "BACKGROUND")
        row._styleTint:SetAllPoints()
        row._styleBar = row:CreateTexture(nil, "ARTWORK")
        row._styleBar:SetPoint("TOPLEFT", row, "TOPLEFT")
        row._styleBar:SetPoint("BOTTOMLEFT", row, "BOTTOMLEFT")
        row._styleBar:SetWidth(3)
        row._styleProgress = makeProgressBar(row, "ARTWORK")
    end
    local playing = element and element.isPlaying and not element.isDivider
    if playing and s.rowTint then
        row._styleTint:SetColorTexture(rgba(s.rowTint))
        row._styleTint:Show()
    else
        row._styleTint:Hide()
    end
    if playing and s.rowBar then
        row._styleBar:SetColorTexture(rgba(s.accent))
        row._styleBar:Show()
    else
        row._styleBar:Hide()
    end
    -- The playing row's timer re-shows this when the line has a duration
    setProgress(row._styleProgress, nil, 0)
end

--- Playback progress (0..1) for the playing row; also drives the portrait bar.
--- frac = nil hides both.
function ReplayFrame:SetFrameStyleProgress(row, frac)
    local s = self:GetFrameStyle()
    if row and row._styleProgress then
        setProgress(row._styleProgress, frac, s.rowProgress or 0, s.accent)
    end
    local deco = self._portraitDeco
    if deco then
        setProgress(deco.progress, s.portraitProgress and frac or nil, 2, s.accent)
    end
end
