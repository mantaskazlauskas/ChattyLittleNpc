-- FrameDesigner.lua - Window for designing the voiceover frame with a live preview.
--
-- Opening it puts the real voiceover frame in preview (ReplayFrame:BeginPreview:
-- shown, sample lines, a sample subtitle and a model), so every change is seen
-- exactly as it will look in game. The window only edits settings through the
-- ReplayFrame setters (FrameStyles.lua, Position.lua); it draws nothing of the
-- voiceover frame itself, and closing it loses nothing (everything is saved as
-- it changes). Looks are saved per frame style, model camera per framing shot.
-- See docs/frame-customization.md.
--
-- Controls are option tables rendered by ConfigSystem (Core/Config.lua), the
-- same renderer the settings window uses, so they look and behave alike.

---@class ChattyLittleNpc
local CLN = _G.ChattyLittleNpc
local Widgets = CLN.Widgets

---@class FrameDesigner
local FrameDesigner = {}
CLN.FrameDesigner = FrameDesigner

local WINDOW_W, WINDOW_H = 600, 560
local SIDEBAR_W = 150
local PREVIEW_OWNER = "designer"

-- Dragging the portrait: cursor movement (in portrait heights) times this is
-- the change in shot height/side (fractions of model height). The close shots
-- show about half the model, hence 0.5.
local DRAG_SCALE = 0.5
-- Shot "side" moves the camera target sideways. Which screen direction that is
-- depends on the renderer's camera axes; -1 flips it if dragging right moves
-- the model left in game.
local SIDE_SIGN = 1
local ZOOM_MIN, ZOOM_MAX, ZOOM_STEP = 0.5, 2.5, 0.05

local function RF() return CLN.ReplayFrame end

local function clamp(v, lo, hi) return math.max(lo, math.min(hi, v)) end
local function round(v, step) return math.floor(v / step + 0.5) * step end

local function styleLabel()
    local values = RF():GetFrameStyleChoices()
    return values[CLN.db.profile.frameStyle or "minimal"] or "Minimal"
end

-- ---------------------------------------------------------------------------
-- Model camera (per shot)
-- ---------------------------------------------------------------------------

local function currentShot() return RF():GetPortraitRegion() end

--- Editable copy of the current shot's tuning (saved, else built-in default).
local function shotTuning()
    local t = {}
    for k, v in pairs(RF():GetShotTuning(currentShot(), nil) or {}) do t[k] = v end
    return t
end

--- Set one tuning field; the neutral value removes it, so a shot back at
--- neutral saves nothing.
local function setShotField(field, value, neutral)
    local t = shotTuning()
    t[field] = (value ~= neutral) and value or nil
    RF():SetShotTuning(currentShot(), t)
end

local function shotField(field, neutral)
    local v = tonumber(shotTuning()[field])
    if v == nil then return neutral end
    return v
end

-- ---------------------------------------------------------------------------
-- Option tables, one group per section
-- ---------------------------------------------------------------------------

local GRADIENTS = {
    none  = "None (solid)",
    down  = "Top to bottom",
    up    = "Bottom to top",
    right = "Left to right",
    left  = "Right to left",
}
local GRADIENT_ORDER = { "none", "down", "up", "right", "left" }

local function colorOption(order, colorKey, name, desc)
    return {
        order = order,
        type = 'color',
        hasAlpha = true,
        name = name,
        desc = desc,
        get = function() return RF():GetFrameStyleColor(colorKey) end,
        -- Refresh all: the gradient end swatch shows the fill colour until set
        set = function(_, r, g, b, a)
            RF():SetFrameStyleColor(colorKey, r, g, b, a)
            FrameDesigner:RefreshControls()
        end,
        reset = function()
            RF():SetFrameStyleColor(colorKey, nil)
            FrameDesigner:RefreshControls()
        end,
        isDefault = function() return RF():IsFrameStyleColorDefault(colorKey) end,
    }
end

