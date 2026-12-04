-- Preview.lua - Shows the voiceover window with sample content while it is
-- being set up: Blizzard Edit Mode and the Frame Designer.
--
-- Callers name themselves (owner) so two of them can overlap: the window stays
-- in preview until the last owner ends it. Sample content only fills what is
-- empty: a real queue, a playing NPC or a showing subtitle is never replaced.

---@class ChattyLittleNpc
local CLN = _G.ChattyLittleNpc

---@class ReplayFrame
local ReplayFrame = CLN.ReplayFrame

local SAMPLES = {
    { isPlaying = true, label = "[Now Playing] Sample: The Fallen Watcher", tooltip = "Sample active narration" },
    { label = "Camp Torchlighting", tooltip = "Sample queued quest #1" },
    { label = "A Delicate Delivery", tooltip = "Sample queued quest #2" },
    { label = "Secrets in the Dust", tooltip = "Sample queued quest #3" },
    { label = "Tide of Shadows", tooltip = "Sample queued quest #4" },
}

local SAMPLE_SUBTITLE = "Sample subtitle: the words the NPC is saying right now appear here."

local function logDebug(msg)
    CLN.Logger:debug(msg, false, CLN.Utils.LogCategories.ui)
end

--- True while any owner keeps the window in preview.
function ReplayFrame:IsPreviewActive()
    return self._previewOwners ~= nil and next(self._previewOwners) ~= nil
end

--- Sample queue rows when the real queue is empty and nothing plays.
function ReplayFrame:_InjectPreviewSamples()
    if not self.SetQueueData then return end
    local realCount = (CLN.questsQueue and #CLN.questsQueue or 0)
    local playing = CLN.VoiceoverPlayer.currentlyPlaying
    if realCount > 0 or playing or self._previewSamples then return end
    self._previewSamples = SAMPLES
    self:SetQueueData(SAMPLES)
    if self.ApplyQueueTextScale then self:ApplyQueueTextScale() end
end

--- Show the portrait with a model when nothing is in it: the target when it is
--- an NPC (closest to what will play), else the player.
function ReplayFrame:_ShowPreviewModel()
    local container = self.ModelContainer
    if not container or container:IsShown() then return end
    self._previewModelContainer = true
    self._hasValidModel = true
    container:Show()
    local model = self.NpcModelFrame
    if model and not model:IsShown() then
        self._previewModel = true
        model:Show()
        local unit = (UnitExists and UnitExists("target") and not UnitIsPlayer("target")) and "target" or "player"
        pcall(function() if model.SetUnit then model:SetUnit(unit) end end)
    end
    if self.LayoutModelArea and self.DisplayFrame then self:LayoutModelArea(self.DisplayFrame) end
end

--- A sample subtitle when none is showing.
function ReplayFrame:_ShowPreviewSubtitle()
    local f = self.SubtitleFrame
    if not f or f:IsShown() then return end
    self._previewSubtitle = true
    if self._SetSubtitleText then self:_SetSubtitleText(SAMPLE_SUBTITLE) end
    f:SetAlpha(1)
    f:Show()
    if self._SetSubtitleSpace then self:_SetSubtitleSpace(true) end
end

function ReplayFrame:_ClearPreviewContent()
    if self._previewModel and self.NpcModelFrame then
        self.NpcModelFrame:Hide()
        self._previewModel = nil
    end
    if self._previewModelContainer and self.ModelContainer then
        self._hasValidModel = false
        self.ModelContainer:Hide()
        self._previewModelContainer = nil
    end
    if self._previewSubtitle then
        self._previewSubtitle = nil
        -- Only while it still shows the sample: a real line (or a text
        -- continuation, which runs without currentlyPlaying) may have taken over
        local text = self.SubtitleText and self.SubtitleText:GetText()
        if text == SAMPLE_SUBTITLE and self.HideSubtitle then self:HideSubtitle() end
    end
    if self._previewSamples then
        self._previewSamples = nil
        if self.SetQueueData and self.BuildQueueEntries then self:SetQueueData(self:BuildQueueEntries()) end
        if self.ApplyQueueTextScale then self:ApplyQueueTextScale() end
        logDebug("Cleared preview sample queue entries")
    end
end

--- Put the window in preview for `owner`: shown, not fading, with sample
--- content where it is empty.
---@param owner string e.g. "editmode", "designer"
---@param opts table|nil { subtitle = true } also shows a sample subtitle
function ReplayFrame:BeginPreview(owner, opts)
    self._previewOwners = self._previewOwners or {}
    self._previewOwners[owner] = true
    self._forceShow = true
    self.userHidden = false
    self:GetDisplayFrame()
    if self.DisplayFrame and self._ShowImmediately then self:_ShowImmediately() end
    self:_InjectPreviewSamples()
    self:_ShowPreviewModel()
    if opts and opts.subtitle then self:_ShowPreviewSubtitle() end
end

--- End `owner`'s preview. The window goes back to its normal show/fade rules
--- once no owner and no edit mode needs it any more.
function ReplayFrame:EndPreview(owner)
    if not (self._previewOwners and self._previewOwners[owner]) then return end
    self._previewOwners[owner] = nil
    if self:IsPreviewActive() then return end
    self:_ClearPreviewContent()
    if not (self._editMode or self._blizzardEditMode or self._manualEdit) then
        self._forceShow = false
        if self.DisplayFrame and self.UpdateDisplayFrameState then self:UpdateDisplayFrameState() end
    end
end
