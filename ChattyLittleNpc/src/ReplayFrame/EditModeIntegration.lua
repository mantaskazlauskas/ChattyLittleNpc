---@class ChattyLittleNpc
local CLN = _G.ChattyLittleNpc
---@class ReplayFrame
local ReplayFrame = CLN.ReplayFrame
local Integration = {}
ReplayFrame.EditModeIntegration = Integration
local hasAPI = (C_EditMode and type(C_EditMode.GetLayouts) == "function")
local EditMode -- resolved in Init()
local function clearBlizzardSelection()
    -- Do NOT call EditModeManagerFrame:ClearSelectedSystem() — it triggers
    -- protected calls (SetClampRectInsets on action bars) that cause taint.
    -- Instead, just hide the settings dialog if it's showing.
    if EditModeSystemSettingsDialog and EditModeSystemSettingsDialog.IsShown
       and EditModeSystemSettingsDialog:IsShown() then
        EditModeSystemSettingsDialog:Hide()
    end
end
local function logDebug(msg)
    CLN.Logger:debug(msg, false, CLN.Utils.LogCategories.ui)
end
local function logInfo(msg, chat)
    CLN.Logger:info(msg, chat or false, CLN.Utils.LogCategories.ui)
end
local function resolve()
    if not EditMode then EditMode = ReplayFrame.EditMode end
    return EditMode
end
local function getModules()
    local em = resolve()
    if not em then return nil end
    return em.Registry, em.Persistence, em.ImportExport, em.OverlayFactory
end
function Integration:GetActiveLayoutName()
    local _, Persistence = getModules()
    if not hasAPI or not Persistence then return nil end
    return Persistence:GetActiveLayoutName()
end
function Integration:ApplyLayout(name)
    local _, Persistence = getModules()
    if not hasAPI or not Persistence then return end
    Persistence:ApplyLayout(name)
end
function Integration:PersistCurrentToLayout()
    local _, Persistence = getModules()
    if not hasAPI or not Persistence then return end
    Persistence:PersistAll()
    Persistence:SyncToLegacyProfile()
end
function Integration:ShowBundleDialog()
    local _, _, ImportExport = getModules()
    if not hasAPI or not ImportExport then
        CLN:Print("Edit Mode API unavailable")
        return
    end
    if not self._bundleDialog then
        local frame = CreateFrame("Frame", "ChattyNpcBundleDialog", UIParent, "BasicFrameTemplateWithInset")
        frame:SetSize(560, 420)
        frame:SetPoint("CENTER")
        frame:Hide()
        local title = frame:CreateFontString(nil, "OVERLAY", "GameFontHighlightLarge")
        title:SetPoint("TOP", 0, -12)
        title:SetText("Chatty NPC Import / Export")
        local scroll = CreateFrame("ScrollFrame", nil, frame, "UIPanelScrollFrameTemplate")
        scroll:SetPoint("TOPLEFT", 16, -40)
        scroll:SetPoint("BOTTOMRIGHT", -32, 58)
        local editBox = CreateFrame("EditBox", nil, scroll)
        editBox:SetMultiLine(true)
        editBox:SetAutoFocus(false)
        editBox:SetFontObject(ChatFontNormal or GameFontHighlightSmall)
        editBox:SetWidth(500)
        editBox:SetText("")
        editBox:SetScript("OnEscapePressed", function() frame:Hide() end)
        editBox:SetScript("OnCursorChanged", function(_, _, y)
            local range = scroll:GetVerticalScrollRange() or 0
            if y < 0 then scroll:SetVerticalScroll(math.min(-y, range)) end
        end)
        scroll:SetScrollChild(editBox)
        local exportBtn = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
        exportBtn:SetSize(110, 24)
        exportBtn:SetPoint("BOTTOMLEFT", 16, 20)
        exportBtn:SetText("Export")
        exportBtn:SetScript("OnClick", function()
            local bundle, err = ImportExport:ExportBundle()
            if not bundle then
                CLN:Print("Export failed: " .. tostring(err))
                return
            end
            editBox:SetText(bundle)
            if editBox.HighlightText then editBox:HighlightText() end
            if editBox.SetFocus then editBox:SetFocus() end
            CLN:Print("Bundle exported to dialog")
        end)
        local importBtn = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
        importBtn:SetSize(110, 24)
        importBtn:SetPoint("LEFT", exportBtn, "RIGHT", 8, 0)
        importBtn:SetText("Import")
        importBtn:SetScript("OnClick", function()
            local ok, msg = ImportExport:ImportBundle(editBox:GetText() or "")
            CLN:Print((ok and "Import success: " or "Import failed: ") .. tostring(msg))
            if ok then Integration:UpdateLayoutBadge() end
        end)
        local closeBtn = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
        closeBtn:SetSize(110, 24)
        closeBtn:SetPoint("BOTTOMRIGHT", -16, 20)
        closeBtn:SetText("Close")
        closeBtn:SetScript("OnClick", function() frame:Hide() end)
        frame.editBox = editBox
        self._bundleDialog = frame
    end
    self._bundleDialog:Show()
    self._bundleDialog:Raise()