local CORNER_FIELDS = {
    { field = "cornerTopLeft",     label = "Top Left Corner" },
    { field = "cornerTopRight",    label = "Top Right Corner" },
    { field = "cornerBottomLeft",  label = "Bottom Left Corner" },
    { field = "cornerBottomRight", label = "Bottom Right Corner" },
}

local SIDES = {
    { field = "borderTop",    label = "Top Border" },
    { field = "borderBottom", label = "Bottom Border" },
    { field = "borderLeft",   label = "Left Border" },
    { field = "borderRight",  label = "Right Border" },
}

--- Fill, gradient, border colour, thickness and sides for one painted part.
local function partGroup(part, order)
    local key = part.key
    local function noBorder() return RF():GetFramePartSpec(key).border == nil end
    local args = {
        fill = colorOption(1, part.fill, "Fill Colour",
            "Colour and opacity of the fill. With a gradient, this is where the gradient starts."),
        gradient = {
            order = 2,
            type = 'select',
            name = 'Gradient',
            desc = 'Blend the fill into a second colour across the ' .. part.label:lower() .. '.',
            values = GRADIENTS,
            sorting = GRADIENT_ORDER,
            get = function() return RF():GetFramePartSetting(key, "gradient") or "none" end,
            set = function(_, value) RF():SetFramePartSetting(key, "gradient", value ~= "none" and value or nil) end,
        },
        gradientEnd = {
            order = 3,
            type = 'color',
            hasAlpha = true,
            name = 'Gradient End Colour',
            desc = 'Where the gradient ends. Until you pick one, the fill colour fades to transparent.',
            disabled = function() return not RF():GetFramePartSetting(key, "gradient") end,
            get = function()
                local c = RF():GetFramePartSpec(key).fillEnd or { 0, 0, 0, 0 }
                return c[1], c[2], c[3], c[4] or 1
            end,
            set = function(_, r, g, b, a) RF():SetFramePartSetting(key, "gradientEnd", { r, g, b, a or 1 }) end,
            reset = function() RF():SetFramePartSetting(key, "gradientEnd", nil) end,
            isDefault = function() return RF():IsFramePartSettingDefault(key, "gradientEnd") end,
        },
        cornersHeader = { order = 4, type = 'header', name = 'Corners' },
        borderHeader = { order = 10, type = 'header', name = 'Border' },
        border = colorOption(11, part.border, "Border Colour",
            "Colour and opacity of the edge. Lower the opacity to 0 (or Reset on a style without a border) to remove it."),
        borderSize = {
            order = 12,
            type = 'range',
            name = 'Border Thickness',
            desc = 'Width of the edge in pixels. 0 hides it.',
            min = 0, max = 8, step = 1,
            disabled = noBorder,
            get = function() return RF():GetFramePartSetting(key, "borderSize") end,
            set = function(_, value) RF():SetFramePartSetting(key, "borderSize", value) end,
        },
    }
    for i, corner in ipairs(CORNER_FIELDS) do
        args[corner.field] = {
            order = 4 + i,
            type = 'range',
            name = corner.label,
            desc = "Roundness of this corner (radius in pixels). 0 keeps it square. If one of the corner's border sides is off, the border curves round the corner and stops there.",
            min = 0, max = 24, step = 1,
            get = function() return RF():GetFramePartSetting(key, corner.field) or 0 end,
            set = function(_, value) RF():SetFramePartSetting(key, corner.field, value) end,
        }
    end
    for i, side in ipairs(SIDES) do
        args[side.field] = {
            order = 12 + i,
            type = 'toggle',
            name = side.label,
            desc = 'Draw the ' .. side.label:lower() .. '. Leave a side out where this part meets another, e.g. no bottom border on a portrait sitting on the window.',
            disabled = noBorder,
            get = function() return RF():GetFramePartSetting(key, side.field) ~= false end,
            set = function(_, value) RF():SetFramePartSetting(key, side.field, value and true or false) end,
        }
    end
    args.resetPart = {
        order = 30,
        type = 'execute',
        name = 'Reset ' .. part.label,
        desc = "Return this part's colours, gradient, corners and border to the style's own.",
        func = function()
            RF():ResetFramePart(key)
            RF():SetFrameStyleColor(part.fill, nil)
            RF():SetFrameStyleColor(part.border, nil)
            FrameDesigner:RefreshControls()
        end,
    }
    return {
        order = order,
        type = 'group',
        name = part.label,
        desc = function() return 'Saved for the ' .. styleLabel() .. ' style.' end,
        args = args,
    }
