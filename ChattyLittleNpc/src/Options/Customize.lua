-- Options/Customize.lua - Look of the voiceover frame: style and colours.
-- Shown on the settings window's Customize tab together with Frame Layout
-- (position, size, portrait placement). The colours are overrides on top of
-- the chosen frame style; ReplayFrame/FrameStyles.lua owns how they are
-- stored and applied, this file only builds the controls.

---@class ChattyLittleNpc
local CLN = _G.ChattyLittleNpc
local sections = CLN.OptionsDefinition.args

local function RF() return CLN.ReplayFrame end

local function styleLabel()
    local s = RF().FrameStyles and RF().FrameStyles[CLN.db.profile.frameStyle or "minimal"]
    return s and s.label or "Minimal"
end

local args = {
    frameStyle = {
        order = 1,
        type = 'select',
        width = 'double',
        name = 'Frame Style',
        desc = 'Look of the conversation frame and the NPC portrait.\n\n• Minimal — frameless, like the objectives tracker\n• Panel — dark panel with a framed portrait and nameplate\n• Cinematic — head-and-shoulders portrait with a large name\n\nColours below are saved separately for each style.',
        values = function() return (RF():GetFrameStyleChoices()) end,
        sorting = { 'minimal', 'panel', 'cinematic' },
        get = function() return CLN.db.profile.frameStyle or 'minimal' end,
        set = function(_, value) RF():SetFrameStyleKey(value) end,
    },
    openDesigner = {
        order = 2,
        type = 'execute',
        name = 'Open Frame Designer',
        desc = 'Design the voiceover frame with a live preview: colours, gradients, border thickness and sides for the window, portrait and subtitles, where the portrait sits, and how the NPC model is placed and zoomed.',
        func = function() CLN.Tools:Toggle("frameDesigner") end,
    },
    colorsHeader = {
        order = 10,
        type = 'header',
        name = function() return 'Colours — ' .. styleLabel() end,
    },
    colorsNote = {
        order = 11,
        type = 'description',
        name = function()
            return 'Click a swatch to pick a colour and opacity. These apply to the '
                .. styleLabel() .. ' style only; Reset returns one colour to the style\'s own.'
        end,
    },
    resetAllColors = {
        order = 100,
        type = 'execute',
        name = 'Reset All Colours',
        desc = 'Return every colour of the current frame style to its default.',
        func = function()
            RF():ResetFrameStyleColors()
            if CLN.SettingsWindow then CLN.SettingsWindow:Refresh() end
        end,
    },
}

-- One swatch per recolourable style field. FrameStyles lists them, so a new
-- colour field only has to be added there.
for i, entry in ipairs(RF().FrameStyleColorKeys or {}) do
    local key = entry.key
    args['color_' .. key] = {
        order = 20 + i,
        type = 'color',
        hasAlpha = true,
        name = entry.label,
        desc = entry.desc,
        get = function() return RF():GetFrameStyleColor(key) end,
        set = function(_, r, g, b, a) RF():SetFrameStyleColor(key, r, g, b, a) end,
        reset = function() RF():SetFrameStyleColor(key, nil) end,
        isDefault = function() return RF():IsFrameStyleColorDefault(key) end,
    }
end

sections.FrameAppearance = {
    order = 25,
    type = 'group',
    name = 'Appearance',
    desc = 'Style, colours and opacity of the voiceover frame (the NPC portrait and playback queue).',
    inline = true,
    args = args,
}