end
function Integration:ShowLayoutManager()
    CLN:Print("Layout Manager: coming soon")
end
function Integration:UpdateLayoutBadge()
    local Registry, _, _, OverlayFactory = getModules()
    if not hasAPI or not Registry or not OverlayFactory then return end
    Registry:ForEach(function(_, controller) OverlayFactory:RefreshVisuals(controller) end)
end
-- Sample queue rows and the preview model live in Preview.lua, shared with the
-- Frame Designer; Edit Mode is one preview owner.
function Integration:InjectSampleDataIfNeeded()
    if ReplayFrame._InjectPreviewSamples then ReplayFrame:_InjectPreviewSamples() end
end
function Integration:ShowOverlay()
    if not hasAPI then return end
    local Registry, _, _, OverlayFactory = getModules()
    if not Registry or not OverlayFactory then return end
    Registry:ForEach(function(_, controller) OverlayFactory:Show(controller) end)
    ReplayFrame:BeginPreview("editmode")
end
function Integration:HideOverlay()
    local Registry, _, _, OverlayFactory = getModules()
    if Registry and OverlayFactory then Registry:ForEach(function(_, controller) OverlayFactory:Hide(controller) end) end
    ReplayFrame:EndPreview("editmode")
end
Integration.overlay = {
    SetSelected = function(_, selected)
        if not EditMode or not EditMode.Registry then return end
        if selected then
            EditMode.Registry:Select("conversation", "panel")
        else
            EditMode.Registry:Select(nil, "panel")
        end
    end,
}
function Integration:Init()
    EditMode = ReplayFrame.EditMode
    if self._init or not hasAPI then return end
    local Registry, Persistence, ImportExport = getModules()
    if not Registry or not Persistence then return end

    -- Inject UI methods onto ImportExport so EditPanel.lua can find them
    if ImportExport then
        if not ImportExport.ShowBundleDialog then
            ImportExport.ShowBundleDialog = function() Integration:ShowBundleDialog() end
        end
        if not ImportExport.ShowLayoutManager then
            ImportExport.ShowLayoutManager = function() Integration:ShowLayoutManager() end
        end
    end

    local eventFrame = CreateFrame("Frame")
    eventFrame:RegisterEvent("EDIT_MODE_LAYOUTS_UPDATED")
    eventFrame:RegisterEvent("PLAYER_REGEN_ENABLED")
    eventFrame:SetScript("OnEvent", function(_, event)
        if event == "EDIT_MODE_LAYOUTS_UPDATED" then
            C_Timer.After(0.05, function()
                local name = Persistence:GetActiveLayoutName()
                if name then Persistence:ApplyLayout(name) end
                self:UpdateLayoutBadge()
                if ReplayFrame._editPanel and ReplayFrame._editPanel:IsShown() and ReplayFrame._editPanel.RefreshLayoutBadge then
                    ReplayFrame._editPanel:RefreshLayoutBadge()
                end
            end)
        elseif event == "PLAYER_REGEN_ENABLED" then
            Persistence:ApplyPendingLayout()
            if self._pendingPersist then self._pendingPersist = false; self:PersistCurrentToLayout() end
        end
    end)
    self._eventFrame = eventFrame
    if C_EditMode and C_EditMode.OnEditModeExit and hooksecurefunc and not self._exitHooked then
        hooksecurefunc(C_EditMode, "OnEditModeExit", function()
            ReplayFrame._blizzardEditMode = false
            self:HideOverlay()
            if ReplayFrame._editPanel and ReplayFrame._editPanel:IsShown() then ReplayFrame._editPanel:Hide() end
            if ReplayFrame.DisplayFrame then
                -- Another preview owner (Frame Designer) still needs the frame up
                if not ReplayFrame:IsPreviewActive() then ReplayFrame._forceShow = false end
                -- Back to the normal rules: the frame stays up and idle-fades.
                -- Hiding it here made it pop back in on the next queue/playback update.
                if not ReplayFrame._manualEdit then ReplayFrame:UpdateDisplayFrameState() end
            end
        end)
        self._exitHooked = true
    end
    if not self._buttonTicker then
        local elapsed = 0
        self._buttonTicker = C_Timer.NewTicker(0.25, function(ticker)
            elapsed = elapsed + 0.25
            if EditModeManagerFrame then
                if not self._buttonInjected then
                    local b = CreateFrame("Button", nil, EditModeManagerFrame, "UIPanelButtonTemplate")
                    b:SetSize(120, 20)
                    b:SetText("Chatty NPC")
                    if EditModeManagerFrame.RevertAllChangesButton then
                        b:SetPoint("TOPLEFT", EditModeManagerFrame.RevertAllChangesButton, "BOTTOMLEFT", 0, -6)
                    else
                        b:SetPoint("BOTTOMLEFT", EditModeManagerFrame, "BOTTOMLEFT", 16, 16)
                    end
                    b:SetScript("OnClick", function()
                        clearBlizzardSelection()
                        Registry:Select("conversation", "button")
                        if ReplayFrame.ShowEditPanel then ReplayFrame:ShowEditPanel() end
                        self:ShowOverlay()
                    end)
                    self._buttonInjected = true
                    logDebug("Injected Chatty NPC button into Edit Mode UI")
                end
                ticker:Cancel()
            elseif elapsed >= 5 then
                ticker:Cancel()
            end
        end)
    end
    if EditModeManagerFrame and hooksecurefunc and not self._enterHooked then
        hooksecurefunc(EditModeManagerFrame, "EnterEditMode", function()
            if InCombatLockdown and InCombatLockdown() then return end
            ReplayFrame._blizzardEditMode = true
            ReplayFrame._forceShow = true
            ReplayFrame.userHidden = false
            ReplayFrame:GetDisplayFrame()
            if ReplayFrame.DisplayFrame then ReplayFrame:_ShowImmediately() end
            self:ShowOverlay()
        end)
        self._enterHooked = true
    end
    if EditModeManagerFrame and EditModeManagerFrame.SelectSystem and hooksecurefunc and not self._selectHooked then
        hooksecurefunc(EditModeManagerFrame, "SelectSystem", function()
            if ReplayFrame._editPanel and ReplayFrame._editPanel:IsShown() then ReplayFrame._editPanel:Hide() end
        end)
        self._selectHooked = true
    end
    self._init = true
    logInfo("Edit Mode integration initialized")