end

local function layoutGroup()
    return {
        order = 1,
        type = 'group',
        name = 'Style & Layout',
        desc = 'Pick a style to start from. Everything you change in the other sections is saved for that style, so switching styles and back keeps your design.',
        args = {
            frameStyle = {
                order = 1,
                type = 'select',
                name = 'Frame Style',
                desc = 'The starting look. Your changes are kept separately for each style.',
                values = function() return (RF():GetFrameStyleChoices()) end,
                sorting = { 'minimal', 'panel', 'cinematic' },
                get = function() return CLN.db.profile.frameStyle or 'minimal' end,
                set = function(_, value)
                    RF():SetFrameStyleKey(value)
                    FrameDesigner:RefreshControls()
                end,
            },
            portraitHeader = { order = 10, type = 'header', name = 'NPC Portrait Placement' },
            portraitPosition = {
                order = 11,
                type = 'select',
                name = 'Portrait Position',
                desc = 'Which side of the queue window the NPC portrait sits on.',
                values = { above = 'Above', below = 'Below', left = 'Left', right = 'Right' },
                sorting = { 'above', 'below', 'left', 'right' },
                get = function() return CLN.db.profile.portraitPosition or 'above' end,
                set = function(_, value)
                    RF():SetPortraitPosition(value)
                    FrameDesigner:RefreshControls() -- the model shot can change with the side
                end,
            },
            portraitHeight = {
                order = 12,
                type = 'range',
                name = 'Portrait Height',
                desc = 'Height of the portrait when it is above or below the window.',
                min = 50, max = 300, step = 5,
                disabled = function()
                    local pos = CLN.db.profile.portraitPosition
                    return pos == 'left' or pos == 'right'
                end,
                get = function() return CLN.db.profile.npcModelFrameHeight or 140 end,
                set = function(_, value) RF():SetPortraitHeight(value) end,
            },
            portraitGap = {
                order = 13,
                type = 'range',
                name = 'Gap to Window',
                desc = 'Space between the portrait and the queue window. 0 joins them, e.g. a portrait without a bottom border resting on the window\'s top border.',
                min = 0, max = 40, step = 1,
                get = function() return RF():GetPortraitGap() end,
                set = function(_, value) RF():SetPortraitGap(value) end,
            },
            resetStyle = {
                order = 30,
                type = 'execute',
                name = 'Reset This Style',
                desc = 'Return every colour, gradient and border of the current style to its defaults. Placement and the model camera are kept.',
                func = function()
                    StaticPopup_Show("CLN_RESET_FRAME_STYLE", styleLabel())
                end,
            },
        },
    }
end

local function textGroup()
    local args = {}
    local keys = {
        { "headerColor", 1 }, { "divider", 2 }, { "accent", 3 }, { "rowTint", 4 },
    }
    for _, k in ipairs(keys) do
        for _, entry in ipairs(RF().FrameStyleColorKeys) do
            if entry.key == k[1] then args[k[1]] = colorOption(k[2], entry.key, entry.label, entry.desc) end
        end
    end
    return {
        order = 20,
        type = 'group',
        name = 'Text & Rows',
        desc = function() return 'Title, divider, accent and playing-row colours. Saved for the ' .. styleLabel() .. ' style.' end,
        args = args,
    }
end

