-- Options/Customize.lua - Look of the voiceover frame: the style picker and
-- the button that opens the Frame Designer (ChattyLittleNpc_Tools), where
-- colours, gradients, corners, borders and the model are set with a live
-- preview. Shown on the settings window's Customize tab together with Frame
-- Layout (position, size, portrait placement). ReplayFrame/FrameStyles.lua
-- owns how a style's overrides are stored and applied.

---@class ChattyLittleNpc
local CLN = _G.ChattyLittleNpc
local sections = CLN.OptionsDefinition.args

local function RF() return CLN.ReplayFrame end

local args = {
    frameStyle = {
        order = 1,
        type = 'select',
        width = 'double',
        name = 'Frame Style',
        desc = 'Look of the conversation frame and the NPC portrait.\n\n• Minimal — frameless, like the objectives tracker\n• Panel — dark panel with a framed portrait and nameplate\n• Cinematic — head-and-shoulders portrait with a large name\n\nEverything you set in the Frame Designer is saved separately for each style.',
        values = function() return (RF():GetFrameStyleChoices()) end,
        sorting = { 'minimal', 'panel', 'cinematic' },
        get = function() return CLN.db.profile.frameStyle or 'minimal' end,
        set = function(_, value) RF():SetFrameStyleKey(value) end,
    },
    openDesigner = {
        order = 2,
        type = 'execute',
        name = 'Open Frame Designer',
        desc = 'Design the voiceover frame with a live preview: colours and opacity, gradients, rounded corners, border thickness and sides for the window, portrait and subtitles, text and row colours, where the portrait sits, and how the NPC model is placed and zoomed.\n\nNeeds the Chatty Little NPC - Tools addon to be enabled.',
        func = function() CLN.Tools:Toggle("frameDesigner") end,
    },
}

sections.FrameAppearance = {
    order = 25,
    type = 'group',
    name = 'Appearance',
    desc = 'Style of the voiceover frame (the NPC portrait and playback queue). Colours and shapes are in the Frame Designer.',
    inline = true,
    args = args,
}