end
function ReplayFrame:InitEditModeIntegration()
    local em = self.EditMode
    if em and em.Bootstrap then em.Bootstrap() end
    if self.EditModeIntegration then self.EditModeIntegration:Init() end
end
function ReplayFrame:PersistToActiveLayout()
    local Persistence = self.EditMode and self.EditMode.Persistence
    if not hasAPI or not Persistence then return end
    if InCombatLockdown and InCombatLockdown() then
        if self.EditModeIntegration then self.EditModeIntegration._pendingPersist = true end
        logDebug("Persist deferred (combat)")
        return
    end
    Persistence:PersistAll()
    Persistence:SyncToLegacyProfile()
end
function ReplayFrame:SetEditMode(enabled)
    self._editMode = not not enabled
    self:GetDisplayFrame()
    local frame = self.DisplayFrame
    if not frame then return end
    if self._editMode then
        if not self._manualEditHooks then
            self._manualEditHooks = { onDragStart = frame:GetScript("OnDragStart"), onDragStop = frame:GetScript("OnDragStop") }
        end
        frame:SetMovable(true)
        if frame.SetResizable then frame:SetResizable(true) end
        frame:RegisterForDrag("LeftButton")
        frame:SetScript("OnDragStart", function(f) if not self._isResizing then f:StartMoving() end end)
        frame:SetScript("OnDragStop", function(f) f:StopMovingOrSizing(); if self.SaveFramePosition then self:SaveFramePosition() end end)
        if self.ResizeGrip then self.ResizeGrip:Show() end
    else
        frame:StopMovingOrSizing()
        frame:RegisterForDrag()
        frame:SetMovable(false)
        if frame.SetResizable then frame:SetResizable(false) end
        if self._manualEditHooks then
            frame:SetScript("OnDragStart", self._manualEditHooks.onDragStart)
            frame:SetScript("OnDragStop", self._manualEditHooks.onDragStop)
        end
        if self.ResizeGrip then self.ResizeGrip:Hide() end
    end
end
function ReplayFrame:ShowForEdit()
    self._forceShow = true
    self.userHidden = false
    self:GetDisplayFrame()
    if self.DisplayFrame then self:_ShowImmediately() end
    self:SetEditMode(true)
end
function ReplayFrame:BeginManualEdit()
    self._manualEdit = true
    self._forceShow = true
    self.userHidden = false
    self:GetDisplayFrame()
    if self.DisplayFrame then self:_ShowImmediately() end
    self:SetEditMode(true)
end
function ReplayFrame:EndManualEdit()
    self._manualEdit = false
    self:SetEditMode(false)
    if self.SaveFramePosition then self:SaveFramePosition() end
    local blizActive = hasAPI and EditModeManagerFrame
        and EditModeManagerFrame.IsInEditMode and EditModeManagerFrame:IsInEditMode()
    if not blizActive then
        self._forceShow = false
        if self.DisplayFrame then self:UpdateDisplayFrameState() end
    end
end
C_Timer.After(2, function()
    if hasAPI and EditModeManagerFrame and EditModeManagerFrame:IsShown() then
        ReplayFrame._blizzardEditMode = true
        ReplayFrame._forceShow = true
        ReplayFrame.userHidden = false
        ReplayFrame:GetDisplayFrame()
        if ReplayFrame.DisplayFrame then ReplayFrame:_ShowImmediately() end
        Integration:ShowOverlay()
        local Registry = ReplayFrame.EditMode and ReplayFrame.EditMode.Registry
        if Registry then Registry:OnEnter() end
    end
end)