local function modelGroup()
    local function slider(order, field, name, desc, lo, hi, step, neutral)
        return {
            order = order,
            type = 'range',
            name = name,
            desc = desc,
            min = lo, max = hi, step = step,
            get = function() return shotField(field, neutral) end,
            set = function(_, value) setShotField(field, value, neutral) end,
        }
    end
    return {
        order = 30,
        type = 'group',
        name = 'NPC Model',
        desc = function()
            return 'Drag the portrait to move the model and scroll over it to zoom. These apply to every NPC shown with the "'
                .. currentShot() .. '" framing (it depends on the style and the portrait position).'
        end,
        args = {
            zoom   = slider(1, "zoom",   "Zoom",          "How close the camera is. 1 is the default framing.", ZOOM_MIN, ZOOM_MAX, ZOOM_STEP, 1),
            height = slider(2, "height", "Camera Height", "Moves the camera up (the model moves down) as a fraction of the model's height.", -0.5, 0.5, 0.01, 0),
            side   = slider(3, "side",   "Camera Side",   "Moves the camera sideways as a fraction of the model's height.", -0.5, 0.5, 0.01, 0),
            facing = slider(4, "facing", "Model Facing",  "Turns the model (degrees).", -180, 180, 1, 0),
            resetModel = {
                order = 10,
                type = 'execute',
                name = 'Reset Model Camera',
                desc = 'Return this framing to its default.',
                func = function()
                    RF():SetShotTuning(currentShot(), nil)
                    FrameDesigner:RefreshControls()
                end,
            },
            openTuner = {
                order = 11,
                type = 'execute',
                name = 'More Camera Options',
                desc = 'Open the Portrait Camera window: camera pitch and orbit, emotes, and tuning per body type. Tuning saved for a body type wins over the settings here for those models.',
                func = function() CLN.Tools:Toggle("portraitTuner") end,
            },
        },
    }
end

--- Sections in sidebar order: key = group key in the args table.
local function buildSections()
    local sections, args = {}, {}
    local function add(key, label, group)
        sections[#sections + 1] = { key = key, label = label }
        args[key] = group
    end
    add("layout", "Style & Layout", layoutGroup())
    for i, part in ipairs(RF().FrameStyleParts) do
        add("part_" .. part.key, part.label, partGroup(part, 10 + i))
    end
    add("text", "Text & Rows", textGroup())
    add("model", "NPC Model", modelGroup())
    return sections, args
end

StaticPopupDialogs["CLN_RESET_FRAME_STYLE"] = {
    text = "Reset every colour, gradient and border of the %s style to its defaults?",
    button1 = "Reset",
    button2 = "Cancel",
    OnAccept = function()
        RF():ResetFrameStyle()
        FrameDesigner:RefreshControls()
    end,
    -- Blizzard popups sit in DIALOG, below this FULLSCREEN window; lift this one
    -- while it's shown and put the shared popup frame back afterwards.
    OnShow = function(self) self._clnStrata = self:GetFrameStrata(); self:SetFrameStrata("FULLSCREEN_DIALOG") end,
    OnHide = function(self) self:SetFrameStrata(self._clnStrata or "DIALOG") end,
    timeout = 0,
    whileDead = true,
    hideOnEscape = true,
    preferredIndex = 3,
}

-- ---------------------------------------------------------------------------
-- Drag / zoom on the live portrait
-- ---------------------------------------------------------------------------

--- A mouse layer over the live portrait while the designer is open: drag moves
--- the model, the wheel zooms. Saved through SetShotTuning at most 20 times a
--- second; the portrait refits on each save.
local function ensurePortraitMouse()
    local container = RF().ModelContainer
    if not container then return nil end
    if FrameDesigner.portraitMouse then return FrameDesigner.portraitMouse end

    local m = CreateFrame("Frame", nil, container)
    m:SetAllPoints(container)
    m:SetFrameLevel(container:GetFrameLevel() + 30)
    m:EnableMouse(true)
    m:EnableMouseWheel(true)
    m:Hide()

    local hint = m:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
    hint:SetPoint("TOP", m, "TOP", 0, -4)
    hint:SetText("Drag to move · Scroll to zoom")
    hint:SetAlpha(0.8)

    local pending, lastSave = nil, 0
    local function flush(force)
        if not pending then return end
        local now = GetTime()
        if not force and now - lastSave < 0.05 then return end
        lastSave = now
        RF():SetShotTuning(currentShot(), pending)
        pending = nil
        FrameDesigner:RefreshControls()
    end

    m:SetScript("OnMouseDown", function(self, button)
        if button ~= "LeftButton" then return end
        self.dragX, self.dragY = GetCursorPosition()
    end)
    m:SetScript("OnMouseUp", function(self)
        self.dragX, self.dragY = nil, nil
        flush(true)
    end)
    m:SetScript("OnHide", function(self)
        self.dragX, self.dragY = nil, nil
        flush(true)
    end)
    m:SetScript("OnUpdate", function(self)
        if self.dragX then
            local x, y = GetCursorPosition()
            if x ~= self.dragX or y ~= self.dragY then
                -- Cursor pixels to portrait heights (the portrait has its own scale)
                local scale = self:GetEffectiveScale() or 1
                local h = math.max(1, self:GetHeight() or 1)
                local t = pending or shotTuning()
                local zoom = tonumber(t.zoom) or 1
                local dx = (x - self.dragX) / scale / h * DRAG_SCALE / zoom
                local dy = (y - self.dragY) / scale / h * DRAG_SCALE / zoom
                -- Height raises the camera target, which moves the model down:
                -- dragging up must lower it
                t.height = round(clamp((tonumber(t.height) or 0) - dy, -0.5, 0.5), 0.001)
                t.side = round(clamp((tonumber(t.side) or 0) + dx * SIDE_SIGN, -0.5, 0.5), 0.001)
                if t.height == 0 then t.height = nil end
                if t.side == 0 then t.side = nil end
                pending = t
                self.dragX, self.dragY = x, y
            end
        end
        flush(false)
    end)
    m:SetScript("OnMouseWheel", function(_, delta)
        local t = pending or shotTuning()
        local zoom = clamp(round((tonumber(t.zoom) or 1) + delta * ZOOM_STEP, ZOOM_STEP), ZOOM_MIN, ZOOM_MAX)
        t.zoom = (zoom ~= 1) and zoom or nil
        pending = t
        flush(true)
    end)

    FrameDesigner.portraitMouse = m
    return m
end

-- ---------------------------------------------------------------------------
-- Window
-- ---------------------------------------------------------------------------

local function createFrame()
    local f = CreateFrame("Frame", "CLN_FrameDesigner", UIParent, "BackdropTemplate")
    f:SetSize(WINDOW_W, WINDOW_H)
    Widgets.ApplyBackdrop(f, Widgets.Colors.windowBg, Widgets.Colors.windowBorder)
    f:SetPoint("CENTER")
    f:SetMovable(true)
    f:SetClampedToScreen(true)
    f:EnableMouse(true)
    -- Opens from the settings window (DIALOG), so one strata above it, like
    -- the Portrait Tuner
    f:SetFrameStrata("FULLSCREEN")
    f:SetToplevel(true)
    f:Hide()
    tinsert(UISpecialFrames, "CLN_FrameDesigner") -- close with Escape

    f.titleBar = Widgets.CreateTitleBar(f, "Chatty Little NPC", { subtitle = "Frame Designer" })

    local sidebar = CreateFrame("Frame", nil, f)
    sidebar:SetPoint("TOPLEFT", f, "TOPLEFT", 12, -48)
    sidebar:SetPoint("BOTTOMLEFT", f, "BOTTOMLEFT", 12, 12)
    sidebar:SetWidth(SIDEBAR_W)
    f.sidebar = sidebar

    local note = sidebar:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")
    note:SetPoint("BOTTOMLEFT", sidebar, "BOTTOMLEFT", 0, 0)
    note:SetWidth(SIDEBAR_W)
    note:SetJustifyH("LEFT")
    note:SetText("Changes show on the voiceover frame right away and are saved as you go.")

    f.sections, f.args = buildSections()
    f.buttons, f.panels = {}, {}
    for i, section in ipairs(f.sections) do
        local b = Widgets.CreateButton(sidebar, section.label, SIDEBAR_W, 26)
        b:SetPoint("TOPLEFT", sidebar, "TOPLEFT", 0, -(i - 1) * 30)
        b:SetScript("OnClick", function() FrameDesigner:Select(section.key) end)
        f.buttons[section.key] = b
    end

    f:SetScript("OnHide", function() FrameDesigner:OnHide() end)
    return f
end

--- The scroll panel for one section, built on first use.
local function panelFor(f, key)
    if f.panels[key] then return f.panels[key] end
    local sf, content = Widgets.CreateScrollFrame(f)
    sf:SetPoint("TOPLEFT", f.sidebar, "TOPRIGHT", 14, 0)
    sf:SetPoint("BOTTOMRIGHT", f, "BOTTOMRIGHT", -24, 12)
    content:SetWidth(WINDOW_W - SIDEBAR_W - 12 - 14 - 24)
    local cfg = CLN.ConfigSystem:New()
    content._trackedControls = {}
    local h = cfg:LayoutGroupsInFrame(content, { key }, f.args)
    content:SetHeight(math.max(h + 12, 80))
    local panel = { sf = sf, content = content }
    f.panels[key] = panel
    return panel
end

function FrameDesigner:Select(key)
    local f = self.frame
    if not f then return end
    for k, panel in pairs(f.panels) do
        if k ~= key then panel.sf:Hide() end
    end
    for k, b in pairs(f.buttons) do
        if b.SetActive then b:SetActive(k == key) end
    end
    local panel = panelFor(f, key)
    panel.sf:Show()
    self.selected = key
    CLN.ConfigSystem._RefreshVisibleControls(panel.content)
end

--- Re-read every visible control (after a style switch, a reset or a drag).
function FrameDesigner:RefreshControls()
    local f = self.frame
    if not f then return end
    local panel = self.selected and f.panels[self.selected]
    if panel then CLN.ConfigSystem._RefreshVisibleControls(panel.content) end
    f.titleBar.subtitle:SetText("Frame Designer · " .. styleLabel())
end

--- Beside the voiceover frame on the side with more room, the first time only
--- (after that it stays where the player put it).
local function placeBesideFrame(f)
    if f._placed then return end
    f._placed = true
    local frame = RF().DisplayFrame
    local cx = frame and frame:GetCenter()
    if not cx then return end
    cx = cx * (frame:GetEffectiveScale() / UIParent:GetEffectiveScale())
    f:ClearAllPoints()
    if cx > UIParent:GetWidth() / 2 then
        f:SetPoint("RIGHT", UIParent, "LEFT", math.max(WINDOW_W + 20, cx - 260), 0)
    else
        f:SetPoint("LEFT", UIParent, "LEFT", math.min(UIParent:GetWidth() - WINDOW_W - 20, cx + 260), 0)
    end
end

function FrameDesigner:Show()
    self.frame = self.frame or createFrame()
    RF():BeginPreview(PREVIEW_OWNER, { subtitle = true })
    placeBesideFrame(self.frame)
    self.frame:Show()
    self.frame:Raise()
    local mouse = ensurePortraitMouse()
    if mouse then mouse:Show() end
    self:Select(self.selected or "layout")
    self:RefreshControls()
end

function FrameDesigner:OnHide()
    if self.portraitMouse then self.portraitMouse:Hide() end
    RF():EndPreview(PREVIEW_OWNER)
end

function FrameDesigner:Hide()
    if self.frame then self.frame:Hide() end
end

function FrameDesigner:Toggle()
    if self.frame and self.frame:IsShown() then self:Hide() else self:Show() end
end
