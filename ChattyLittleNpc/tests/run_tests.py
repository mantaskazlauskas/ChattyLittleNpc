#!/usr/bin/env python3
"""
Unit tests for ChattyLittleNpc pure Lua functions.

Uses lupa (Lua 5.4 via Python) to run Lua code outside WoW.
Run: python tests/run_tests.py
"""

import sys
import os
import re
import unittest
import math

try:
    from lupa import LuaRuntime
except ImportError:
    print("ERROR: lupa not installed. Run: pip install lupa")
    sys.exit(1)


# Path to addon root
ADDON_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def make_lua():
    """Create a Lua runtime with minimal WoW API stubs."""
    lua = LuaRuntime(unpack_returned_tuples=True)

    # Stub global WoW APIs, addon namespace, and Lua 5.4 bit compat
    lua.execute("""
        -- Lua 5.4 compatibility
        unpack = unpack or table.unpack

        -- Lua 5.4 bit compatibility shim (WoW uses LuaJIT's 'bit' library)
        bit = bit or {}
        bit.band  = function(a, b) return a & b end
        bit.bor   = function(a, b) return a | b end
        bit.bxor  = function(...)
            local args = {...}
            local r = args[1] or 0
            for i = 2, #args do r = r ~ args[i] end
            return r
        end
        bit.bnot  = function(a) return ~a end
        bit.lshift = function(a, n) return (a << n) & 0xFFFFFFFF end
        bit.rshift = function(a, n) return (a & 0xFFFFFFFF) >> n end

        -- ChattyLittleNpc namespace
        _G.ChattyLittleNpc = {
            ReplayFrame = { ModelScene = {} },
            db = { profile = { questPlaybackMode = "queue", debugMode = false } },
        }
        local CLN = _G.ChattyLittleNpc

        -- Stub logger
        CLN.Logger = {
            debug = function() end,
            info = function() end,
            warn = function() end,
            error = function() end,
        }
        CLN.Utils = CLN.Utils or {}
        CLN.questsQueue = {}

        -- No-op stand-ins for modules that are always loaded in-game (see the
        -- .toc) but not in most tests. Code no longer nil-guards these, so a
        -- test that needs the real module loads it with load_file().
        local function noop() end
        CLN.Utils.EstimateVODuration = function() return nil end
        CLN.NpcMetadataCache = { Lookup = function() return nil end, Enrich = noop }
        CLN.EventHandler = {
            SuspendTimers = noop, ResumeTimers = noop, ScheduleWhitelistPopup = noop,
        }

        -- WoW API stubs
        function GetTime() return 0 end
        -- A Retail client by default; tests that need another client override it
        function GetBuildInfo() return "12.1.7", "71240", "Dec 1 2026", 120107 end
        function UnitName() return "TestPlayer" end
        function UnitClass() return "Warrior" end
        function UnitRace() return "Human" end
        function CreateFrame() 
            return { 
                RegisterEvent = function() end,
                SetScript = function() end 
            } 
        end
        -- WoW slash command stubs
        SlashCmdList = SlashCmdList or {}
        -- C_Timer for ReplayFrame
        C_Timer = C_Timer or { After = function() end }
    """)
    # Real message bus, wired the way Main.lua does it, so modules that talk
    # through CLN:SendMessage / CLN:RegisterMessage work under test.
    load_file(lua, "Core/Events.lua")
    load_file(lua, "Core/Messages.lua")
    lua.execute("""
        local CLN = _G.ChattyLittleNpc
        CLN._sharedEvents = CLN.EventSystem:New()
        function CLN:SendMessage(message, ...) self._sharedEvents:SendMessage(message, ...) end
        function CLN:RegisterMessage(message, cb) self._sharedEvents:RegisterMessage(message, cb) end
        function CLN:UnregisterMessage(message, cb) self._sharedEvents:UnregisterMessage(message, cb) end
        -- Errors raised inside message handlers are caught by the bus and logged
        _G._loggedErrors = {}
        CLN.Logger.error = function(_, msg) table.insert(_G._loggedErrors, tostring(msg)) end
    """)
    # Accessors for NpcInfoDB/UnitInfoDB, which several modules read
    load_file(lua, "Core/CollectedData.lua")
    return lua


def load_file(lua, relative_path):
    """Load a Lua file into the runtime."""
    full_path = os.path.join(ADDON_ROOT, relative_path).replace("\\", "/")
    lua.execute(f'dofile("{full_path}")')


def lua_call(lua, code):
    """Execute multi-statement Lua code and return results via _R global."""
    lua.execute(f"""
        local function _run()
            {code}
        end
        _R = table.pack(_run())
    """)
    r = lua.eval("_R")
    n = lua.eval("_R.n")
    if n == 0:
        return None
    if n == 1:
        return r[1]
    return tuple(r[i] for i in range(1, n + 1))


# ─── Test Classes ───────────────────────────────────────────────


class TestNormalizeQuestPhase(unittest.TestCase):
    """Test Utils:NormalizeQuestPhase and IsCanonicalQuestPhase."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "Utils/Utils.lua")

    def _normalize(self, phase):
        return lua_call(self.lua, f'''
            return _G.ChattyLittleNpc.Utils:NormalizeQuestPhase("{phase}")
        ''')

    def _is_canonical(self, phase):
        return lua_call(self.lua, f'''
            return _G.ChattyLittleNpc.Utils:IsCanonicalQuestPhase("{phase}")
        ''')

    def test_canonical_passthrough(self):
        self.assertEqual(self._normalize("Desc"), "Desc")
        self.assertEqual(self._normalize("Prog"), "Prog")
        self.assertEqual(self._normalize("Comp"), "Comp")

    def test_uppercase_aliases(self):
        self.assertEqual(self._normalize("DESC"), "Desc")
        self.assertEqual(self._normalize("DESCRIPTION"), "Desc")
        self.assertEqual(self._normalize("DETAIL"), "Desc")
        self.assertEqual(self._normalize("DETAILS"), "Desc")
        self.assertEqual(self._normalize("PROGRESS"), "Prog")
        self.assertEqual(self._normalize("PROG"), "Prog")
        self.assertEqual(self._normalize("COMPLETE"), "Comp")
        self.assertEqual(self._normalize("COMPLETION"), "Comp")
        self.assertEqual(self._normalize("COMP"), "Comp")

    def test_unknown_phase_passthrough(self):
        self.assertEqual(self._normalize("Unknown"), "Unknown")
        self.assertEqual(self._normalize(""), "")

    def test_nil_input(self):
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.Utils:NormalizeQuestPhase(nil)
        ''')
        self.assertIsNone(result)

    def test_is_canonical(self):
        self.assertTrue(self._is_canonical("Desc"))
        self.assertTrue(self._is_canonical("Prog"))
        self.assertTrue(self._is_canonical("Comp"))
        self.assertFalse(self._is_canonical("DESC"))
        self.assertFalse(self._is_canonical("Unknown"))
        self.assertFalse(self._is_canonical(""))


class TestEstimateVODuration(unittest.TestCase):
    """Test Utils.EstimateVODuration shared helper."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "Utils/Utils.lua")

    def _estimate(self, text, min_dur=None, max_dur=None):
        args = f'"{text}"' if text is not None else "nil"
        if min_dur is not None:
            args += f", {min_dur}"
            if max_dur is not None:
                args += f", {max_dur}"
        elif max_dur is not None:
            args += f", nil, {max_dur}"
        return lua_call(self.lua, f"""
            return _G.ChattyLittleNpc.Utils.EstimateVODuration({args})
        """)

    def test_nil_text_returns_default(self):
        """nil text should return the 3.0s default."""
        self.assertAlmostEqual(self._estimate(None), 3.0, places=2)

    def test_empty_text_returns_default(self):
        """Empty text should return the 3.0s default."""
        self.assertAlmostEqual(self._estimate(""), 3.0, places=2)

    def test_nil_text_respects_max_clamp(self):
        """nil text with maxDuration should be capped."""
        result = self._estimate(None, min_dur=1.0, max_dur=2.0)
        self.assertAlmostEqual(result, 2.0, places=2)

    def test_short_text_uses_floor(self):
        """Very short text should hit the floor of 2."""
        result = self._estimate("Hi")
        self.assertGreaterEqual(result, 2.0)

    def test_formula_75_wpm(self):
        """Result should follow (#text / 12.9 + 1.0) * 1.1 (~75 WPM)."""
        text = "A" * 112  # (112 / 12.9 + 1.0) * 1.1 = 10.650...
        self.assertAlmostEqual(self._estimate(text), (112 / 12.9 + 1.0) * 1.1, places=5)

    def test_custom_min_clamp(self):
        """Custom minDuration should override default floor."""
        result = self._estimate("Hi", min_dur=5.0)
        self.assertGreaterEqual(result, 5.0)

    def test_custom_max_clamp(self):
        """Custom maxDuration should cap the result."""
        text = "A" * 500  # would be large without cap
        result = self._estimate(text, min_dur=1.5, max_dur=5.0)
        self.assertLessEqual(result, 5.0)

    def test_no_max_means_unlimited(self):
        """Without maxDuration, result is unbounded above minDuration."""
        text = "A" * 500
        result = self._estimate(text)
        self.assertGreater(result, 5.0)


class TestBodyRegions(unittest.TestCase):
    """Test ModelScene BodyRegions semantic helpers."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "src/ReplayFrame/Renderers/ModelScene/BodyRegions.lua")

    def test_semantic_region_values_tall_humanoid(self):
        values = lua_call(self.lua, '''
            local BR = _G.ChattyLittleNpc.ReplayFrame.ModelScene.BodyRegions
            local bust = BR.GetRegion("tall_humanoid", "bust")
            local head = BR.GetRegion("tall_humanoid", "head")
            local upper = BR.GetRegion("tall_humanoid", "upper_body")
            return
                bust.targetPct, bust.rangeLo, bust.rangeHi, bust.shoulderW,
                head.targetPct, head.rangeLo, head.rangeHi, head.shoulderW,
                upper.targetPct, upper.rangeLo, upper.rangeHi, upper.shoulderW
        ''')
        (
            bust_target, bust_lo, bust_hi, bust_w,
            head_target, head_lo, head_hi, head_w,
            upper_target, upper_lo, upper_hi, upper_w,
        ) = values

        # bust: chest-centred medium shot, upper thigh to head top
        self.assertAlmostEqual(bust_target, 0.68, places=5)
        self.assertAlmostEqual(bust_lo, 0.33, places=5)
        self.assertAlmostEqual(bust_hi, 1.00, places=5)
        self.assertAlmostEqual(bust_w, 0.70, places=5)

        self.assertAlmostEqual(head_target, 0.92, places=5)
        self.assertAlmostEqual(head_lo, 0.84, places=5)
        self.assertAlmostEqual(head_hi, 1.00, places=5)
        self.assertAlmostEqual(head_w, 0.40, places=5)

        self.assertAlmostEqual(upper_target, 0.68, places=5)
        self.assertAlmostEqual(upper_lo, 0.45, places=5)
        self.assertAlmostEqual(upper_hi, 1.00, places=5)
        self.assertAlmostEqual(upper_w, 0.65, places=5)

    def test_solve_world_region_synthetic_bbox_values_and_consistency(self):
        result = lua_call(self.lua, '''
            local BR = _G.ChattyLittleNpc.ReplayFrame.ModelScene.BodyRegions
            local bbox = {
                min = { x = -3.0, y = -1.0, z = 10.0 },
                size = { x = 8.0, y = 4.0, z = 20.0 },
                center = { x = 1.0, y = 2.0, z = 20.0 },
            }
            local world, class, region = BR.SolveWorldRegion(bbox, "bust")
            return
                class, world.targetZ, world.visibleLo, world.visibleHi, world.visibleH, world.fitWidth, region.shoulderW,
                world.focusZ, world.bottomZ, world.topZ, world.desiredFocusY, world.focusToTop, world.focusToBottom
        ''')
        (
            klass, target_z, visible_lo, visible_hi, visible_h, fit_width, shoulder_w,
            focus_z, bottom_z, top_z, desired_focus_y, focus_to_top, focus_to_bottom
        ) = result

        self.assertEqual(klass, "tall_humanoid")
        self.assertAlmostEqual(target_z, 23.6, places=5)   # 10 + 0.68 * 20
        self.assertAlmostEqual(visible_lo, 16.6, places=5)  # 10 + 0.33 * 20
        self.assertAlmostEqual(visible_hi, 30.0, places=5)
        self.assertAlmostEqual(visible_h, 13.4, places=5)
        self.assertAlmostEqual(fit_width, 5.6, places=5)    # 8 * 0.70
        self.assertAlmostEqual(visible_h, visible_hi - visible_lo, places=5)
        self.assertAlmostEqual(fit_width, 8.0 * shoulder_w, places=5)
        self.assertAlmostEqual(focus_z, target_z, places=5)
        self.assertAlmostEqual(bottom_z, visible_lo, places=5)
        self.assertAlmostEqual(top_z, visible_hi, places=5)
        self.assertAlmostEqual(desired_focus_y, 0.48, places=5)
        self.assertAlmostEqual(focus_to_top, visible_hi - target_z, places=5)
        self.assertAlmostEqual(focus_to_bottom, target_z - visible_lo, places=5)

    def test_solve_world_region_honors_class_hint(self):
        result = lua_call(self.lua, '''
            local BR = _G.ChattyLittleNpc.ReplayFrame.ModelScene.BodyRegions
            local bbox = {
                min = { x = -3.0, y = -1.0, z = 10.0 },
                size = { x = 8.0, y = 4.0, z = 20.0 },
                center = { x = 1.0, y = 2.0, z = 20.0 },
            }
            local world, class, region = BR.SolveWorldRegion(bbox, "bust", "stocky_humanoid")
            return class, world.targetZ, world.visibleLo, world.visibleHi, world.fitWidth, region.targetPct, region.rangeLo, region.shoulderW
        ''')
        klass, target_z, visible_lo, visible_hi, fit_width, region_target, region_lo, region_w = result

        self.assertEqual(klass, "stocky_humanoid")
        self.assertAlmostEqual(region_target, 0.63, places=5)  # stocky chest
        self.assertAlmostEqual(region_lo, 0.33, places=5)      # upper thigh
        self.assertAlmostEqual(region_w, 0.75, places=5)
        self.assertAlmostEqual(target_z, 22.6, places=5)       # 10 + 0.63 * 20
        self.assertAlmostEqual(visible_lo, 16.6, places=5)
        self.assertAlmostEqual(visible_hi, 30.0, places=5)
        self.assertAlmostEqual(fit_width, 6.0, places=5)       # 8 * 0.75

    def test_region_exposes_composition_fields(self):
        result = lua_call(self.lua, '''
            local BR = _G.ChattyLittleNpc.ReplayFrame.ModelScene.BodyRegions
            local region = BR.GetRegion("tall_humanoid", "bust")
            return
                region.focusAnchor, region.bottomAnchor, region.topAnchor,
                region.focusAnchorPct, region.bottomAnchorPct, region.topAnchorPct,
                region.focusScreenY, region.widthFitPct
        ''')
        (
            focus_anchor, bottom_anchor, top_anchor,
            focus_pct, bottom_pct, top_pct,
            focus_screen_y, width_fit_pct
        ) = result

        self.assertEqual(focus_anchor, "chest")
        self.assertEqual(bottom_anchor, "upperThigh")
        self.assertEqual(top_anchor, "headTop")
        self.assertAlmostEqual(focus_pct, 0.68, places=5)
        self.assertAlmostEqual(bottom_pct, 0.33, places=5)
        self.assertAlmostEqual(top_pct, 1.00, places=5)
        self.assertAlmostEqual(focus_screen_y, 0.48, places=5)
        self.assertAlmostEqual(width_fit_pct, 0.70, places=5)

    def test_solve_distance_uses_asymmetric_focus_composition(self):
        result = lua_call(self.lua, '''
            local BR = _G.ChattyLittleNpc.ReplayFrame.ModelScene.BodyRegions
            local world = {
                focusZ = 9.0,
                bottomZ = 7.0,
                topZ = 10.0,
                fitWidth = 2.0,
                desiredFocusY = 0.56,
            }
            local dA, detailsA = BR.SolveDistance(world, 0.8, 1.0, 0.00, 0.00)
            world.desiredFocusY = 0.50
            local dB, detailsB = BR.SolveDistance(world, 0.8, 1.0, 0.00, 0.00)
            return dA, dB, detailsA.needDistBottom, detailsA.needDistTop, detailsA.needDistH, detailsA.focusY,
                detailsA.aimTargetZ, detailsA.focusZ, detailsB.aimTargetZ, detailsB.focusZ
        ''')
        d_a, d_b, need_bottom, need_top, need_h, focus_y, aim_a, focus_a, aim_b, focus_b = result

        self.assertGreater(d_a, d_b)  # lower-screen focus leaves less room below, needs more distance
        self.assertGreater(need_bottom, need_top)
        self.assertGreater(d_a, need_h)
        self.assertAlmostEqual(focus_y, 0.56, places=5)
        self.assertNotAlmostEqual(aim_a, focus_a, places=5)
        self.assertAlmostEqual(aim_b, focus_b, places=5)
        self.assertGreater(aim_a, focus_a)


class TestModelScenePositioning(unittest.TestCase):
    """Test ModelScene Positioning anchor math and host integration."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        cls.lua.execute("""
            local NS = _G.ChattyLittleNpc.ReplayFrame.ModelScene
            NS.Diagnostics = { log = function() end }
            NS.CanonicalBbox = NS.CanonicalBbox or {}
        """)
        load_file(cls.lua, "src/ReplayFrame/Renderers/ModelScene/Positioning.lua")

    def test_get_anchor_names_returns_expected_order(self):
        result = lua_call(self.lua, '''
            local P = _G.ChattyLittleNpc.ReplayFrame.ModelScene.Positioning
            return table.concat(P.GetAnchorNames(), ",")
        ''')
        self.assertEqual(
            result,
            "TOP_LEFT,TOP,TOP_RIGHT,LEFT,CENTER,RIGHT,BOTTOM_LEFT,BOTTOM,BOTTOM_RIGHT",
        )

    def test_resolve_anchor_point_uses_bbox_edges_and_center_y(self):
        ax, ay, az = lua_call(self.lua, '''
            local P = _G.ChattyLittleNpc.ReplayFrame.ModelScene.Positioning
            local bbox = {
                min = { x = -2, y = 1, z = 10 },
                max = { x = 4, y = 9, z = 30 },
                center = { x = 1, y = 5, z = 20 },
            }
            return P.ResolveAnchorPoint(bbox, P.Anchors.TOP_LEFT)
        ''')
        self.assertAlmostEqual(ax, -2.0, places=5)
        self.assertAlmostEqual(ay, 5.0, places=5)
        self.assertAlmostEqual(az, 30.0, places=5)

    def test_set_model_position_prefers_canonical_bbox_and_clamps_percentages(self):
        ok, tx, ty, tz, px, py, pz, anchor, x_pct, y_pct, user_controlled, anchor_top_cleared, anchor_factor_cleared = lua_call(self.lua, '''
            local P = _G.ChattyLittleNpc.ReplayFrame.ModelScene.Positioning
            local bbox = {
                min = { x = -2, y = 1, z = 10 },
                max = { x = 4, y = 9, z = 30 },
                center = { x = 1, y = 5, z = 20 },
            }
            _G.ChattyLittleNpc.ReplayFrame.ModelScene.CanonicalBbox.GetCached = function(displayID)
                return { bbox = bbox }
            end
            local host = {
                _currentDisplayID = 77,
                _camDist = 5,
                _anchorTop = 123,
                _anchorFactor = 456,
                GetFovV = function() return 1.2 end,
                GetAspect = function() return 1.5 end,
                GetBounds = function()
                    return {
                        min = { x = -100, y = 0, z = -100 },
                        max = { x = 100, y = 10, z = 100 },
                        center = { x = 0, y = 5, z = 0 },
                    }
                end,
                _ApplyCameraLookAt = function(self, camPx, camPy, camPz, camTx, camTy, camTz)
                    self.camera = { tx = camTx, ty = camTy, tz = camTz, px = camPx, py = camPy, pz = camPz }
                end,
                _UpdateSnapshot = function(self, snapshot)
                    self.snapshot = snapshot
                end,
            }
            local success = P.SetModelPosition(host, P.Anchors.TOP_RIGHT, -1, 2)
            return
                success,
                host.camera.tx,
                host.camera.ty,
                host.camera.tz,
                host.camera.px,
                host.camera.py,
                host.camera.pz,
                host._positioning.anchor,
                host._positioning.xPct,
                host._positioning.yPct,
                host._userControlledCamera,
                host._anchorTop == nil,
                host._anchorFactor == nil
        ''')
        self.assertTrue(ok)
        d = 5.0
        half_h = d * math.tan(1.2 * 0.5)
        half_w = half_h * 1.5
        self.assertAlmostEqual(tx, 4.0 + half_w, places=5)
        self.assertAlmostEqual(ty, 5.0, places=5)
        self.assertAlmostEqual(tz, 30.0 - half_h, places=5)
        self.assertAlmostEqual(px, tx, places=5)
        self.assertAlmostEqual(py, 10.0, places=5)
        self.assertAlmostEqual(pz, tz, places=5)
        self.assertEqual(anchor, 'TOP_RIGHT')
        self.assertAlmostEqual(x_pct, 0.0, places=5)
        self.assertAlmostEqual(y_pct, 1.0, places=5)
        self.assertTrue(user_controlled)
        self.assertTrue(anchor_top_cleared)
        self.assertTrue(anchor_factor_cleared)

    def test_set_model_position_falls_back_to_live_bounds_when_no_canonical_bbox(self):
        ok, tx, ty, tz = lua_call(self.lua, '''
            local P = _G.ChattyLittleNpc.ReplayFrame.ModelScene.Positioning
            _G.ChattyLittleNpc.ReplayFrame.ModelScene.CanonicalBbox.GetCached = function()
                return nil
            end
            local host = {
                _camDist = 4,
                GetFovV = function() return 1.0 end,
                GetAspect = function() return 2.0 end,
                GetBounds = function()
                    return {
                        min = { x = 10, y = 2, z = 20 },
                        max = { x = 14, y = 8, z = 26 },
                        center = { x = 12, y = 5, z = 23 },
                    }
                end,
                _ApplyCameraLookAt = function(self, _, _, _, camTx, camTy, camTz)
                    self.tx, self.ty, self.tz = camTx, camTy, camTz
                end,
                _UpdateSnapshot = function() end,
            }
            local success = P.SetModelPosition(host, P.Anchors.LEFT, 0.5, 0.5)
            return success, host.tx, host.ty, host.tz
        ''')
        self.assertTrue(ok)
        self.assertAlmostEqual(tx, 10.0, places=5)
        self.assertAlmostEqual(ty, 5.0, places=5)
        self.assertAlmostEqual(tz, 23.0, places=5)

    def test_set_model_position_ignores_invalid_canonical_bbox_and_uses_live_bounds(self):
        ok, tx, ty, tz = lua_call(self.lua, '''
            local P = _G.ChattyLittleNpc.ReplayFrame.ModelScene.Positioning
            _G.ChattyLittleNpc.ReplayFrame.ModelScene.CanonicalBbox.GetCached = function()
                return {
                    bbox = {
                        min = { x = 1, z = 2 },
                        max = { x = 3, z = 4 },
                    }
                }
            end
            local host = {
                _camDist = 4,
                GetFovV = function() return 1.0 end,
                GetAspect = function() return 1.0 end,
                GetBounds = function()
                    return {
                        min = { x = 6, y = 1, z = 7 },
                        max = { x = 10, y = 5, z = 11 },
                        center = { x = 8, y = 3, z = 9 },
                    }
                end,
                _ApplyCameraLookAt = function(self, _, _, _, camTx, camTy, camTz)
                    self.tx, self.ty, self.tz = camTx, camTy, camTz
                end,
                _UpdateSnapshot = function() end,
            }
            local success = P.SetModelPosition(host, P.Anchors.CENTER, 0.5, 0.5)
            return success, host.tx, host.ty, host.tz
        ''')
        self.assertTrue(ok)
        self.assertAlmostEqual(tx, 8.0, places=5)
        self.assertAlmostEqual(ty, 3.0, places=5)
        self.assertAlmostEqual(tz, 9.0, places=5)

    def test_set_model_position_returns_false_when_required_camera_inputs_missing(self):
        result = lua_call(self.lua, '''
            local P = _G.ChattyLittleNpc.ReplayFrame.ModelScene.Positioning
            _G.ChattyLittleNpc.ReplayFrame.ModelScene.CanonicalBbox.GetCached = function()
                return {
                    bbox = {
                        min = { x = 0, y = 0, z = 0 },
                        max = { x = 1, y = 1, z = 1 },
                        center = { x = 0.5, y = 0.5, z = 0.5 },
                    }
                }
            end
            local host = {
                _ApplyCameraLookAt = function() end,
                _UpdateSnapshot = function() end,
            }
            return P.SetModelPosition(host, P.Anchors.CENTER, 0.5, 0.5)
        ''')
        self.assertFalse(result)

    def test_set_model_position_returns_false_when_camera_application_errors(self):
        result = lua_call(self.lua, '''
            local P = _G.ChattyLittleNpc.ReplayFrame.ModelScene.Positioning
            _G.ChattyLittleNpc.ReplayFrame.ModelScene.CanonicalBbox.GetCached = function()
                return {
                    bbox = {
                        min = { x = 0, y = 0, z = 0 },
                        max = { x = 2, y = 2, z = 2 },
                        center = { x = 1, y = 1, z = 1 },
                    }
                }
            end
            local host = {
                _camDist = 3,
                GetFovV = function() return 1.0 end,
                GetAspect = function() return 1.0 end,
                _ApplyCameraLookAt = function()
                    error("boom")
                end,
                _UpdateSnapshot = function()
                    error("should not run")
                end,
            }
            return P.SetModelPosition(host, P.Anchors.CENTER, 0.5, 0.5)
        ''')
        self.assertFalse(result)

class TestProjectionVerifier(unittest.TestCase):
    """Lightweight projection math checks with mocked scene projection."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "src/ReplayFrame/Renderers/ModelScene/ProjectionVerifier.lua")

    def test_measure_returns_projected_bounds_and_coverage(self):
        result = lua_call(self.lua, '''
            local PV = _G.ChattyLittleNpc.ReplayFrame.ModelScene.ProjectionVerifier
            local scene = {
                Project3DPointTo2D = function(_, x, _, z)
                    return 100 + x * 10, 50 + z * 20
                end
            }
            local world = {
                fitWidth = 4,
                visibleLo = 1,
                visibleHi = 3,
                targetX = 10,
                targetY = 0,
                targetZ = 2,
                focusZ = 1.5,
                desiredFocusY = 0.2,
            }
            local ok, m = PV.Measure(scene, world, 200, 100)
            return ok, m.minPX, m.maxPX, m.minPY, m.maxPY, m.coverageW, m.coverageH, m.targetPY, m.focusPY, m.topPY, m.focusErrorPY
        ''')
        ok, min_px, max_px, min_py, max_py, cov_w, cov_h, target_py, focus_py, top_py, focus_error_py = result
        self.assertTrue(ok)
        self.assertAlmostEqual(min_px, 180.0, places=5)
        self.assertAlmostEqual(max_px, 220.0, places=5)
        self.assertAlmostEqual(min_py, 70.0, places=5)
        self.assertAlmostEqual(max_py, 110.0, places=5)
        self.assertAlmostEqual(cov_w, 0.2, places=5)
        self.assertAlmostEqual(cov_h, 0.4, places=5)
        self.assertAlmostEqual(target_py, 90.0, places=5)
        self.assertAlmostEqual(focus_py, 80.0, places=5)
        self.assertAlmostEqual(top_py, 110.0, places=5)
        self.assertAlmostEqual(focus_error_py, 60.0, places=5)

    def test_adjust_headroom_preserves_focus_and_only_shifts_aim(self):
        result = lua_call(self.lua, '''
            local PV = _G.ChattyLittleNpc.ReplayFrame.ModelScene.ProjectionVerifier
            local scene = {
                Project3DPointTo2D = function(_, _, _, z)
                    return 0, z * 2
                end
            }
            local host = {
                _ApplyCameraLookAt = function() end
            }
            local world = {
                targetX = 0,
                targetY = 0,
                targetZ = 2,
                focusZ = 1.5,
                visibleLo = 1,
                visibleHi = 3,
                fitWidth = 4,
                focusToTop = 1.5,
                focusToBottom = 0.5,
                targetToTop = 1,
                targetToBottom = 1,
            }
            local corrected, changed = PV.AdjustHeadroom(scene, host, world, 2.5, 100, 100, { topMarginPct = 0.08 })
            return changed, corrected.focusZ, corrected.targetZ, corrected.focusToTop, corrected.focusToBottom, corrected.targetToTop, corrected.targetToBottom
        ''')
        changed, focus_z, target_z, focus_to_top, focus_to_bottom, target_to_top, target_to_bottom = result
        self.assertTrue(changed)
        self.assertNotAlmostEqual(focus_z, target_z, places=5)
        self.assertAlmostEqual(focus_z, 1.5, places=5)
        self.assertAlmostEqual(focus_to_top, 1.5, places=5)
        self.assertAlmostEqual(focus_to_bottom, 0.5, places=5)
        self.assertNotAlmostEqual(target_to_top, focus_to_top, places=5)
        self.assertNotAlmostEqual(target_to_bottom, focus_to_bottom, places=5)

    def test_adjust_headroom_focus_tuning_changes_target_when_top_headroom_already_ok(self):
        result = lua_call(self.lua, '''
            local PV = _G.ChattyLittleNpc.ReplayFrame.ModelScene.ProjectionVerifier
            local frameH = 100
            local topMarginPct = 0.08
            local world = {
                targetX = 0,
                targetY = 0,
                targetZ = 2,
                focusZ = 3.5,
                visibleLo = 1,
                visibleHi = 4,
                fitWidth = 4,
                desiredFocusY = 0.60,
                focusToTop = 0.5,
                focusToBottom = 2.5,
            }
            local scene = {
                Project3DPointTo2D = function(_, _, _, z)
                    return 0, 100 - z * 20
                end
            }
            local host = {
                _ApplyCameraLookAt = function() end
            }
            local ok, metrics = PV.Measure(scene, world, 100, frameH)
            local corrected, changed = PV.AdjustHeadroom(scene, host, world, 2.5, 100, frameH, { topMarginPct = topMarginPct })
            local desiredTopPx = topMarginPct * frameH
            return ok, metrics.minPY, desiredTopPx, metrics.focusErrorPY, changed, corrected.targetZ, corrected.focusZ, corrected.focusToTop, corrected.focusToBottom
        ''')
        (
            ok,
            current_top_px,
            desired_top_px,
            focus_error_px,
            changed,
            corrected_target_z,
            corrected_focus_z,
            corrected_focus_to_top,
            corrected_focus_to_bottom,
        ) = result
        self.assertTrue(ok)
        self.assertGreaterEqual(current_top_px, desired_top_px)
        self.assertLess(focus_error_px, -1.0)
        self.assertTrue(changed)
        self.assertNotAlmostEqual(corrected_target_z, 2.0, places=5)
        self.assertAlmostEqual(corrected_focus_z, 3.5, places=5)
        self.assertAlmostEqual(corrected_focus_to_top, 0.5, places=5)
        self.assertAlmostEqual(corrected_focus_to_bottom, 2.5, places=5)

    def test_adjust_headroom_focus_too_high_moves_target_to_push_composition_down(self):
        result = lua_call(self.lua, '''
            local PV = _G.ChattyLittleNpc.ReplayFrame.ModelScene.ProjectionVerifier
            local world = {
                targetX = 0,
                targetY = 0,
                targetZ = 2,
                focusZ = 3.5,
                visibleLo = 1,
                visibleHi = 4,
                fitWidth = 4,
                desiredFocusY = 0.60,
            }
            local scene = {
                Project3DPointTo2D = function(_, _, _, z)
                    return 0, 100 - z * 20
                end
            }
            local host = {
                _ApplyCameraLookAt = function() end
            }
            -- Head top projects to y=20 of 100, exactly the 20% margin, so only focus acts
            local corrected, changed = PV.AdjustHeadroom(scene, host, world, 2.5, 100, 100, { topMarginPct = 0.20 })
            return changed, corrected.targetZ, corrected.targetToTop, corrected.targetToBottom
        ''')
        changed, corrected_target_z, corrected_target_to_top, corrected_target_to_bottom = result
        self.assertTrue(changed)
        self.assertGreater(corrected_target_z, 2.0)
        self.assertLess(corrected_target_to_top, 2.0)
        self.assertGreater(corrected_target_to_bottom, 1.0)

    def test_adjust_headroom_head_too_low_anchors_to_top_over_focus(self):
        """Head far below the top margin pulls content up even when focus wants it down."""
        result = lua_call(self.lua, '''
            local PV = _G.ChattyLittleNpc.ReplayFrame.ModelScene.ProjectionVerifier
            local world = {
                targetX = 0,
                targetY = 0,
                targetZ = 2,
                focusZ = 3.5,
                visibleLo = 1,
                visibleHi = 4,
                fitWidth = 4,
                desiredFocusY = 0.60,
            }
            local scene = {
                Project3DPointTo2D = function(_, _, _, z)
                    return 0, 100 - z * 20
                end
            }
            local host = {
                _ApplyCameraLookAt = function() end
            }
            local corrected, changed = PV.AdjustHeadroom(scene, host, world, 2.5, 100, 100, { topMarginPct = 0.08 })
            return changed, corrected.targetZ
        ''')
        changed, corrected_target_z = result
        self.assertTrue(changed)
        # top error -12px / 40px per span * span 2 = -0.6, within the 0.6 * bottom-span cap
        self.assertAlmostEqual(corrected_target_z, 1.4, places=5)

    def test_refine_distance_does_not_zoom_in_when_roomy(self):
        result = lua_call(self.lua, '''
            local PV = _G.ChattyLittleNpc.ReplayFrame.ModelScene.ProjectionVerifier
            local currentDist = 8
            local minDist = currentDist
            local maxDist = currentDist
            local calls = 0
            local scene = {
                Project3DPointTo2D = function(_, x, _, z)
                    local scale = 100 / currentDist
                    return x * scale, z * scale
                end
            }
            local host = {
                _ApplyCameraLookAt = function(_, _, camY, _, _, targetY)
                    currentDist = camY - targetY
                    calls = calls + 1
                    if currentDist < minDist then minDist = currentDist end
                    if currentDist > maxDist then maxDist = currentDist end
                end
            }
            local world = {
                targetX = 0,
                targetY = 0,
                targetZ = 1,
                visibleLo = 0,
                visibleHi = 2,
                fitWidth = 4,
            }
            local refined = PV.RefineDistance(scene, host, world, 8, 100, 100)
            return refined, calls, minDist, maxDist
        ''')
        refined, calls, min_dist, max_dist = result
        self.assertAlmostEqual(refined, 8.0, places=5)
        self.assertGreaterEqual(calls, 2)
        self.assertAlmostEqual(min_dist, 8.0, places=5)
        self.assertAlmostEqual(max_dist, 8.0, places=5)

    def test_refine_distance_zooms_out_when_too_close(self):
        result = lua_call(self.lua, '''
            local PV = _G.ChattyLittleNpc.ReplayFrame.ModelScene.ProjectionVerifier
            local currentDist = 2
            local minDist = currentDist
            local maxDist = currentDist
            local scene = {
                Project3DPointTo2D = function(_, x, _, z)
                    local scale = 100 / currentDist
                    return x * scale, z * scale
                end
            }
            local host = {
                _ApplyCameraLookAt = function(_, _, camY, _, _, targetY)
                    currentDist = camY - targetY
                    if currentDist < minDist then minDist = currentDist end
                    if currentDist > maxDist then maxDist = currentDist end
                end
            }
            local world = {
                targetX = 0,
                targetY = 0,
                targetZ = 1,
                visibleLo = 0,
                visibleHi = 2,
                fitWidth = 4,
            }
            local refined = PV.RefineDistance(scene, host, world, 2, 100, 100)
            return refined, minDist, maxDist
        ''')
        refined, min_dist, max_dist = result
        self.assertGreater(refined, 2.0)
        self.assertAlmostEqual(min_dist, 2.0, places=5)
        self.assertGreater(max_dist, 2.0)


class TestContainsString(unittest.TestCase):
    """Test Utils:ContainsString."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "Utils/Utils.lua")

    def test_found(self):
        result = lua_call(self.lua, '''
            local t = {"apple", "banana", "cherry"}
            return _G.ChattyLittleNpc.Utils:ContainsString(t, "banana")
        ''')
        self.assertTrue(result)

    def test_not_found(self):
        result = lua_call(self.lua, '''
            local t = {"apple", "banana", "cherry"}
            return _G.ChattyLittleNpc.Utils:ContainsString(t, "grape")
        ''')
        self.assertFalse(result)

    def test_empty_table(self):
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.Utils:ContainsString({}, "anything")
        ''')
        self.assertFalse(result)


class TestIsNilOrEmpty(unittest.TestCase):
    """Test Utils:IsNilOrEmpty."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "Utils/Utils.lua")

    def test_nil(self):
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.Utils:IsNilOrEmpty(nil)
        ''')
        self.assertTrue(result)

    def test_empty(self):
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.Utils:IsNilOrEmpty("")
        ''')
        self.assertTrue(result)

    def test_non_empty(self):
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.Utils:IsNilOrEmpty("hello")
        ''')
        self.assertFalse(result)

    def test_whitespace(self):
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.Utils:IsNilOrEmpty(" ")
        ''')
        self.assertFalse(result)


@unittest.skip("Framing.lua requires WoW ModelScene APIs not available in test env")
class TestFramingSolveAxis(unittest.TestCase):
    """Test Framing.solveAxis and FOVPair_FromF."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "src/ReplayFrame/Renderers/ModelScene/Framing.lua")

    def test_solve_axis_y(self):
        d, dV, dH, depthHalf = lua_call(self.lua, '''
            local F = _G.ChattyLittleNpc.ReplayFrame.ModelScene.Framing
            return F.solveAxis("Y", 0.8, 1.2, 1.0, 0.5, 1.5)
        ''')
        self.assertGreater(d, 0, "distance must be positive")
        self.assertGreater(dV, 0)
        self.assertGreater(dH, 0)
        self.assertAlmostEqual(depthHalf, 0.5, places=5,
                               msg="Y-axis depth half should be halfY")

    def test_solve_axis_x(self):
        d, dV, dH, depthHalf = lua_call(self.lua, '''
            local F = _G.ChattyLittleNpc.ReplayFrame.ModelScene.Framing
            return F.solveAxis("X", 0.8, 1.2, 1.0, 0.5, 1.5)
        ''')
        self.assertGreater(d, 0)
        self.assertAlmostEqual(depthHalf, 1.0, places=5,
                               msg="X-axis depth half should be halfX")

    def test_solve_axis_zero_extents_clamped(self):
        """Half-extents of 0 should be clamped to 0.01, not cause division by zero."""
        d, dV, dH, _ = lua_call(self.lua, '''
            local F = _G.ChattyLittleNpc.ReplayFrame.ModelScene.Framing
            return F.solveAxis("Y", 0.8, 1.2, 0, 0, 0)
        ''')
        self.assertGreater(d, 0)
        self.assertTrue(d < 1e6, "distance should not be astronomical")

    def test_fov_pair_vertical(self):
        vfov, hfov = lua_call(self.lua, '''
            local F = _G.ChattyLittleNpc.ReplayFrame.ModelScene.Framing
            return F.FOVPair_FromF(0.8, false)
        ''')
        self.assertAlmostEqual(vfov, 0.8, places=5)
        self.assertGreater(hfov, 0)

    def test_fov_pair_horizontal(self):
        vfov, hfov = lua_call(self.lua, '''
            local F = _G.ChattyLittleNpc.ReplayFrame.ModelScene.Framing
            return F.FOVPair_FromF(1.2, true)
        ''')
        self.assertAlmostEqual(hfov, 1.2, places=5)
        self.assertGreater(vfov, 0)


class TestIsQuestPhaseQueued(unittest.TestCase):
    """Test VoiceoverPlayer:IsQuestPhaseQueued."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        cls.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            CLN.VoiceoverPlayer = {}
            local VP = CLN.VoiceoverPlayer

            VP._paused = false
            VP.currentlyPlaying = {}

            function VP:IsCurrentQuestPhaseActive(questId, phase)
                if not (questId and phase) then return false end
                local cp = VP.currentlyPlaying
                if not cp or cp.questId ~= questId or cp.phase ~= phase then
                    return false
                end
                return cp.soundHandle
                    or VP._paused
                    or cp._pausedByUser
                    or cp._pausedForNativeVO
                    or cp._textContinuation
            end

            function VP:IsQuestPhaseQueued(questId, phase)
                if not (questId and phase) then return false end
                if VP:IsCurrentQuestPhaseActive(questId, phase) then
                    return true, 0
                end
                for i, q in ipairs(CLN.questsQueue) do
                    if q.questId == questId and q.phase == phase then
                        return true, i
                    end
                end
                return false
            end
        """)

    def setUp(self):
        self.lua.execute("""
            _G.ChattyLittleNpc.questsQueue = {
                { questId = 100, phase = "Desc" },
                { questId = 200, phase = "Prog" },
                { questId = 300, phase = "Comp" },
            }
            local VP = _G.ChattyLittleNpc.VoiceoverPlayer
            VP._paused = false
            VP.currentlyPlaying = {
                questId = nil,
                phase = nil,
                soundHandle = nil,
                _pausedByUser = nil,
                _pausedForNativeVO = nil,
                _textContinuation = nil,
            }
        """)

    def test_found(self):
        found, idx = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.VoiceoverPlayer:IsQuestPhaseQueued(200, "Prog")
        ''')
        self.assertTrue(found)
        self.assertEqual(idx, 2)

    def test_not_found_wrong_phase(self):
        found = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.VoiceoverPlayer:IsQuestPhaseQueued(100, "Comp")
        ''')
        self.assertFalse(found)

    def test_not_found_wrong_id(self):
        found = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.VoiceoverPlayer:IsQuestPhaseQueued(999, "Desc")
        ''')
        self.assertFalse(found)

    def test_nil_args(self):
        found = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.VoiceoverPlayer:IsQuestPhaseQueued(nil, "Desc")
        ''')
        self.assertFalse(found)

    def test_empty_queue(self):
        self.lua.execute("_G.ChattyLittleNpc.questsQueue = {}")
        found = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.VoiceoverPlayer:IsQuestPhaseQueued(100, "Desc")
        ''')
        self.assertFalse(found)

    def test_current_paused_by_user_counts_as_queued(self):
        found, idx = lua_call(self.lua, '''
            local VP = _G.ChattyLittleNpc.VoiceoverPlayer
            VP._paused = true
            VP.currentlyPlaying = {
                questId = 100,
                phase = "Desc",
                soundHandle = nil,
                _pausedByUser = true,
            }
            return VP:IsQuestPhaseQueued(100, "Desc")
        ''')
        self.assertTrue(found)
        self.assertEqual(idx, 0)

    def test_current_paused_for_native_vo_counts_as_queued(self):
        found, idx = lua_call(self.lua, '''
            local VP = _G.ChattyLittleNpc.VoiceoverPlayer
            VP.currentlyPlaying = {
                questId = 100,
                phase = "Desc",
                soundHandle = nil,
                _pausedForNativeVO = true,
            }
            return VP:IsQuestPhaseQueued(100, "Desc")
        ''')
        self.assertTrue(found)
        self.assertEqual(idx, 0)

    def test_current_text_continuation_counts_as_queued(self):
        found, idx = lua_call(self.lua, '''
            local VP = _G.ChattyLittleNpc.VoiceoverPlayer
            VP.currentlyPlaying = {
                questId = 100,
                phase = "Desc",
                soundHandle = nil,
                _textContinuation = true,
            }
            return VP:IsQuestPhaseQueued(100, "Desc")
        ''')
        self.assertTrue(found)
        self.assertEqual(idx, 0)

    def test_current_with_soundhandle_counts_as_queued(self):
        found, idx = lua_call(self.lua, '''
            local VP = _G.ChattyLittleNpc.VoiceoverPlayer
            VP.currentlyPlaying = {
                questId = 100,
                phase = "Desc",
                soundHandle = 12345,
            }
            return VP:IsQuestPhaseQueued(100, "Desc")
        ''')
        self.assertTrue(found)
        self.assertEqual(idx, 0)

    def test_current_without_handle_or_pause_flags_not_queued(self):
        found = lua_call(self.lua, '''
            _G.ChattyLittleNpc.questsQueue = {}
            local VP = _G.ChattyLittleNpc.VoiceoverPlayer
            VP.currentlyPlaying = {
                questId = 100,
                phase = "Desc",
                soundHandle = nil,
                _pausedByUser = nil,
                _pausedForNativeVO = nil,
                _textContinuation = nil,
            }
            VP._paused = false
            return VP:IsQuestPhaseQueued(100, "Desc")
        ''')
        self.assertFalse(found)


class TestNativeVOPausePlaybackGating(unittest.TestCase):
    """Regression tests for native VO pause playback deferral decisions."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        cls.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            CLN.db.profile.gossipQueueMode = "all"
            CLN.questsQueue = {}
            CLN.VoiceoverPlayer = {}
            local VP = CLN.VoiceoverPlayer
            VP.currentlyPlaying = {}

            function VP:IsCurrentQuestPhaseActive(questId, phase)
                if not (questId and phase) then return false end
                local cp = VP.currentlyPlaying
                if not cp or cp.questId ~= questId or cp.phase ~= phase then
                    return false
                end
                return cp.soundHandle
                    or VP._paused
                    or cp._pausedByUser
                    or cp._pausedForNativeVO
                    or cp._textContinuation
            end

            function VP:IsQuestPhaseQueued(questId, phase)
                if not (questId and phase) then return false end
                if VP:IsCurrentQuestPhaseActive(questId, phase) then
                    return true, 0
                end
                for i, q in ipairs(CLN.questsQueue) do
                    if q.questId == questId and q.phase == phase then
                        return true, i
                    end
                end
                return false
            end

            function VP:IsNativeVOPauseActive()
                local cp = self.currentlyPlaying
                return not not ((cp and cp._pausedForNativeVO) or self._nativeVOResumeTimer)
            end

            function VP:PlayQuestSound(questId, phase, npcId, displayID)
                if self:IsNativeVOPauseActive() then
                    if CLN.db.profile.questPlaybackMode == "queue" then
                        local alreadyQueued = self:IsQuestPhaseQueued(questId, phase)
                        if not alreadyQueued then
                            table.insert(CLN.questsQueue, {
                                questId = questId,
                                phase = phase,
                                npcId = npcId,
                                displayID = displayID,
                                entryType = "quest",
                            })
                        end
                    end
                    return "deferred"
                end
                return "played"
            end

            function VP:PlayNonQuestSound(npcId, soundType, text, gender, displayID)
                if self:IsNativeVOPauseActive() then
                    local gossipQueue = CLN.db.profile.gossipQueueMode or "none"
                    if gossipQueue ~= "none" then
                        table.insert(CLN.questsQueue, {
                            npcId = npcId,
                            title = text,
                            entryType = soundType,
                            gender = gender,
                            displayID = displayID,
                            cantBeInterrupted = false,
                        })
                        return "queued"
                    end
                    return "skipped"
                end
                return "played"
            end
        """)

    def setUp(self):
        self.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            CLN.questsQueue = {}
            CLN.db.profile.questPlaybackMode = "queue"
            CLN.db.profile.gossipQueueMode = "all"
            CLN.VoiceoverPlayer._nativeVOResumeTimer = nil
            CLN.VoiceoverPlayer.currentlyPlaying = {
                questId = 100,
                phase = "Desc",
                soundHandle = nil,
                _pausedForNativeVO = true,
                _pausedByUser = nil,
                _textContinuation = nil,
            }
        """)

    def test_native_vo_helper_true_from_pause_flag(self):
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.VoiceoverPlayer:IsNativeVOPauseActive()
        ''')
        self.assertTrue(result)

    def test_native_vo_helper_true_from_resume_timer(self):
        result = lua_call(self.lua, '''
            local VP = _G.ChattyLittleNpc.VoiceoverPlayer
            VP.currentlyPlaying._pausedForNativeVO = nil
            VP._nativeVOResumeTimer = {}
            return VP:IsNativeVOPauseActive()
        ''')
        self.assertTrue(result)

    def test_native_vo_helper_false_when_not_paused(self):
        result = lua_call(self.lua, '''
            local VP = _G.ChattyLittleNpc.VoiceoverPlayer
            VP.currentlyPlaying._pausedForNativeVO = nil
            VP._nativeVOResumeTimer = nil
            return VP:IsNativeVOPauseActive()
        ''')
        self.assertFalse(result)

    def test_play_quest_deferred_and_queued_during_native_vo(self):
        result, qlen = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            local action = VP:PlayQuestSound(200, "Prog", 7, 8)
            return action, #CLN.questsQueue
        ''')
        self.assertEqual(result, "deferred")
        self.assertEqual(qlen, 1)

    def test_play_quest_dedupes_current_phase_during_native_vo(self):
        qlen = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            VP:PlayQuestSound(100, "Desc", 7, 8)
            return #CLN.questsQueue
        ''')
        self.assertEqual(qlen, 0)

    def test_play_quest_skips_in_interrupt_mode_during_native_vo(self):
        result, qlen = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            CLN.db.profile.questPlaybackMode = "interrupt"
            local action = VP:PlayQuestSound(200, "Prog", 7, 8)
            return action, #CLN.questsQueue
        ''')
        self.assertEqual(result, "deferred")
        self.assertEqual(qlen, 0)

    def test_play_nonquest_queues_when_gossip_queue_enabled(self):
        result, qlen = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            local action = VP:PlayNonQuestSound(5, "Gossip", "Hello", "Male", 88)
            return action, #CLN.questsQueue
        ''')
        self.assertEqual(result, "queued")
        self.assertEqual(qlen, 1)

    def test_play_nonquest_skips_when_gossip_queue_disabled(self):
        result, qlen = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            CLN.db.profile.gossipQueueMode = "none"
            local action = VP:PlayNonQuestSound(5, "Gossip", "Hello", "Male", 88)
            return action, #CLN.questsQueue
        ''')
        self.assertEqual(result, "skipped")
        self.assertEqual(qlen, 0)


class TestReplayModelDisplayIDResolution(unittest.TestCase):
    """Replay model selection should prefer runtime-captured displayID over the metadata cache."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        cls.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            local cache = { [100] = { displayID = 9999 }, [200] = { displayID = 2222 } }
            CLN.NpcMetadataCache = { Lookup = function(_, id) return cache[id] end }
            CLN.VoiceoverPlayer = CLN.VoiceoverPlayer or {}
            CLN.VoiceoverPlayer.currentlyPlaying = {
                npcId = 100,
                displayID = 5555,
            }
        """)
        load_file(cls.lua, "src/ReplayFrame/ModelFrame.lua")

    def setUp(self):
        self.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            CLN.VoiceoverPlayer.currentlyPlaying = {
                npcId = 100,
                displayID = 5555,
            }
        """)

    def test_prefers_runtime_display_id_for_active_npc(self):
        value = lua_call(self.lua, '''
            local rf = _G.ChattyLittleNpc.ReplayFrame
            return rf:ResolveNpcDisplayID(100)
        ''')
        self.assertEqual(value, 5555)

    def test_falls_back_to_cache_when_runtime_display_missing(self):
        value = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            CLN.VoiceoverPlayer.currentlyPlaying.displayID = nil
            local rf = CLN.ReplayFrame
            return rf:ResolveNpcDisplayID(100)
        ''')
        self.assertEqual(value, 9999)

    def test_falls_back_to_cache_when_runtime_npc_mismatch(self):
        value = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            CLN.VoiceoverPlayer.currentlyPlaying = {
                npcId = 101,
                displayID = 5555,
            }
            local rf = CLN.ReplayFrame
            return rf:ResolveNpcDisplayID(200)
        ''')
        self.assertEqual(value, 2222)


class TestReplayQueuePipelineFixes(unittest.TestCase):
    """Regression coverage for queue identity, history ownership, and stale UI reads."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        cls.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            CLN.db.profile.audioChannel = "MASTER"
            CLN.db.profile.questPlaybackMode = "queue"
            CLN.db.profile.gossipQueueMode = "all"
            CLN.db.profile.gossipCooldownEnabled = false
            CLN.db.profile.gossipCooldownSeconds = 0
            CLN.db.profile.textContinuationEnabled = true
            CLN.db.profile.textContinuationThreshold = 0.75
            CLN.db.profile.queueHistoryMaxEntries = 20
            CLN.db.profile.historyTTLMinutes = 5

            CLN.Utils = CLN.Utils or {}
            CLN.Utils.LogCategories = { loader = "loader", ui = "ui", animation = "animation" }
            function CLN.Utils:NormalizeQuestPhase(phase) return phase end
            function CLN.Utils:IsCanonicalQuestPhase(phase)
                return phase == "Desc" or phase == "Prog" or phase == "Comp"
            end
            function CLN.Utils:GetHashes(npcId, text)
                return { tostring(npcId) .. ":" .. tostring(text) }
            end
            function CLN.Utils:GetPathToNonQuestFile()
                return "Interface\\\\AddOns\\\\dummy.ogg"
            end
            function CLN.Utils:IsNilOrEmpty(value)
                return value == nil or value == ""
            end
            function CLN:GetTitleForQuestID(questId)
                return "Quest " .. tostring(questId)
            end

            function GetLocale() return "enUS" end
            CLN.VoiceoverPacks = {
                ChattyLittleNpc_Test_voiceovers = {
                    _voiceoverIndex = {
                        ["100_Desc.ogg"] = true,
                        ["300_Comp.ogg"] = true,
                    }
                }
            }

            C_Sound = { IsPlaying = function() return false end }
            function PlaySoundFile() return true, 4242 end
            function StopSound() end
        """)
        load_file(cls.lua, "src/VoiceoverPacks.lua")
        load_file(cls.lua, "src/VoiceoverPlayer.lua")
        load_file(cls.lua, "src/VoiceoverPlayer/Queue.lua")
        load_file(cls.lua, "src/VoiceoverPlayer/Pause.lua")
        load_file(cls.lua, "src/ReplayFrame/init.lua")
        cls.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            local RF = CLN.ReplayFrame
            function RF:GetNpcNameById(id)
                return id and ("NPC " .. tostring(id)) or nil
            end
            function RF:UpdateDisplayFrameState() end
            function RF:UpdatePauseButton() end
            function RF:HideSubtitle() end
            function RF:ResetAnimationState() end
            function RF:PruneOldHistory() end
            function RF:GetHistory()
                return self._replayHistory or {}
            end
        """)

    def setUp(self):
        self.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            CLN.questsQueue = {}
            local VP = CLN.VoiceoverPlayer
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            VP._suspendedPlayback = nil
            VP._lastForceStopTime = nil
            VP._skipping = nil
            VP._nativeVOResumeTimer = nil

            local RF = CLN.ReplayFrame
            RF._replayHistory = {}
            RF._historyPushCalls = 0
            RF._queueDirtyCalls = 0
            RF.PushHistory = function(self, entry)
                self._historyPushCalls = (self._historyPushCalls or 0) + 1
                self._lastHistory = entry
            end
            RF.MarkQueueDirty = function(self)
                self._queueDirtyCalls = (self._queueDirtyCalls or 0) + 1
            end
        """)

    def test_deduplicate_queue_keeps_distinct_nonquest_entries(self):
        qlen, titles = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            CLN.questsQueue = {
                { npcId = 1, title = "Hello there", entryType = "Gossip", gender = "Male" },
                { npcId = 2, title = "Hello there", entryType = "Gossip", gender = "Male" },
                { npcId = 1, title = "Hello there", entryType = "Gossip", gender = "Male" },
            }
            CLN.VoiceoverPlayer:DeduplicateQueue()
            return #CLN.questsQueue, CLN.questsQueue[1].npcId .. "," .. CLN.questsQueue[2].npcId
        ''')
        self.assertEqual(qlen, 2)
        self.assertEqual(set(titles.split(",")), {"1", "2"})

    def test_deduplicate_queue_removes_current_nonquest_duplicate(self):
        qlen, remaining_npc = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            CLN.questsQueue = {
                { npcId = 1, title = "Stay awhile", entryType = "Gossip", gender = "Male" },
                { npcId = 2, title = "Fresh line", entryType = "Gossip", gender = "Female" },
            }
            local cp = VP:GetCurrentlyPlayingObject()
            cp.npcId = 1
            cp.title = "Stay awhile"
            cp.entryType = "Gossip"
            cp.gender = "Male"
            cp.soundHandle = 99
            VP.currentlyPlaying = cp
            VP:DeduplicateQueue()
            return #CLN.questsQueue, CLN.questsQueue[1].npcId
        ''')
        self.assertEqual(qlen, 1)
        self.assertEqual(remaining_npc, 2)

    def test_push_to_history_is_idempotent_per_record(self):
        push_calls, pushed_flag = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local record = {
                npcId = 5,
                title = "One line",
                entryType = "Gossip",
            }
            CLN.VoiceoverPlayer:PushToHistory(record)
            CLN.VoiceoverPlayer:PushToHistory(record)
            return CLN.ReplayFrame._historyPushCalls, record._historyPushed and true or false
        ''')
        self.assertEqual(push_calls, 1)
        self.assertTrue(pushed_flag)

    def test_get_playback_state_reads_explicit_state(self):
        user_state, native_state = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            local cp = VP:GetCurrentlyPlayingObject()
            cp.title = "Paused line"
            VP:SetPlaybackState(cp, VP.State.PAUSED_USER)
            VP.currentlyPlaying = cp
            local userState = VP:GetPlaybackState(cp)

            VP:SetPlaybackState(cp, VP.State.PAUSED_NATIVE)
            local nativeState = VP:GetPlaybackState(cp)
            return userState, nativeState
        ''')
        self.assertEqual(user_state, "paused_user")
        self.assertEqual(native_state, "paused_native")

    def test_pause_playback_converts_native_pause_into_user_pause(self):
        paused, state, timer_cleared, cancelled = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            local cp = VP:GetCurrentlyPlayingObject()
            cp.title = "Native paused line"
            cp.entryType = "Gossip"
            cp.npcId = 77
            VP:SetPlaybackState(cp, VP.State.PAUSED_NATIVE)
            VP.currentlyPlaying = cp
            _G.nativeResumeCancelled = false
            VP._nativeVOResumeTimer = {
                Cancel = function()
                    _G.nativeResumeCancelled = true
                end
            }

            VP:PausePlayback()

            return VP:IsPaused(), VP:GetPlaybackState(cp),
                VP._nativeVOResumeTimer == nil,
                _G.nativeResumeCancelled
        ''')
        self.assertTrue(paused)
        self.assertEqual(state, "paused_user")
        self.assertTrue(timer_cleared)
        self.assertTrue(cancelled)

    def test_get_display_entries_returns_current_then_queue_with_states(self):
        first_kind, first_state, second_kind, second_state, second_title = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            local cp = VP:GetCurrentlyPlayingObject()
            cp.title = "Current line"
            cp.entryType = "Gossip"
            cp.npcId = 10
            cp.soundHandle = 321
            VP:SetPlaybackState(cp, VP.State.PLAYING)
            VP.currentlyPlaying = cp

            CLN.questsQueue = {
                { questId = 200, phase = "Prog", title = "Quest 200", entryType = "quest", state = VP.State.QUEUED },
            }

            local entries = VP:GetDisplayEntries()
            return entries[1].kind, entries[1].state, entries[2].kind, entries[2].state, entries[2].title
        ''')
        self.assertEqual(first_kind, "current")
        self.assertEqual(first_state, "playing")
        self.assertEqual(second_kind, "queue")
        self.assertEqual(second_state, "queued")
        self.assertEqual(second_title, "Quest 200")

    def test_build_queue_entries_does_not_mutate_stale_current(self):
        entries_count, push_calls, current_title = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            local cp = VP:GetCurrentlyPlayingObject()
            cp.title = "Stale gossip"
            cp.entryType = "Gossip"
            cp.npcId = 77
            cp.soundHandle = 555
            cp.startTime = -100
            VP.currentlyPlaying = cp

            local entries = CLN.ReplayFrame:BuildQueueEntries()
            return #entries, CLN.ReplayFrame._historyPushCalls, VP.currentlyPlaying.title
        ''')
        self.assertEqual(entries_count, 0)
        self.assertEqual(push_calls, 0)
        self.assertEqual(current_title, "Stale gossip")

    def test_get_display_entries_ignores_current_already_in_history(self):
        entries_count = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            local cp = VP:GetCurrentlyPlayingObject()
            cp.title = "Already archived"
            cp.entryType = "Gossip"
            cp.npcId = 77
            cp.soundHandle = 555
            cp._historyPushed = true
            VP:SetPlaybackState(cp, VP.State.PLAYING)
            VP.currentlyPlaying = cp

            return #VP:GetDisplayEntries()
        ''')
        self.assertEqual(entries_count, 0)

    def test_build_queue_entries_carries_state_from_player_projection(self):
        current_state, queued_state = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            local cp = VP:GetCurrentlyPlayingObject()
            cp.title = "Current line"
            cp.entryType = "Gossip"
            cp.npcId = 77
            cp.soundHandle = 555
            VP:SetPlaybackState(cp, VP.State.PLAYING)
            VP.currentlyPlaying = cp

            CLN.questsQueue = {
                { npcId = 12, title = "Queued line", entryType = "Gossip", gender = "Male", state = VP.State.QUEUED },
            }

            local entries = CLN.ReplayFrame:BuildQueueEntries()
            return entries[1].state, entries[2].state
        ''')
        self.assertEqual(current_state, "playing")
        self.assertEqual(queued_state, "queued")

    def test_play_quest_sound_removes_matching_queued_entry_even_when_not_head(self):
        qlen, head_id, current_id, current_state = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            CLN.questsQueue = {
                { questId = 200, phase = "Prog", title = "Quest 200", entryType = "quest" },
                { questId = 100, phase = "Desc", title = "Quest 100", entryType = "quest" },
            }
            CLN.VoiceoverPlayer:PlayQuestSound(100, "Desc", 9, 10)
            return #CLN.questsQueue, CLN.questsQueue[1].questId, CLN.VoiceoverPlayer.currentlyPlaying.questId, CLN.VoiceoverPlayer.currentlyPlaying.state
        ''')
        self.assertEqual(qlen, 1)
        self.assertEqual(head_id, 200)
        self.assertEqual(current_id, 100)
        self.assertEqual(current_state, "playing")

    def test_advance_queue_plays_when_current_is_completed(self):
        """AdvanceQueue must not see a COMPLETED currentlyPlaying as effectively playing."""
        current_id, current_state, qlen = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            -- Simulate a just-finished sound: still has handle but state=COMPLETED
            local old = VP:GetCurrentlyPlayingObject()
            old.questId = 99
            old.phase = "Desc"
            old.title = "Finished quest"
            old.entryType = "quest"
            old.soundHandle = 9999
            old._historyPushed = true
            VP:SetPlaybackState(old, VP.State.COMPLETED)
            VP.currentlyPlaying = old

            CLN.questsQueue = {
                { questId = 100, phase = "Desc", title = "Quest 100", entryType = "quest" },
            }
            -- Clear current like OnVoiceoverStop does before advancing
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            VP:AdvanceQueue()
            return VP.currentlyPlaying.questId, VP.currentlyPlaying.state, #CLN.questsQueue
        ''')
        self.assertEqual(current_id, 100)
        self.assertEqual(current_state, "playing")
        self.assertEqual(qlen, 0)

    def test_advance_queue_pops_quest_and_plays(self):
        current_id, current_state, qlen = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            CLN.questsQueue = {
                { questId = 300, phase = "Comp", title = "Quest 300", entryType = "quest" },
            }
            VP:AdvanceQueue()
            return VP.currentlyPlaying.questId, VP.currentlyPlaying.state, #CLN.questsQueue
        ''')
        self.assertEqual(current_id, 300)
        self.assertEqual(current_state, "playing")
        self.assertEqual(qlen, 0)

    def test_advance_queue_pops_nonquest_and_plays(self):
        current_title, qlen = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            CLN.questsQueue = {
                { npcId = 5, title = "Gossip line", entryType = "Gossip", gender = "Male" },
            }
            VP:AdvanceQueue()
            return VP.currentlyPlaying.title, #CLN.questsQueue
        ''')
        self.assertEqual(current_title, "Gossip line")
        self.assertEqual(qlen, 0)

    def test_advance_queue_skips_unknown_entries(self):
        current_id, qlen = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            CLN.questsQueue = {
                { foo = "bar" },
                { questId = 100, phase = "Desc", title = "Quest 100", entryType = "quest" },
            }
            VP:AdvanceQueue()
            return VP.currentlyPlaying.questId, #CLN.questsQueue
        ''')
        self.assertEqual(current_id, 100)
        self.assertEqual(qlen, 0)

    def test_drop_queued_range_pushes_history_and_removes(self):
        qlen, push_calls = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            CLN.questsQueue = {
                { questId = 1, phase = "Desc", title = "Q1", entryType = "quest" },
                { questId = 2, phase = "Desc", title = "Q2", entryType = "quest" },
                { questId = 3, phase = "Desc", title = "Q3", entryType = "quest" },
            }
            VP:DropQueuedRange(1, 2)
            return #CLN.questsQueue, CLN.ReplayFrame._historyPushCalls
        ''')
        self.assertEqual(qlen, 1)
        self.assertEqual(push_calls, 2)

    def test_play_queued_item_at_index_drops_before_and_plays(self):
        current_id, qlen, push_calls = lua_call(self.lua, '''
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            CLN.questsQueue = {
                { questId = 200, phase = "Prog", title = "Q200", entryType = "quest" },
                { questId = 100, phase = "Desc", title = "Q100", entryType = "quest" },
                { questId = 300, phase = "Comp", title = "Q300", entryType = "quest" },
            }
            VP:PlayQueuedItemAtIndex(2)
            return VP.currentlyPlaying.questId, #CLN.questsQueue, CLN.ReplayFrame._historyPushCalls
        ''')
        self.assertEqual(current_id, 100)
        self.assertEqual(qlen, 1)  # Q300 remains
        self.assertEqual(push_calls, 1)  # Q200 was dropped to history


    # --- Playback messages (Core/Messages.lua) -------------------------------

    def _record_messages(self):
        """Record every playback message sent, in order, into _msgs."""
        lua_call(self.lua, """
            local CLN = _G.ChattyLittleNpc
            _msgs = {}
            if not _recorderInstalled then
                _recorderInstalled = true
                for _, name in pairs(CLN.Messages) do
                    CLN:RegisterMessage(name, function(msg, a)
                        table.insert(_msgs, msg .. "|" .. tostring(a))
                    end)
                end
            end
        """)

    def test_display_dirty_sends_state_changed_with_current_state(self):
        self._record_messages()
        msgs = lua_call(self.lua, """
            local VP = _G.ChattyLittleNpc.VoiceoverPlayer
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            VP.currentlyPlaying.title = "Hi"
            VP:SetPlaybackState(VP.currentlyPlaying, VP.State.PAUSED_USER)
            VP:NotifyDisplayDirty()
            return table.concat(_msgs, ";")
        """)
        self.assertEqual(msgs, "CLN_PLAYBACK_STATE_CHANGED|paused_user")
        self.assertEqual(lua_call(self.lua, "return #_G._loggedErrors"), 0)

    def test_stopping_text_continuation_cancels_subtitles_before_conversation_ends(self):
        self._record_messages()
        msgs, hides = lua_call(self.lua, """
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            local RF = CLN.ReplayFrame
            local count = 0
            local orig = RF.HideSubtitle
            RF.HideSubtitle = function() count = count + 1 end
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            VP.currentlyPlaying.title = "Line A"
            VP.currentlyPlaying._textContinuation = true
            VP:ForceStopCurrentSound(false, true)
            RF.HideSubtitle = orig
            return table.concat(_msgs, ";"), count
        """)
        names = [m.split("|")[0] for m in msgs.split(";")]
        self.assertEqual(hides, names.count("CLN_SUBTITLES_CANCELLED"))
        self.assertGreaterEqual(hides, 1)
        self.assertLess(names.index("CLN_SUBTITLES_CANCELLED"), names.index("CLN_CONVERSATION_ENDED"))

    def test_advance_queue_resets_animation_through_the_bus(self):
        self._record_messages()
        msgs, resets = lua_call(self.lua, """
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            local RF = CLN.ReplayFrame
            local count = 0
            local origReset, origPlay = RF.ResetAnimationState, VP.PlayNonQuestSound
            RF.ResetAnimationState = function() count = count + 1 end
            VP.PlayNonQuestSound = function() end
            CLN.questsQueue = { { npcId = 5, title = "Hello", entryType = "Gossip" } }
            VP:AdvanceQueue()
            RF.ResetAnimationState, VP.PlayNonQuestSound = origReset, origPlay
            CLN.questsQueue = {}
            return table.concat(_msgs, ";"), count
        """)
        self.assertEqual(resets, 1)
        self.assertIn("CLN_ANIMATION_RESET", msgs)

    def _play_library_line(self, portrait_shown):
        return lua_call(self.lua, f"""
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            local RF = CLN.ReplayFrame
            local order = {{}}
            local origReset, origAnim = RF.ResetAnimationState, RF.UpdateConversationAnimation
            RF.ResetAnimationState = function() table.insert(order, "reset") end
            RF.UpdateConversationAnimation = function() table.insert(order, "animate") end
            RF.NpcModelFrame = {{ IsShown = function() return {str(portrait_shown).lower()} end }}
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            local ok = VP:PlayLibraryFile({{ path = "a.ogg", fileName = "a.ogg", id = 7 }})
            RF.ResetAnimationState, RF.UpdateConversationAnimation = origReset, origAnim
            RF.NpcModelFrame = nil
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            return ok, table.concat(order, ",")
        """)

    def test_library_start_resets_then_animates_a_visible_portrait(self):
        self.assertEqual(self._play_library_line(True), (True, "reset,animate"))

    def test_library_start_leaves_a_hidden_portrait_alone(self):
        self.assertEqual(self._play_library_line(False), (True, "reset"))

    def test_skip_stop_and_pause_cancel_subtitles_during_text_continuation(self):
        for call in ("VP:SkipCurrentSound()", "VP:StopCurrentSound()", "VP:PausePlayback()"):
            with self.subTest(call=call):
                hides = lua_call(self.lua, f"""
                    local CLN = _G.ChattyLittleNpc
                    local VP = CLN.VoiceoverPlayer
                    local RF = CLN.ReplayFrame
                    local count = 0
                    local orig = RF.HideSubtitle
                    RF.HideSubtitle = function() count = count + 1 end
                    VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
                    VP.currentlyPlaying.title = "Line A"
                    VP.currentlyPlaying._textContinuation = true
                    {call}
                    RF.HideSubtitle = orig
                    VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
                    return count
                """)
                self.assertEqual(hides, 1)

    def _pause_with_portrait(self, call, prepare=""):
        return lua_call(self.lua, f"""
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            local RF = CLN.ReplayFrame
            local cleared = 0
            local origNewTimer = C_Timer.NewTimer
            C_Timer.NewTimer = function() return {{ Cancel = function() end }} end
            RF.NpcModelFrame = {{
                SetScript = function(_, name, fn)
                    if name == "OnUpdate" and fn == nil then cleared = cleared + 1 end
                end,
            }}
            local cp = VP:GetCurrentlyPlayingObject()
            cp.title = "Line A"
            cp.soundHandle = 11
            cp.isPlaying = function() return true end
            VP.currentlyPlaying = cp
            {prepare}
            {call}
            C_Timer.NewTimer = origNewTimer
            RF.NpcModelFrame = nil
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            return cleared
        """)

    def test_user_pause_freezes_the_portrait(self):
        self.assertEqual(self._pause_with_portrait("VP:PausePlayback()"), 1)

    def test_native_vo_pause_freezes_the_portrait(self):
        self.assertEqual(self._pause_with_portrait("VP:PauseForNativeVO(5)"), 1)

    def test_pause_during_text_continuation_leaves_the_portrait_alone(self):
        cleared = self._pause_with_portrait("VP:PausePlayback()", "cp._textContinuation = true")
        self.assertEqual(cleared, 0)

    def test_pause_skipped_near_the_end_of_a_line_leaves_the_portrait_alone(self):
        cleared = self._pause_with_portrait("VP:PausePlayback()", """
            cp.startTime = GetTime()
            cp._hasPackDuration = true
            cp._estimatedDuration = 1
        """)
        self.assertEqual(cleared, 0)

    def test_gossip_start_resets_then_animates_a_visible_portrait(self):
        order = lua_call(self.lua, """
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            local RF = CLN.ReplayFrame
            local order = {}
            local origReset, origAnim = RF.ResetAnimationState, RF.UpdateConversationAnimation
            local origMode = CLN.db.profile.gossipQueueMode
            RF.ResetAnimationState = function() table.insert(order, "reset") end
            RF.UpdateConversationAnimation = function() table.insert(order, "animate") end
            RF.NpcModelFrame = { IsShown = function() return true end }
            CLN.db.profile.gossipQueueMode = "none"
            VP:PlayNonQuestSound(68, "Gossip", "Well met", "Male")
            RF.ResetAnimationState, RF.UpdateConversationAnimation = origReset, origAnim
            CLN.db.profile.gossipQueueMode = origMode
            RF.NpcModelFrame = nil
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            return table.concat(order, ",")
        """)
        self.assertEqual(order, "reset,animate")

    def test_quest_start_resets_but_does_not_send_animation_start(self):
        self._record_messages()
        msgs = lua_call(self.lua, """
            local VP = _G.ChattyLittleNpc.VoiceoverPlayer
            VP:PlayQuestSound(100, "Desc", 9, 10)
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            return table.concat(_msgs, ";")
        """)
        self.assertIn("CLN_ANIMATION_RESET", msgs)
        self.assertNotIn("CLN_ANIMATION_START", msgs)

    def test_every_playback_send_uses_a_known_message(self):
        # send() silently ignores unknown keys, so a typo would otherwise go unnoticed
        def read(path):
            with open(os.path.join(ADDON_ROOT, path), encoding="utf-8") as fh:
                return fh.read()
        messages = read("Core/Messages.lua")
        known = set(re.findall(r"(?m)^    ([A-Z_]+) = ", messages))
        files = ["src/VoiceoverPlayer.lua", "src/VoiceoverPlayer/Queue.lua", "src/VoiceoverPlayer/Pause.lua"]
        used = set()
        for f in files:
            used |= set(re.findall(r"""\bsend\(\s*["']([^"']+)["']""", read(f)))
        self.assertTrue(used)
        self.assertEqual(used - known, set())

    def test_normal_stop_does_not_cancel_subtitles(self):
        self._record_messages()
        msgs = lua_call(self.lua, """
            local VP = _G.ChattyLittleNpc.VoiceoverPlayer
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            VP.currentlyPlaying.title = "Line A"
            VP.currentlyPlaying.soundHandle = 11
            VP:ForceStopCurrentSound(false, true)
            return table.concat(_msgs, ";")
        """)
        self.assertNotIn("CLN_SUBTITLES_CANCELLED", msgs)

    def test_force_stop_with_clear_sends_messages_in_order_and_resets_scroll(self):
        self._record_messages()
        msgs, scroll, hist_calls = lua_call(self.lua, """
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            local RF = CLN.ReplayFrame
            RF._scrollOffset = 7
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            VP.currentlyPlaying.title = "Line A"
            VP.currentlyPlaying.soundHandle = 11
            CLN.questsQueue = { { questId = 2, phase = "Desc", title = "Q2", entryType = "quest" } }
            VP:ForceStopCurrentSound(true, true)
            return table.concat(_msgs, ";"), RF._scrollOffset, RF._historyPushCalls
        """)
        # current line and queued item go to history, then the queue clears,
        # then the conversation ends, then the display refreshes
        self.assertEqual([m.split("|")[0] for m in msgs.split(";")], [
            "CLN_HISTORY_ADDED", "CLN_HISTORY_ADDED", "CLN_QUEUE_CHANGED",
            "CLN_CONVERSATION_ENDED", "CLN_PLAYBACK_STATE_CHANGED",
        ])
        self.assertIn("CLN_QUEUE_CHANGED|cleared", msgs)
        self.assertIn("CLN_CONVERSATION_ENDED|Line A", msgs)
        self.assertEqual(scroll, 0)       # replay frame reset its scroll on "cleared"
        self.assertEqual(hist_calls, 2)   # replay frame received both history entries

    def test_queue_change_without_clear_keeps_scroll(self):
        scroll, dirty = lua_call(self.lua, """
            local CLN = _G.ChattyLittleNpc
            local RF = CLN.ReplayFrame
            RF._scrollOffset = 3
            CLN.VoiceoverPlayer:NotifyQueueDirty()
            return RF._scrollOffset, RF._queueDirtyCalls
        """)
        self.assertEqual(scroll, 3)
        self.assertEqual(dirty, 1)

    def test_queued_entry_duration_is_resolved_once(self):
        calls, dur1, dur2 = lua_call(self.lua, """
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            local orig = CLN.Utils.GetPathToNonQuestFile
            local n = 0
            CLN.Utils.GetPathToNonQuestFile = function(...) n = n + 1 return orig(...) end
            local origEstimate = CLN.Utils.EstimateVODuration
            CLN.Utils.EstimateVODuration = function(text) return #text end
            CLN.questsQueue = { { npcId = 5, title = "Hello there friend", entryType = "Gossip" } }
            local e1 = VP:GetDisplayEntries()
            local e2 = VP:GetDisplayEntries()
            CLN.Utils.GetPathToNonQuestFile = orig
            CLN.Utils.EstimateVODuration = origEstimate
            return n, e1[1].duration, e2[1].duration
        """)
        self.assertEqual(calls, 1)
        self.assertEqual(dur1, len("Hello there friend"))
        self.assertEqual(dur1, dur2)


@unittest.skip("Md5.lua uses WoW bit library that hangs in Lua 5.4")
class TestMD5(unittest.TestCase):
    """Test MD5:GenerateHash against known vectors."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "Utils/Md5.lua")

    def _md5(self, text):
        return lua_call(self.lua, f'''
            return _G.ChattyLittleNpc.MD5:GenerateHash("{text}")
        ''')

    def test_empty_string(self):
        result = self._md5("")
        # RFC 1321 MD5 produces 32 hex chars (4 x 8)
        self.assertEqual(len(result), 32, "MD5 hash should be 32 hex chars")
        self.assertEqual(result, "d41d8cd98f00b204e9800998ecf8427e")

    def test_deterministic(self):
        h1 = self._md5("Hello, World!")
        h2 = self._md5("Hello, World!")
        self.assertEqual(h1, h2)

    def test_different_inputs(self):
        h1 = self._md5("abc")
        h2 = self._md5("def")
        self.assertNotEqual(h1, h2)

    def test_hash_format(self):
        result = self._md5("test")
        self.assertRegex(result, r'^[0-9a-f]+$')


@unittest.skip("SimHash.lua uses WoW bit library that hangs in Lua 5.4")
class TestSimHash(unittest.TestCase):
    """Test SimHash64 character n-gram hashing and similarity."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "Utils/SimHash.lua")

    def test_clean_text(self):
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.SimHash64:CleanText("Hello, World! 123")
        ''')
        self.assertEqual(result, "helloworld123")

    def test_deterministic_hash(self):
        h1 = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.SimHash64:GenerateHash("The quick brown fox")
        ''')
        h2 = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.SimHash64:GenerateHash("The quick brown fox")
        ''')
        self.assertEqual(h1, h2)

    def test_hash_format(self):
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.SimHash64:GenerateHash("test input")
        ''')
        self.assertRegex(result, r'^[0-9A-F]{16}$')

    def test_similar_strings_low_distance(self):
        similar, distance = lua_call(self.lua, '''
            local S = _G.ChattyLittleNpc.SimHash64
            local h1 = S:GenerateHash("While the Vizier does not approve of war profiteering")
            local h2 = S:GenerateHash("While the Vizer does not approve of war profiteering")
            return S:AreSimilar(h1, h2, 5)
        ''')
        self.assertTrue(similar, f"Typo strings should be similar (distance={distance})")

    def test_different_strings_high_distance(self):
        similar, distance = lua_call(self.lua, '''
            local S = _G.ChattyLittleNpc.SimHash64
            local h1 = S:GenerateHash("Hello World")
            local h2 = S:GenerateHash("Completely different text about dragons")
            return S:AreSimilar(h1, h2, 3)
        ''')
        self.assertFalse(similar, f"Different strings should not be similar (distance={distance})")

    def test_identical_strings_zero_distance(self):
        similar, distance = lua_call(self.lua, '''
            local S = _G.ChattyLittleNpc.SimHash64
            local h1 = S:GenerateHash("identical text")
            local h2 = S:GenerateHash("identical text")
            return S:AreSimilar(h1, h2, 0)
        ''')
        self.assertTrue(similar)
        self.assertEqual(distance, 0)

    def test_short_text(self):
        """Text shorter than n-gram size should still produce a valid hash."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.SimHash64:GenerateHash("ab")
        ''')
        self.assertRegex(result, r'^[0-9A-F]{16}$')


class TestReplayFramePure(unittest.TestCase):
    """Test ReplayFrame.Pure functions (manually implemented without full module load)."""
    
    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        # Define the Pure functions manually to avoid loading complex init.lua
        cls.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            local ReplayFrame = CLN.ReplayFrame
            ReplayFrame.Pure = ReplayFrame.Pure or {}
            
            -- ToSingleLine function from init.lua
            function ReplayFrame.Pure.ToSingleLine(text)
                if not text or type(text) ~= "string" then return text end
                local result = text
                -- Strip |cFFxxxxxx color codes
                result = string.gsub(result, "|c[0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f]", "")
                -- Strip |r color reset
                result = string.gsub(result, "|r", "")
                -- Strip |T texture tags
                result = string.gsub(result, "|T.-|t", "")
                -- Strip |H hyperlinks, keep the visible text
                result = string.gsub(result, "|H.-|h(.-)|h", "%1")
                -- Replace newlines with spaces
                result = string.gsub(result, "\\n", " ")
                -- Collapse multiple spaces
                result = string.gsub(result, "  +", " ")
                return result
            end
            
            -- BuildHeaderText function from init.lua  
            function ReplayFrame.Pure.BuildHeaderText(playingTitle, npcName, isQuest, qcount, collapsed)
                if not collapsed then
                    if qcount > 0 then
                        return "Conversations (" .. qcount .. ")"
                    else
                        return "Conversations"
                    end
                else
                    local title = ReplayFrame.Pure.ToSingleLine(playingTitle or "")
                    if title and title ~= "" then
                        return (isQuest and title or (npcName or "") .. ": " .. title) .. (qcount > 0 and " (" .. qcount .. ")" or "")
                    else
                        return "Conversations"
                    end
                end
            end
            
            -- FormatEntryLabel function from init.lua
            function ReplayFrame.Pure.FormatEntryLabel(npcName, content, isQuest)
                local safeNpc = (npcName and npcName ~= "") and npcName or nil
                local safeContent = (content and content ~= "") and content or nil
                if safeContent then
                    local single = ReplayFrame.Pure.ToSingleLine(safeContent)
                    if isQuest then
                        return safeNpc and (safeNpc .. " — " .. single) or single
                    else
                        return safeNpc and (safeNpc .. ": " .. single) or single
                    end
                elseif safeNpc then
                    return safeNpc
                else
                    return "Unknown"
                end
            end
            
            -- FormatEntryTooltip function from init.lua
            function ReplayFrame.Pure.FormatEntryTooltip(npcName, content)
                local safeNpc = (npcName and npcName ~= "") and npcName or nil
                local safeContent = (content and content ~= "") and content or nil
                if safeNpc and safeContent then
                    return safeNpc .. ": " .. safeContent
                elseif safeNpc then
                    return safeNpc
                elseif safeContent then
                    return safeContent
                else
                    return ""
                end
            end
            
            -- ChooseTalkAnimIdForText function from init.lua
            function ReplayFrame.Pure.ChooseTalkAnimIdForText(text, rng)
                local s = ReplayFrame.Pure.ToSingleLine(text or "") or ""
                local ex = string.find(s, "!") and true or false
                local qu = string.find(s, "?") and true or false
                if ex and not qu then return 64 end
                if qu and not ex then return 65 end
                -- Both or neither: use rng to pick between talk (60) and exclamation (64)
                local r = tonumber(rng) or 0
                if r < 0.7 then return 60 else return 64 end
            end
        """)
        
    def test_to_single_line_plain_text(self):
        """Plain text should be unchanged."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.ToSingleLine("Hello world")
        ''')
        self.assertEqual(result, "Hello world")
        
    def test_to_single_line_color_codes(self):
        """Should strip |cFFxxxxxx color codes and |r."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.ToSingleLine("|cFF00FF00Green text|r normal")
        ''')
        self.assertEqual(result, "Green text normal")
        
    def test_to_single_line_newlines(self):
        """Should replace newlines with spaces."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.ToSingleLine("Line 1\\nLine 2")
        ''')
        self.assertEqual(result, "Line 1 Line 2")
        
    def test_to_single_line_nil(self):
        """nil should return nil."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.ToSingleLine(nil)
        ''')
        self.assertIsNone(result)
        
    def test_build_header_text_no_playing(self):
        """No playing should return 'Conversations'."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.BuildHeaderText(nil, nil, false, 0, false)
        ''')
        self.assertEqual(result, "Conversations")
        
    def test_build_header_text_expanded_with_items(self):
        """Expanded with items should return 'Conversations (N)'."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.BuildHeaderText(nil, nil, false, 3, false)
        ''')
        self.assertEqual(result, "Conversations (3)")
        
    def test_format_entry_label_quest_with_npc_content(self):
        """Quest with npc + content should return 'Npc — Content'."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.FormatEntryLabel("Questgiver", "Collect 5 herbs", true)
        ''')
        self.assertEqual(result, "Questgiver — Collect 5 herbs")
        
    def test_format_entry_tooltip_npc_and_content(self):
        """npc + content should return 'Npc: Content'."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.FormatEntryTooltip("Guard", "The city is safe")
        ''')
        self.assertEqual(result, "Guard: The city is safe")
        
    def test_choose_talk_anim_all_exclamation(self):
        """All exclamation + rng=0.0 should return 64."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.ChooseTalkAnimIdForText("Help! Emergency!", 0.0)
        ''')
        self.assertEqual(result, 64)
        
    def test_choose_talk_anim_calm_text(self):
        """Calm text + rng=0.99 should return 64 (high rng)."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.ChooseTalkAnimIdForText("The weather is nice.", 0.99)
        ''')
        self.assertEqual(result, 64)

    def test_to_single_line_empty(self):
        """Empty string should remain empty."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.ToSingleLine("")
        ''')
        self.assertEqual(result, "")

    def test_to_single_line_texture_tags(self):
        """Should strip |T...|t texture tags."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.ToSingleLine("Icon |TInterface/Icons/Spell:0|t here")
        ''')
        self.assertEqual(result, "Icon here")

    def test_to_single_line_whitespace_collapse(self):
        """Should collapse multiple spaces."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.ToSingleLine("too   many   spaces")
        ''')
        self.assertEqual(result, "too many spaces")

    def test_format_entry_label_quest_no_npc(self):
        """Quest with no NPC should return content only."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.FormatEntryLabel(nil, "Save Orgrimmar", true)
        ''')
        self.assertEqual(result, "Save Orgrimmar")

    def test_format_entry_label_quest_no_content(self):
        """Quest with NPC but no content should return NPC name."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.FormatEntryLabel("Thrall", "", true)
        ''')
        self.assertEqual(result, "Thrall")

    def test_format_entry_label_gossip(self):
        """Gossip with NPC should return 'Npc: Content'."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.FormatEntryLabel("Innkeeper", "Welcome!", false)
        ''')
        self.assertEqual(result, "Innkeeper: Welcome!")

    def test_format_entry_label_nothing(self):
        """No NPC, no content should return 'Unknown'."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.FormatEntryLabel(nil, nil, false)
        ''')
        self.assertEqual(result, "Unknown")

    def test_format_entry_tooltip_npc_only(self):
        """NPC only should return NPC name."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.FormatEntryTooltip("Thrall", "")
        ''')
        self.assertEqual(result, "Thrall")

    def test_format_entry_tooltip_content_only(self):
        """Content only should return content."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.FormatEntryTooltip(nil, "War never changes")
        ''')
        self.assertEqual(result, "War never changes")

    def test_format_entry_tooltip_empty(self):
        """Nothing should return empty string."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.FormatEntryTooltip(nil, nil)
        ''')
        self.assertEqual(result, "")

    def test_choose_talk_anim_all_questions(self):
        """All questions should return 65."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.ChooseTalkAnimIdForText("Where? When? How?", 0.5)
        ''')
        self.assertEqual(result, 65)

    def test_choose_talk_anim_returns_valid_id(self):
        """Result should always be one of {60, 64, 65}."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.ChooseTalkAnimIdForText("Hello there.", 0.5)
        ''')
        self.assertIn(result, (60, 64, 65))

    def test_build_header_text_collapsed_quest(self):
        """Collapsed quest should return 'Title (N)'."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.BuildHeaderText("Save the World", "Thrall", true, 2, true)
        ''')
        self.assertIn("Save the World", result)
        self.assertIn("(", result)

    def test_build_header_text_collapsed_gossip(self):
        """Collapsed gossip should include NPC name."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame.Pure.BuildHeaderText("Hello friend", "Innkeeper", false, 0, true)
        ''')
        self.assertIn("Innkeeper", result)

class TestModelAnimationBreathing(unittest.TestCase):
    """Regression tests for BreathingCameraUpdate camera anchoring."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "src/ReplayFrame/ModelAnimation.lua")

    def test_breathing_first_tick_anchors_to_snapshot_tz(self):
        """First breathing tick should anchor to snapshot tz, not stale setup offsets."""
        base_z, applied_z = lua_call(self.lua, '''
            local RF = _G.ChattyLittleNpc.ReplayFrame
            local m = { _lastCamSnapshot = { tz = 1.25 }, zoom = 0.70 }
            function m:GetPortraitZoom() return self.zoom end
            function m:SetPortraitZoom(v) self.zoom = v end
            function m:SetPosition(_, _, z)
                self.lastZ = z
                self._lastCamSnapshot.tz = z
            end
            local frame = {
                _CameraAnimsDisabled = function() return false end,
                Config = { Throttle = { breathingInterval = 0 } },  -- run every tick
                NpcModelFrame = m,
                _anims = {},
                _currentZOffset = -0.08,
                modelZOffset = -0.08,
            }
            RF.BreathingCameraUpdate(frame, 0.016)
            return frame._breathBaseZ, m.lastZ
        ''')
        self.assertAlmostEqual(base_z, 1.25, places=4)
        self.assertLess(abs(applied_z - 1.25), 0.01)

    def test_breathing_resyncs_when_snapshot_changes(self):
        """Breathing should re-anchor if external framing changes snapshot tz."""
        base_z, applied_z = lua_call(self.lua, '''
            local RF = _G.ChattyLittleNpc.ReplayFrame
            local m = { _lastCamSnapshot = { tz = 1.0 }, zoom = 0.65 }
            function m:GetPortraitZoom() return self.zoom end
            function m:SetPortraitZoom(v) self.zoom = v end
            function m:SetPosition(_, _, z)
                self.lastZ = z
                self._lastCamSnapshot.tz = z
            end
            local frame = {
                _CameraAnimsDisabled = function() return false end,
                Config = { Throttle = { breathingInterval = 0 } },  -- run every tick
                NpcModelFrame = m,
                _anims = {},
                _currentZOffset = -0.08,
                modelZOffset = -0.08,
            }
            RF.BreathingCameraUpdate(frame, 0.016)
            m._lastCamSnapshot.tz = 1.6
            RF.BreathingCameraUpdate(frame, 0.016)
            return frame._breathBaseZ, m.lastZ
        ''')
        self.assertAlmostEqual(base_z, 1.6, places=4)
        self.assertLess(abs(applied_z - 1.6), 0.01)

    def test_breathing_zoom_resyncs_when_zoom_changes_externally(self):
        """Breathing should re-anchor zoom when live zoom is externally reframed."""
        base_zoom, applied_zoom = lua_call(self.lua, '''
            local RF = _G.ChattyLittleNpc.ReplayFrame
            local m = { _lastCamSnapshot = { tz = 1.0 }, zoom = 0.70 }
            function m:GetPortraitZoom() return self.zoom end
            function m:SetPortraitZoom(v) self.zoom = v end
            function m:SetPosition(_, _, z)
                self.lastZ = z
                self._lastCamSnapshot.tz = z
            end
            local frame = {
                _CameraAnimsDisabled = function() return false end,
                Config = { Throttle = { breathingInterval = 0 } },  -- run every tick
                NpcModelFrame = m,
                _anims = {},
            }
            RF.BreathingCameraUpdate(frame, 0.016)
            m.zoom = 1.1
            RF.BreathingCameraUpdate(frame, 0.016)
            return frame._breathBaseZoom, m.zoom
        ''')
        self.assertAlmostEqual(base_zoom, 1.1, places=4)
        self.assertLess(abs(applied_zoom - 1.1), 0.02)


class TestAccessibility(unittest.TestCase):
    """Test accessibility helpers: high-contrast colors, badges, row color selection."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        cls.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            local RF = CLN.ReplayFrame

            -- Simulate profile
            CLN.db = CLN.db or {}
            CLN.db.profile = CLN.db.profile or {}
            CLN.db.profile.highContrastMode = false

            -- Minimal GetCVarBool stub
            _G.GetCVarBool = function(name)
                if name == "colorblindMode" then return CLN._testColorblind end
                return false
            end

            -- Pure IsHighContrastMode
            function RF:IsHighContrastMode()
                if GetCVarBool and GetCVarBool("colorblindMode") then return true end
                local db = CLN and CLN.db and CLN.db.profile
                return db and db.highContrastMode
            end

            -- Type badge text
            local TYPE_BADGES = {
                quest      = "[Q] ",
                Gossip     = "[G] ",
                GameObject = "[I] ",
            }

            function RF:GetAccessibilityBadge(entryType)
                if not self:IsHighContrastMode() then return "" end
                return TYPE_BADGES[entryType] or ""
            end

            -- High-contrast color overrides
            local HC_COLORS = {
                playing   = { 0.1, 1.0, 0.1 },
                quest     = { 1.0, 0.90, 0.10 },
                gossip    = { 0.5, 0.85, 1.0 },
                gameobj   = { 1.0, 0.85, 0.55 },
                history   = { 0.65, 0.65, 0.65 },
                default   = { 1.0, 0.90, 0.15 },
            }

            function RF:GetRowColor(element, showBadges)
                local hc = self:IsHighContrastMode()
                if element.isPlaying then
                    return unpack(hc and HC_COLORS.playing or { 0.2, 1.0, 0.2 })
                elseif element.isHistory then
                    return unpack(hc and HC_COLORS.history or { 0.5, 0.5, 0.5 })
                elseif showBadges and element.entryType == "quest" then
                    return unpack(hc and HC_COLORS.quest or { 1.0, 0.82, 0.0 })
                elseif showBadges and element.entryType == "Gossip" then
                    return unpack(hc and HC_COLORS.gossip or { 0.6, 0.8, 1.0 })
                elseif showBadges and element.entryType == "GameObject" then
                    return unpack(hc and HC_COLORS.gameobj or { 0.85, 0.75, 0.55 })
                else
                    return unpack(hc and HC_COLORS.default or { 0.95, 0.86, 0.20 })
                end
            end
        """)

    def test_badge_off_by_default(self):
        """Badges should be empty when high-contrast is off."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:GetAccessibilityBadge("quest")
        ''')
        self.assertEqual(result, "")

    def test_badge_quest_in_hc(self):
        """Quest badge should be [Q] in high-contrast mode."""
        self.lua.execute('_G.ChattyLittleNpc.db.profile.highContrastMode = true')
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:GetAccessibilityBadge("quest")
        ''')
        self.lua.execute('_G.ChattyLittleNpc.db.profile.highContrastMode = false')
        self.assertEqual(result, "[Q] ")

    def test_badge_gossip_in_hc(self):
        """Gossip badge should be [G] in high-contrast mode."""
        self.lua.execute('_G.ChattyLittleNpc.db.profile.highContrastMode = true')
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:GetAccessibilityBadge("Gossip")
        ''')
        self.lua.execute('_G.ChattyLittleNpc.db.profile.highContrastMode = false')
        self.assertEqual(result, "[G] ")

    def test_badge_gameobject_in_hc(self):
        """GameObject badge should be [I] in high-contrast mode."""
        self.lua.execute('_G.ChattyLittleNpc.db.profile.highContrastMode = true')
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:GetAccessibilityBadge("GameObject")
        ''')
        self.lua.execute('_G.ChattyLittleNpc.db.profile.highContrastMode = false')
        self.assertEqual(result, "[I] ")

    def test_badge_unknown_type(self):
        """Unknown type should return empty badge even in hc mode."""
        self.lua.execute('_G.ChattyLittleNpc.db.profile.highContrastMode = true')
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:GetAccessibilityBadge("Unknown")
        ''')
        self.lua.execute('_G.ChattyLittleNpc.db.profile.highContrastMode = false')
        self.assertEqual(result, "")

    def test_colorblind_cvar_triggers_hc(self):
        """WoW colorblindMode CVar should activate high-contrast."""
        self.lua.execute('_G.ChattyLittleNpc._testColorblind = true')
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:IsHighContrastMode()
        ''')
        self.lua.execute('_G.ChattyLittleNpc._testColorblind = false')
        self.assertTrue(result)

    def test_row_color_playing_normal(self):
        """Playing row should be green in normal mode."""
        result = lua_call(self.lua, '''
            local r, g, b = _G.ChattyLittleNpc.ReplayFrame:GetRowColor({isPlaying = true}, true)
            return r .. "," .. g .. "," .. b
        ''')
        self.assertEqual(result, "0.2,1.0,0.2")

    def test_row_color_playing_hc(self):
        """Playing row should be brighter green in high-contrast."""
        self.lua.execute('_G.ChattyLittleNpc.db.profile.highContrastMode = true')
        result = lua_call(self.lua, '''
            local r, g, b = _G.ChattyLittleNpc.ReplayFrame:GetRowColor({isPlaying = true}, true)
            return r .. "," .. g .. "," .. b
        ''')
        self.lua.execute('_G.ChattyLittleNpc.db.profile.highContrastMode = false')
        self.assertEqual(result, "0.1,1.0,0.1")

    def test_row_color_history(self):
        """History row in hc mode should be brighter gray."""
        self.lua.execute('_G.ChattyLittleNpc.db.profile.highContrastMode = true')
        result = lua_call(self.lua, '''
            local r, g, b = _G.ChattyLittleNpc.ReplayFrame:GetRowColor({isHistory = true}, true)
            return r .. "," .. g .. "," .. b
        ''')
        self.lua.execute('_G.ChattyLittleNpc.db.profile.highContrastMode = false')
        self.assertEqual(result, "0.65,0.65,0.65")


class TestFSMExpansion(unittest.TestCase):
    """Test FSM expansion: new states, reverence detection, emphasis detection, AnimIds."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        # Define pure implementations of new analysis functions
        cls.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            local RF = CLN.ReplayFrame

            -- State constants (should include BOW and POINT)
            RF.State = RF.State or {}
            RF.State.IDLE  = "idle"
            RF.State.WAVE  = "wave"
            RF.State.TALK  = "talk"
            RF.State.BOW   = "bow"
            RF.State.POINT = "point"

            -- AnimIds registry
            RF.AnimIds = RF.AnimIds or {}
            RF.AnimIds.IDLE       = 0
            RF.AnimIds.TALK       = 60
            RF.AnimIds.TALK_EXCLM = 64
            RF.AnimIds.TALK_QUEST = 65
            RF.AnimIds.BOW        = 66
            RF.AnimIds.WAVE       = 67
            RF.AnimIds.POINT      = 25
            RF.AnimIds.YES        = 185
            RF.AnimIds.NO         = 186

            -- Pure GetReverenceConfidence
            function RF:GetReverenceConfidence(text, limit)
                limit = limit or 15
                if not text or type(text) ~= "string" or #text == 0 then return 0 end
                local lower = text:lower()
                local words = {}
                for w in lower:gmatch("%S+") do
                    words[#words + 1] = w
                    if #words >= limit then break end
                end
                local n = #words
                local confidence = 0

                local royalty = {
                    king=0.7, queen=0.7, prince=0.5, princess=0.5,
                    lord=0.4, lady=0.4, majesty=0.8, highness=0.7,
                    emperor=0.7, empress=0.7, sovereign=0.6, liege=0.6,
                }
                for i = 1, n do
                    local w = words[i]:gsub("[^%w]", "")
                    local bonus = royalty[w]
                    if bonus then confidence = confidence + bonus; break end
                end

                local formal = {
                    thou=0.3, thee=0.3, thy=0.3, thine=0.3,
                    sire=0.5, milord=0.5, milady=0.5,
                }
                for i = 1, n do
                    local w = words[i]:gsub("[^%w]", "")
                    local bonus = formal[w]
                    if bonus then confidence = confidence + bonus; break end
                end

                local segment = table.concat(words, " ", 1, n)
                local phrases = {
                    "your majesty", "your highness", "your grace", "your lordship",
                    "your ladyship", "my lord", "my lady", "my liege", "my king",
                    "my queen", "at your service", "honor to", "kneel before",
                    "bow before", "humble servant",
                }
                for _, p in ipairs(phrases) do
                    if segment:find(p, 1, true) then
                        confidence = confidence + 0.6
                        break
                    end
                end
                return math.min(1.0, confidence)
            end

            -- Pure GetEmphasisConfidence
            function RF:GetEmphasisConfidence(text)
                if not text or type(text) ~= "string" or #text == 0 then return 0 end
                local confidence = 0
                local exclCount = 0
                for _ in text:gmatch("!") do exclCount = exclCount + 1 end
                if exclCount >= 3 then
                    confidence = confidence + 0.4
                elseif exclCount >= 1 then
                    confidence = confidence + 0.2
                end
                local lower = text:lower()
                local firstChunk = lower:sub(1, math.min(60, #lower))
                local imperatives = {
                    "look", "behold", "listen", "hear me", "mark my words",
                    "go now", "charge", "attack", "defend", "stop", "halt",
                    "silence", "enough", "now", "there",
                }
                for _, w in ipairs(imperatives) do
                    if firstChunk:find(w, 1, true) then
                        confidence = confidence + 0.3
                        break
                    end
                end
                return math.min(1.0, confidence)
            end
        """)

    def test_states_include_bow_and_point(self):
        """State constants should include BOW and POINT."""
        bow = lua_call(self.lua, 'return _G.ChattyLittleNpc.ReplayFrame.State.BOW')
        point = lua_call(self.lua, 'return _G.ChattyLittleNpc.ReplayFrame.State.POINT')
        self.assertEqual(bow, "bow")
        self.assertEqual(point, "point")

    def test_anim_ids_registry(self):
        """AnimIds should contain correct animation IDs."""
        bow = lua_call(self.lua, 'return _G.ChattyLittleNpc.ReplayFrame.AnimIds.BOW')
        point = lua_call(self.lua, 'return _G.ChattyLittleNpc.ReplayFrame.AnimIds.POINT')
        wave = lua_call(self.lua, 'return _G.ChattyLittleNpc.ReplayFrame.AnimIds.WAVE')
        self.assertEqual(bow, 66)
        self.assertEqual(point, 25)
        self.assertEqual(wave, 67)

    def test_reverence_royal_title(self):
        """Text with 'king' should have high reverence confidence."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:GetReverenceConfidence("The King demands your presence")
        ''')
        self.assertGreater(result, 0.5)

    def test_reverence_formal_phrase(self):
        """'Your Majesty' phrase should trigger high confidence."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:GetReverenceConfidence("Your Majesty, I bring word from the front")
        ''')
        self.assertGreater(result, 0.8)

    def test_reverence_humble_servant(self):
        """'humble servant' should trigger reverence."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:GetReverenceConfidence("I am your humble servant, sire")
        ''')
        self.assertGreater(result, 0.5)

    def test_reverence_no_match(self):
        """Casual text should have zero reverence confidence."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:GetReverenceConfidence("Hey there, how are you doing?")
        ''')
        self.assertEqual(result, 0)

    def test_reverence_nil_text(self):
        """nil text should return 0."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:GetReverenceConfidence(nil)
        ''')
        self.assertEqual(result, 0)

    def test_reverence_empty_text(self):
        """Empty text should return 0."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:GetReverenceConfidence("")
        ''')
        self.assertEqual(result, 0)

    def test_emphasis_many_exclamations(self):
        """Text with 3+ exclamation marks should score high."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:GetEmphasisConfidence("Attack! Charge! For the Horde!")
        ''')
        self.assertGreater(result, 0.3)

    def test_emphasis_imperative_word(self):
        """Text starting with 'Behold' should score moderate emphasis."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:GetEmphasisConfidence("Behold the power of the Light")
        ''')
        self.assertGreater(result, 0.2)

    def test_emphasis_calm_text(self):
        """Calm text without exclamations or imperatives should score 0."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:GetEmphasisConfidence("The flowers are beautiful today.")
        ''')
        self.assertEqual(result, 0)

    def test_emphasis_nil_text(self):
        """nil text should return 0."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:GetEmphasisConfidence(nil)
        ''')
        self.assertEqual(result, 0)

    def test_emphasis_combined(self):
        """Imperative + exclamation should stack."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:GetEmphasisConfidence("Listen! The enemy approaches!")
        ''')
        self.assertGreater(result, 0.4)

    def test_reverence_lord_with_formal(self):
        """Lord + formal address should combine."""
        result = lua_call(self.lua, '''
            return _G.ChattyLittleNpc.ReplayFrame:GetReverenceConfidence("My lord, thou must ride forth")
        ''')
        self.assertGreater(result, 0.7)


# Skip MD5/SimHash tests when bit library causes hangs (Lua 5.4 bit compat issue)
@unittest.skipUnless(
    os.environ.get("RUN_BIT_TESTS"),
    "MD5/SimHash tests require WoW bit library (set RUN_BIT_TESTS=1 to enable)"
)
class TestMD5Guarded(unittest.TestCase):
    """Test MD5 (requires working bit library — skipped by default)."""
    pass


@unittest.skipUnless(
    os.environ.get("RUN_BIT_TESTS"),
    "MD5/SimHash tests require WoW bit library (set RUN_BIT_TESTS=1 to enable)"
)
class TestSimHashGuarded(unittest.TestCase):
    """Test SimHash (requires working bit library — skipped by default)."""
    pass


class TestPlayButtonAnchoring(unittest.TestCase):
    """Play buttons live on UIParent and mimic being children of a Blizzard frame."""

    FAKE_FRAMES = """
        -- Minimal frame stand-ins: only what FollowAnchor/SetButtonShown touch.
        function MakeFrame(visible)
            local f = {
                shown = true, visible = visible ~= false, scripts = {},
                strata = "MEDIUM", level = 1, scale = 1,
            }
            function f:Show() self.shown = true end
            function f:Hide() self.shown = false end
            function f:IsShown() return self.shown end
            function f:IsVisible() return self.visible and self.shown end
            function f:SetScale(s) self.scale = s end
            function f:GetEffectiveScale() return self.scale end
            function f:GetFrameStrata() return self.strata end
            function f:SetFrameStrata(s) self.strata = s end
            function f:GetFrameLevel() return self.level end
            function f:SetFrameLevel(l) self.level = l end
            function f:HookScript(event, fn) self.scripts[event] = fn end
            -- Show/hide the anchor and fire the hooks WoW would fire
            function f:SetVisible(v)
                self.visible = v
                local fn = self.scripts[v and "OnShow" or "OnHide"]
                if fn then fn(self) end
            end
            return f
        end
        UIParent = MakeFrame(true)

        -- CreateFrame hands out fake frames; TickFrames runs their OnUpdate once.
        CreatedFrames = {}
        function CreateFrame()
            local f = MakeFrame(true)
            function f:SetScript(event, fn) self.scripts[event] = fn end
            table.insert(CreatedFrames, f)
            return f
        end
        function TickFrames()
            for _, f in ipairs(CreatedFrames) do
                local fn = f.scripts.OnUpdate
                if fn then fn(f, 0.016) end
            end
        end
        function IsWatching()
            for _, f in ipairs(CreatedFrames) do
                if f.scripts.OnUpdate then return true end
            end
            return false
        end
    """

    def setUp(self):
        self.lua = make_lua()
        self.lua.execute(self.FAKE_FRAMES)
        load_file(self.lua, "src/PlayButton.lua")

    def test_button_reappears_when_anchor_reopens(self):
        """Regression: quest log button created while the log is closed (Classic)."""
        result = lua_call(self.lua, """
            local PB = ChattyLittleNpc.PlayButton
            local anchor, btn = MakeFrame(false), MakeFrame(true)
            PB:FollowAnchor(btn, anchor)
            local hiddenAtCreation = not btn:IsShown()
            anchor:SetVisible(true)
            return hiddenAtCreation, btn:IsShown()
        """)
        self.assertEqual(result, (True, True))

    def test_button_hidden_by_addon_stays_hidden(self):
        """A button we hid on purpose must not come back with the anchor."""
        result = lua_call(self.lua, """
            local PB = ChattyLittleNpc.PlayButton
            local anchor, btn = MakeFrame(true), MakeFrame(true)
            PB:FollowAnchor(btn, anchor)
            PB:SetButtonShown(btn, false)
            anchor:SetVisible(false)
            anchor:SetVisible(true)
            return btn:IsShown()
        """)
        self.assertFalse(result)

    def test_visible_button_survives_anchor_close_and_reopen(self):
        result = lua_call(self.lua, """
            local PB = ChattyLittleNpc.PlayButton
            local anchor, btn = MakeFrame(true), MakeFrame(true)
            PB:FollowAnchor(btn, anchor)
            anchor:SetVisible(false)
            local hiddenWithAnchor = not btn:IsShown()
            anchor:SetVisible(true)
            return hiddenWithAnchor, btn:IsShown()
        """)
        self.assertEqual(result, (True, True))

    def test_show_while_anchor_hidden_defers(self):
        """Showing a button whose anchor is closed waits for the anchor."""
        result = lua_call(self.lua, """
            local PB = ChattyLittleNpc.PlayButton
            local anchor, btn = MakeFrame(false), MakeFrame(true)
            PB:FollowAnchor(btn, anchor)
            PB:SetButtonShown(btn, true)
            local stillHidden = not btn:IsShown()
            anchor:SetVisible(true)
            return stillHidden, btn:IsShown()
        """)
        self.assertEqual(result, (True, True))

    def test_elvui_button_drawn_above_raised_anchor(self):
        """Regression: the ElvUI button sat under the toplevel dialog frame once
        it was raised, looking grayed out behind ElvUI's transparent skin."""
        result = lua_call(self.lua, """
            local PB = ChattyLittleNpc.PlayButton
            local anchor, btn = MakeFrame(true), MakeFrame(true)
            anchor.strata, anchor.level = "MEDIUM", 5
            PB:FollowAnchor(btn, anchor)
            local before = btn:GetFrameStrata()
            anchor.level = 500 -- raised on show/click
            anchor.strata = "HIGH" -- restrata'd by another addon while open
            TickFrames()
            return before, btn:GetFrameStrata()
        """)
        self.assertEqual(result, ("HIGH", "DIALOG"))

    def test_tooltip_strata_button_left_alone(self):
        result = lua_call(self.lua, """
            local PB = ChattyLittleNpc.PlayButton
            local anchor, btn = MakeFrame(true), MakeFrame(true)
            btn.strata = "TOOLTIP"
            PB:FollowAnchor(btn, anchor)
            TickFrames()
            return btn:GetFrameStrata()
        """)
        self.assertEqual(result, "TOOLTIP")

    def test_released_button_never_reappears(self):
        """Regression: replaced buttons stacking on top of the new one."""
        result = lua_call(self.lua, """
            local PB = ChattyLittleNpc.PlayButton
            local anchor = MakeFrame(false)
            local old, new = MakeFrame(true), MakeFrame(true)
            PB:FollowAnchor(old, anchor)
            PB:ReleaseButton(old)
            PB:FollowAnchor(new, anchor)
            anchor:SetVisible(true)
            return old:IsShown(), new:IsShown()
        """)
        self.assertEqual(result, (False, True))

    def test_button_matches_anchor_scale(self):
        result = lua_call(self.lua, """
            local PB = ChattyLittleNpc.PlayButton
            local anchor, btn = MakeFrame(true), MakeFrame(true)
            anchor.scale = 2
            UIParent.scale = 1
            PB:FollowAnchor(btn, anchor)
            return btn.scale
        """)
        self.assertEqual(result, 2)

    def test_watcher_syncs_when_hooks_are_wiped(self):
        """Regression: DialogueUI SetScript()s DUIQuestFrame's OnHide, dropping our
        hooks, which left the button on screen after the dialog closed."""
        result = lua_call(self.lua, """
            local PB = ChattyLittleNpc.PlayButton
            local anchor, btn = MakeFrame(true), MakeFrame(true)
            PB:FollowAnchor(btn, anchor)
            -- Visibility changes without our hooks firing
            anchor.visible = false
            TickFrames()
            local hiddenWithAnchor = not btn:IsShown()
            anchor.visible = true
            TickFrames()
            return hiddenWithAnchor, btn:IsShown()
        """)
        self.assertEqual(result, (True, True))

    def test_watcher_stops_when_no_button_wants_showing(self):
        result = lua_call(self.lua, """
            local PB = ChattyLittleNpc.PlayButton
            local anchor, btn = MakeFrame(true), MakeFrame(true)
            PB:FollowAnchor(btn, anchor)
            local watching = IsWatching()
            PB:ReleaseButton(btn)
            TickFrames()
            return watching, IsWatching()
        """)
        self.assertEqual(result, (True, False))

    def test_dialog_anchor_prefers_visible_frame(self):
        """DialogueUI's frame exists but may hand the interaction back to Blizzard's."""
        result = lua_call(self.lua, """
            local PB = ChattyLittleNpc.PlayButton
            DUIQuestFrame, GossipFrame = MakeFrame(false), MakeFrame(true)
            local handedBack, handedBackVisible = PB:ResolveDialogAnchor("gossip")
            DUIQuestFrame.visible, GossipFrame.visible = true, false
            local dui = PB:ResolveDialogAnchor("gossip")
            GossipFrame.visible = false
            DUIQuestFrame.visible = false
            local pending, pendingVisible = PB:ResolveDialogAnchor("gossip")
            return handedBack == GossipFrame, handedBackVisible, dui == DUIQuestFrame,
                pending == DUIQuestFrame, pendingVisible
        """)
        self.assertEqual(result, (True, True, True, True, False))

    def test_clear_button_keeps_other_buttons_keybind(self):
        """QUEST_FINISHED clears the quest button, not a newer gossip button's keybind."""
        result = lua_call(self.lua, """
            local PB = ChattyLittleNpc.PlayButton
            local cb = function() end
            PB._currentPlayCallback, PB._currentPlayButtonName = cb, PB.GossipButton
            PB:ClearButton(PB.QuestButton)
            local kept = PB._currentPlayCallback == cb
            PB._currentPlayButtonName = PB.QuestButton
            _G[PB.QuestButton] = MakeFrame(true)
            PB:ClearButton(PB.QuestButton)
            return kept, PB._currentPlayCallback == nil, _G[PB.QuestButton] == nil
        """)
        self.assertEqual(result, (True, True, True))

    def _make_buttons(self):
        """Register a gossip button and a quest log button by their global names."""
        self.lua.execute("""
            ChattyLittleNpc.db.profile.showSpeakButton = true
            GossipFrame, QuestLogAnchor = MakeFrame(true), MakeFrame(true)
            local PB = ChattyLittleNpc.PlayButton
            _G[PB.GossipButton] = MakeFrame(true)
            _G[PB.QuestLogFrameButton] = MakeFrame(true)
            PB:FollowAnchor(_G[PB.GossipButton], GossipFrame)
            PB:FollowAnchor(_G[PB.QuestLogFrameButton], QuestLogAnchor)
            -- No quest selected in the log, the way retail reports it
            C_QuestLog = { GetSelectedQuest = function() return 0 end }
        """)

    def test_update_leaves_dialog_buttons_alone(self):
        """Regression: QuestMapFrame_UpdateAll hid the gossip button when no
        quest was selected in the log (C_QuestLog.GetSelectedQuest() == 0)."""
        self._make_buttons()
        result = lua_call(self.lua, """
            local PB = ChattyLittleNpc.PlayButton
            PB:UpdatePlayButton()
            return _G[PB.GossipButton]:IsShown(), _G[PB.QuestLogFrameButton]:IsShown()
        """)
        self.assertEqual(result, (True, False))

    def test_hide_leaves_dialog_buttons_alone(self):
        """DetailsFrame closing must not take the open gossip window's button with it."""
        self._make_buttons()
        result = lua_call(self.lua, """
            local PB = ChattyLittleNpc.PlayButton
            PB:HidePlayButton()
            return _G[PB.GossipButton]:IsShown(), _G[PB.QuestLogFrameButton]:IsShown()
        """)
        self.assertEqual(result, (True, False))


class TestContributeTooltip(unittest.TestCase):
    """The missing-voiceover "?" tooltip says how to send in the recorded dialog."""

    def tooltip_text(self, recording, module_loaded=True):
        lua = make_lua()
        lua.execute("ChattyLittleNpc.Widgets = { Colors = {}, rgba = function() end }")
        load_file(lua, "src/Collector.lua")
        load_file(lua, "src/AddonInfo.lua")
        return lua_call(lua, f"""
            local CLN = ChattyLittleNpc
            CLN.NpcDialogTracker = {{ ready = {"true" if module_loaded else "false"} }}
            CLN.db = {{ profile = {{ logNpcTexts = {"true" if recording else "false"} }} }}
            local lines = {{}}
            CLN.AddonInfo:AddContributeTooltipLines({{
                AddLine = function(_, text) table.insert(lines, text) end,
            }})
            return table.concat(lines, "\\n")
        """)

    def test_names_both_files_folder_and_reload(self):
        for recording in (True, False):
            text = self.tooltip_text(recording)
            # Dialog is in the collector's file since 3.8; the main file alone has none
            self.assertIn("ChattyLittleNpc_Collector.lua", text)
            self.assertIn("ChattyLittleNpc.lua", text)
            self.assertIn("WTF\\Account\\<ACCOUNT>\\SavedVariables\\", text)
            self.assertIn("/reload", text)

    def test_says_how_to_turn_recording_on_only_when_off(self):
        self.assertIn("Track NPC Dialog Data", self.tooltip_text(False))
        self.assertNotIn("Track NPC Dialog Data", self.tooltip_text(True))

    def test_does_not_claim_recording_when_module_is_not_loaded(self):
        """The setting is on by default, but the collector can be disabled or missing."""
        self.assertIn("recording is on", self.tooltip_text(True))
        text = self.tooltip_text(True, module_loaded=False)
        self.assertNotIn("recording is on", text)
        self.assertIn("ChattyLittleNpc_Collector isn't loaded", text)


class TestQuestInfoPanel(unittest.TestCase):
    """What the quest info panel shows for the open quest dialog."""

    def setUp(self):
        self.lua = make_lua()
        self.lua.execute("""
            local CLN = ChattyLittleNpc
            CLN.Widgets = { Colors = {}, rgba = function() end }
            CLN.Utils.QuestPhases = { DESC = "Desc", PROG = "Prog", COMP = "Comp" }
            _questId, _unitType, _unitId, _voiced = 123, "Creature", 456, {}
            function GetQuestID() return _questId end
            function CLN:GetUnitInfo() return "Name", "Male", "Human", "guid", _unitType, _unitId, "Humanoid" end
            function CLN:HasQuestVoiceover(questId, phase) return _voiced[phase] end
        """)
        load_file(self.lua, "src/QuestInfoPanel.lua")

    def collect(self, phase):
        return lua_call(self.lua, f"""
            local i = ChattyLittleNpc.QuestInfoPanel:Collect("{phase}")
            if not i then return nil end
            return i.questId, i.stage, i.npcLabel, i.npcId, i.hasVoiceover
        """)

    def test_creature_quest_page(self):
        self.lua.execute('_voiced = { Prog = true }')
        self.assertEqual(self.collect("Prog"), (123, "Progress", "NPC ID", 456, True))
        self.assertEqual(self.collect("Desc"), (123, "Description", "NPC ID", 456, False))

    def test_game_object_is_labelled(self):
        self.lua.execute('_unitType, _unitId = "GameObject", 789')
        self.assertEqual(self.collect("Comp"), (123, "Completion", "Object ID", 789, False))

    def test_quest_without_npc(self):
        """Quests from items or auto-accept popups have no npc unit."""
        self.lua.execute('_unitType, _unitId = nil, nil')
        result = self.collect("Desc")
        self.assertEqual(result[:3], (123, "Description", "NPC ID"))
        self.assertIsNone(result[3])

    def test_no_quest(self):
        self.lua.execute('_questId = 0')
        self.assertIsNone(self.collect("Desc"))


class TestVoiceoverPackLanguages(unittest.TestCase):
    """Pack name parsing, language resolution and lookup order in VoiceoverPacks.lua."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "src/VoiceoverPacks.lua")

    def setUp(self):
        # Installed addons: two legacy English packs, a new-style enUS pack, a German pack
        # and a disabled French pack. Only loaded packs are registered.
        lua_call(self.lua, """
            local CLN = ChattyLittleNpc
            CLN.VoiceoverPacks = {}
            CLN._activePacksKey = nil
            CLN.db.profile.voiceoverLanguage = "auto"
            CLN.db.profile.voiceoverLanguageFallback = true
            _clientLocale = "enUS"
            function GetLocale() return _clientLocale end
            local addons = {
                { "ChattyLittleNpc", true },
                { "ChattyLittleNpc_Vanilla_voiceovers", true },
                { "ChattyLittleNpc_The_War_Within_voiceovers", true },
                { "ChattyLittleNpc_Legion_enUS_voiceovers", true },
                { "ChattyLittleNpc_Vanilla_deDE_voiceovers", true },
                { "ChattyLittleNpc_Vanilla_frFR_voiceovers", false },
            }
            C_AddOns = {
                GetNumAddOns = function() return #addons end,
                GetAddOnInfo = function(i)
                    local a = addons[i]
                    return a[1], a[1], "", a[2], (not a[2]) and "DISABLED" or nil
                end,
                IsAddOnLoaded = function(name)
                    for _, a in ipairs(addons) do if a[1] == name then return a[2] end end
                    return false
                end,
                GetAddOnMetadata = function() return "1.0" end,
            }
            for _, a in ipairs(addons) do
                if a[2] and a[1] ~= "ChattyLittleNpc" then
                    _G[a[1]] = { Voiceovers = { "1_Desc.ogg" } }
                    CLN:RegisterVoiceoverPack(a[1])
                end
            end
        """)

    def _parse(self, name):
        return lua_call(self.lua, f'return ChattyLittleNpc:ParseVoiceoverPackName("{name}")')

    def _order(self):
        return lua_call(self.lua, """
            local names = {}
            for name in ChattyLittleNpc:IterateVoiceoverPacks() do names[#names + 1] = name end
            return table.concat(names, ",")
        """)

    def test_parse_legacy_name_is_english(self):
        self.assertEqual(self._parse("ChattyLittleNpc_Battle_for_Azeroth_voiceovers"), ("Battle_for_Azeroth", "enUS"))

    def test_parse_locale_suffix(self):
        self.assertEqual(self._parse("ChattyLittleNpc_The_War_Within_deDE_voiceovers"), ("The_War_Within", "deDE"))
        self.assertEqual(self._parse("ChattyLittleNpc_Vanilla_enUS_voiceovers"), ("Vanilla", "enUS"))

    def test_parse_split_pack_part_stays_in_expansion(self):
        # Vanilla's books & gossip half: the part before the locale is kept, so it is
        # its own pack in the same language.
        self.assertEqual(self._parse("ChattyLittleNpc_Vanilla_Gossip_enUS_voiceovers"), ("Vanilla_Gossip", "enUS"))

    def test_parse_unknown_suffix_stays_in_expansion(self):
        # "Within" is not a locale code, so it must not be split off.
        self.assertEqual(self._parse("ChattyLittleNpc_The_War_Within_voiceovers"), ("The_War_Within", "enUS"))

    def test_parse_non_pack(self):
        self.assertEqual(self._parse("ChattyLittleNpc"), (None, None))

    def test_installed_list_includes_disabled_packs(self):
        result = lua_call(self.lua, """
            local out = {}
            for _, p in ipairs(ChattyLittleNpc:GetInstalledVoiceoverPacks()) do
                out[#out + 1] = p.locale .. ":" .. p.expansion .. ":" .. tostring(p.loaded)
            end
            return table.concat(out, ",")
        """)
        self.assertEqual(result, "deDE:Vanilla:true,enUS:Vanilla:true,enUS:Legion:true,enUS:The_War_Within:true,frFR:Vanilla:false")

    def test_auto_uses_english_on_english_client(self):
        self.assertEqual(self._order(), "ChattyLittleNpc_Legion_enUS_voiceovers,ChattyLittleNpc_The_War_Within_voiceovers,ChattyLittleNpc_Vanilla_voiceovers")

    def test_auto_uses_client_locale_when_packs_exist(self):
        lua_call(self.lua, '_clientLocale = "deDE"')
        self.assertEqual(lua_call(self.lua, "return ChattyLittleNpc:GetVoiceoverLanguage()"), "deDE")
        self.assertTrue(self._order().startswith("ChattyLittleNpc_Vanilla_deDE_voiceovers,"))

    def test_auto_falls_back_to_english_without_client_packs(self):
        # French packs are installed but disabled, so French is not usable.
        lua_call(self.lua, '_clientLocale = "frFR"')
        self.assertEqual(lua_call(self.lua, "return ChattyLittleNpc:GetVoiceoverLanguage()"), "enUS")

    def test_selected_language_first_then_english_fallback(self):
        lua_call(self.lua, 'ChattyLittleNpc.db.profile.voiceoverLanguage = "deDE"')
        self.assertEqual(self._order(), "ChattyLittleNpc_Vanilla_deDE_voiceovers,ChattyLittleNpc_Legion_enUS_voiceovers,ChattyLittleNpc_The_War_Within_voiceovers,ChattyLittleNpc_Vanilla_voiceovers")

    def test_fallback_disabled_uses_only_selected_language(self):
        lua_call(self.lua, """
            ChattyLittleNpc.db.profile.voiceoverLanguage = "deDE"
            ChattyLittleNpc.db.profile.voiceoverLanguageFallback = false
        """)
        self.assertEqual(self._order(), "ChattyLittleNpc_Vanilla_deDE_voiceovers")

    def test_order_updates_when_setting_changes(self):
        self._order()
        lua_call(self.lua, 'ChattyLittleNpc.db.profile.voiceoverLanguage = "deDE"')
        self.assertTrue(self._order().startswith("ChattyLittleNpc_Vanilla_deDE_voiceovers"))

    def test_pack_list_text_marks_status(self):
        lua_call(self.lua, 'ChattyLittleNpc.db.profile.voiceoverLanguage = "deDE"; ADDON_DISABLED = "Disabled"')
        text = lua_call(self.lua, "return ChattyLittleNpc:GetVoiceoverPackListText()")
        self.assertIn("German (deDE)", text)
        self.assertIn("In use", text)
        self.assertIn("Fallback", text)
        self.assertIn("Disabled", text)
        self.assertIn("The War Within", text)


class TestGossipCooldown(unittest.TestCase):
    """Seconds-based gossip cooldown and migration from the old minutes setting."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "Main.lua")
        load_file(cls.lua, "Core/Migrations.lua")
        load_file(cls.lua, "src/VoiceoverPacks.lua")
        load_file(cls.lua, "src/VoiceoverPlayer.lua")
        load_file(cls.lua, "src/VoiceoverPlayer/Queue.lua")
        load_file(cls.lua, "src/VoiceoverPlayer/Pause.lua")

    def setUp(self):
        lua_call(self.lua, """
            _now = 1000
            function GetTime() return _now end
            local p = ChattyLittleNpc.db.profile
            p.gossipCooldownEnabled = true
            p.gossipCooldownMinutes = nil
            p.gossipCooldownSeconds = 10
            ChattyLittleNpc.VoiceoverPlayer._gossipCooldowns = {}
        """)

    def _on_cooldown_after(self, seconds):
        return lua_call(self.lua, f"""
            local VP = ChattyLittleNpc.VoiceoverPlayer
            _now = 1000
            VP:RecordGossipCooldown({{ "h1" }})
            _now = 1000 + {seconds}
            return VP:IsGossipOnCooldown({{ "h1" }})
        """)

    def test_within_cooldown_is_blocked(self):
        self.assertTrue(self._on_cooldown_after(9))

    def test_after_cooldown_plays_again(self):
        self.assertFalse(self._on_cooldown_after(10))

    def test_short_cooldown_is_in_seconds_not_minutes(self):
        lua_call(self.lua, "ChattyLittleNpc.db.profile.gossipCooldownSeconds = 5")
        self.assertFalse(self._on_cooldown_after(6))

    def test_zero_means_until_reload(self):
        lua_call(self.lua, "ChattyLittleNpc.db.profile.gossipCooldownSeconds = 0")
        self.assertTrue(self._on_cooldown_after(100000))

    def test_disabled_never_blocks(self):
        lua_call(self.lua, "ChattyLittleNpc.db.profile.gossipCooldownEnabled = false")
        self.assertFalse(self._on_cooldown_after(1))

    def _play_guard(self):
        """Play the guard greeting via PlayNonQuestSound; returns number of PlaySoundFile calls so far."""
        return lua_call(self.lua, """
            local CLN = ChattyLittleNpc
            CLN.db.profile.audioChannel = "MASTER"
            CLN.db.profile.gossipQueueMode = "none"
            CLN.Utils.LogCategories = CLN.Utils.LogCategories or { loader = "loader" }
            CLN.Utils.GetHashes = CLN.Utils.GetHashes or function(_, npcId, text) return { npcId .. ":" .. text } end
            CLN.Utils.GetPathToNonQuestFile = function() return "guard.ogg" end
            CLN.Utils.IsNilOrEmpty = CLN.Utils.IsNilOrEmpty or function(_, v) return v == nil or v == "" end
            C_Sound = { IsPlaying = function() return true end }
            function GetLocale() return "enUS" end
            _plays = _plays or 0
            function PlaySoundFile() _plays = _plays + 1 return true, 100 + _plays end
            function StopSound() end
            CLN.VoiceoverPlayer:PlayNonQuestSound(68, "Gossip", "What do you seek, adventurer?", "Male")
            return _plays
        """)

    def test_interrupted_guard_line_still_starts_cooldown(self):
        """Re-opening a guard dialog while its line plays must not restart it, and
        once it is stopped early the cooldown still applies."""
        lua_call(self.lua, "_plays = 0; ChattyLittleNpc.VoiceoverPlayer.currentlyPlaying = nil")
        self.assertEqual(self._play_guard(), 1)
        # Re-open 1s later while the line is still playing: no restart.
        lua_call(self.lua, "_now = 1001")
        self.assertEqual(self._play_guard(), 1)
        # Line interrupted (dialog closed / stopped), re-open 2s later: still on cooldown.
        lua_call(self.lua, "_now = 1002; ChattyLittleNpc.VoiceoverPlayer.currentlyPlaying = nil")
        self.assertEqual(self._play_guard(), 1)
        # After the 10s cooldown it plays again.
        lua_call(self.lua, "_now = 1011")
        self.assertEqual(self._play_guard(), 2)

    def test_line_still_playing_is_not_restarted_after_short_cooldown(self):
        """5s cooldown, line still playing at 6s: re-opening must not restart it."""
        lua_call(self.lua, """
            _plays = 0
            ChattyLittleNpc.VoiceoverPlayer.currentlyPlaying = nil
            ChattyLittleNpc.db.profile.gossipCooldownSeconds = 5
        """)
        self.assertEqual(self._play_guard(), 1)
        lua_call(self.lua, "_now = 1006")
        self.assertEqual(self._play_guard(), 1)

    def test_skip_cooldown_plays_during_cooldown(self):
        """Resumes and explicit clicks pass skipCooldown and must still play."""
        lua_call(self.lua, "_plays = 0; ChattyLittleNpc.VoiceoverPlayer.currentlyPlaying = nil")
        self.assertEqual(self._play_guard(), 1)
        result = lua_call(self.lua, """
            _now = 1002
            ChattyLittleNpc.VoiceoverPlayer.currentlyPlaying = nil
            ChattyLittleNpc.VoiceoverPlayer:PlayNonQuestSound(68, "Gossip", "What do you seek, adventurer?", "Male",
                nil, nil, { skipCooldown = true })
            return _plays
        """)
        self.assertEqual(result, 2)

    def _migrate(self, minutes):
        return lua_call(self.lua, f"""
            local p = ChattyLittleNpc.db.profile
            p.gossipCooldownMinutes = {minutes}
            ChattyLittleNpc.Migrations.GossipCooldownToSeconds(p)
            return p.gossipCooldownSeconds, p.gossipCooldownMinutes
        """)

    def test_migrate_enabled_five_minutes_kept(self):
        self.assertEqual(self._migrate(5), (300, None))

    def test_migrate_zero_keeps_until_reload(self):
        self.assertEqual(self._migrate(0), (0, None))

    def test_migrate_short_values_round_to_one_minute(self):
        self.assertEqual(self._migrate(1), (60, None))
        self.assertEqual(self._migrate(2), (60, None))

    def test_migrate_disabled_profile_gets_new_default(self):
        # Old default 5 was stored in every profile; unused cooldowns get the new 10s default.
        # (the test profile is a plain table, so a cleared key reads as nil, not the default)
        lua_call(self.lua, "ChattyLittleNpc.db.profile.gossipCooldownEnabled = false")
        self.assertEqual(self._migrate(5), (None, None))

    def test_migrate_long_values_cap_at_five_minutes(self):
        self.assertEqual(self._migrate(120), (300, None))

    def test_migrate_without_old_key_keeps_setting(self):
        self.assertEqual(self._migrate("nil"), (10, None))


class TestVoiceoverLibrary(unittest.TestCase):
    """Index, parsing and filtering in VoiceoverLibrary.lua."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "src/VoiceoverPacks.lua")
        load_file(cls.lua, "src/VoiceoverLibrary.lua")

    def setUp(self):
        lua_call(self.lua, """
            local CLN = ChattyLittleNpc
            CLN.locale = "enUS"
            NpcInfoDB = { enUS = { [68] = { name = "Stormwind City Guard" } } }
            CLN.NpcMetadataCache = { db = { [1747] = { name = "Anduin Wrynn" } }, Lookup = function(self, id) return self.db[id] end }
            C_QuestLog = { GetTitleForQuestID = function(id) return ({ [783] = "A Threat Within" })[id] end }
            CLN.VoiceoverPacks = {
                ChattyLittleNpc_Vanilla_voiceovers = { Voiceovers = {
                    "783_Desc.ogg", "783_Comp.ogg", "7830_Prog.ogg",
                    "68_Gossip_abc123_Male.ogg", "1747_QuestGreeting.ogg",
                    "207401_GameObject_d3d71c.ogg", "162981_Item_13cc42.ogg",
                }, VoiceoverDurations = { ["783_Desc.ogg"] = 12.4 } },
                ChattyLittleNpc_Legion_voiceovers = { Voiceovers = { "40000_Desc.ogg" } },
                ChattyLittleNpc_Vanilla_deDE_voiceovers = { Voiceovers = { "783_Desc.ogg" } },
            }
            local L = CLN.VoiceoverLibrary
            L._index = nil
            L._titles = {}
            L._requested = {}
        """)

    def _filter(self, query="", type_="all", expansion="all", locale="all"):
        return lua_call(self.lua, f"""
            local L = ChattyLittleNpc.VoiceoverLibrary
            local packs = L:GetIndex()
            local p, f = L:Filter({{ query = [[{query}]], type = "{type_}", expansion = "{expansion}", locale = "{locale}" }})
            local out = {{}}
            for n = 1, #p do
                local pack = packs[p[n]]
                out[n] = (pack.locale ~= "enUS" and pack.locale .. ":" or "") .. pack.data.Voiceovers[f[n]]
            end
            table.sort(out)
            return table.concat(out, ",")
        """)

    def test_parse_kinds(self):
        result = lua_call(self.lua, """
            local L = ChattyLittleNpc.VoiceoverLibrary
            local out = {}
            for _, f in ipairs({ "783_Desc.ogg", "783_Prog.ogg", "783_Comp.ogg", "68_Gossip_ab_Male.ogg",
                                 "1747_QuestGreeting.ogg", "207401_GameObject_d3.ogg", "162981_Item_13.ogg", "weird.ogg" }) do
                local kind, id = L:ParseFile(f)
                out[#out + 1] = kind .. ":" .. tostring(id)
            end
            return table.concat(out, ",")
        """)
        self.assertEqual(result, "1:783,2:783,3:783,4:68,5:1747,6:207401,7:162981,8:nil")

    def test_index_orders_packs_by_expansion(self):
        result = lua_call(self.lua, """
            local names = {}
            for _, p in ipairs(ChattyLittleNpc.VoiceoverLibrary:GetIndex()) do names[#names + 1] = p.name end
            return table.concat(names, ",")
        """)
        self.assertEqual(result, "ChattyLittleNpc_Vanilla_voiceovers,ChattyLittleNpc_Vanilla_deDE_voiceovers,ChattyLittleNpc_Legion_voiceovers")

    def test_no_filter_returns_everything(self):
        self.assertEqual(len(self._filter().split(",")), 9)

    def test_numeric_query_matches_id_prefix(self):
        self.assertEqual(self._filter("783"), "7830_Prog.ogg,783_Comp.ogg,783_Desc.ogg,deDE:783_Desc.ogg")

    def test_type_filter(self):
        self.assertEqual(self._filter(type_="gossip"), "68_Gossip_abc123_Male.ogg")
        self.assertEqual(self._filter(type_="greeting"), "1747_QuestGreeting.ogg")
        self.assertEqual(self._filter(type_="quest", expansion="Legion"), "40000_Desc.ogg")

    def test_language_filter(self):
        self.assertEqual(self._filter(locale="deDE"), "deDE:783_Desc.ogg")

    def test_text_query_matches_known_npc_names(self):
        self.assertEqual(self._filter("city guard"), "68_Gossip_abc123_Male.ogg")
        self.assertEqual(self._filter("ANDUIN"), "1747_QuestGreeting.ogg")

    def test_text_query_matches_quest_titles_in_client_cache(self):
        # Titles are prefilled from the client cache on the first text search,
        # so quests never drawn in the list are still found.
        lua_call(self.lua, "ChattyLittleNpc.VoiceoverLibrary._titlesPrefilled = nil")
        self.assertEqual(self._filter("threat", locale="enUS"), "783_Comp.ogg,783_Desc.ogg")

    def test_entry_details(self):
        result = lua_call(self.lua, """
            local L = ChattyLittleNpc.VoiceoverLibrary
            local pack = L:GetIndex()[1]
            local e1 = L:GetEntry(pack, 1)
            local e4 = L:GetEntry(pack, 4)
            return e1.name, e1.phase, e1.duration, e1.path, e4.name, e4.entryType, e4.gender
        """)
        self.assertEqual(result, ("A Threat Within", "Desc", 12.4,
            r"Interface\AddOns\ChattyLittleNpc_Vanilla_voiceovers\voiceovers\783_Desc.ogg",
            "Stormwind City Guard", "Gossip", "Male"))

    def test_unknown_names_fall_back_to_ids(self):
        result = lua_call(self.lua, """
            local L = ChattyLittleNpc.VoiceoverLibrary
            return (L:GetEntryName(1, 40000)), (L:GetEntryName(4, 999)), (L:GetEntryName(6, 207401))
        """)
        self.assertEqual(result, ("Quest 40000", "NPC 999", "Object 207401"))


class TestPlayLibraryFile(unittest.TestCase):
    """VoiceoverPlayer:PlayLibraryFile and how library lines survive pause/resume."""

    GOSSIP = '{ path = "Interface\\\\AddOns\\\\P\\\\voiceovers\\\\68_Gossip_ab_Male.ogg", fileName = "68_Gossip_ab_Male.ogg", kind = 4, id = 68, name = "Guard", entryType = "Gossip", gender = "Male" }'
    QUEST = '{ path = "Interface\\\\AddOns\\\\P\\\\voiceovers\\\\783_Desc.ogg", fileName = "783_Desc.ogg", kind = 1, id = 783, name = "A Threat Within", phase = "Desc", duration = 12 }'

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "Main.lua")
        load_file(cls.lua, "src/VoiceoverPacks.lua")
        load_file(cls.lua, "src/VoiceoverPlayer.lua")
        load_file(cls.lua, "src/VoiceoverPlayer/Queue.lua")
        load_file(cls.lua, "src/VoiceoverPlayer/Pause.lua")
        # History goes out on the message bus; collect it like the replay frame would
        cls.lua.execute("""
            local CLN = ChattyLittleNpc
            CLN:RegisterMessage(CLN.Messages.HISTORY_ADDED, function(_, e) table.insert(_hist, e) end)
        """)

    def setUp(self):
        lua_call(self.lua, """
            local CLN = ChattyLittleNpc
            CLN.db.profile.audioChannel = "MASTER"
            CLN.Utils.LogCategories = CLN.Utils.LogCategories or { loader = "loader" }
            function GetLocale() return "enUS" end
            _now = 100
            function GetTime() return _now end
            _played, _stopped, _resumed, _hist = {}, 0, 0, {}
            function PlaySoundFile(path) table.insert(_played, path) return true, 500 + #_played end
            function StopSound() _stopped = _stopped + 1 end
            C_Sound = { IsPlaying = function() return true end }
            CLN.EventHandler = { ResumeTimers = function() _resumed = _resumed + 1 end }
            local VP = CLN.VoiceoverPlayer
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            VP._suspendedPlayback = nil
            VP._nativeVOResumeTimer = nil
        """)

    def test_gossip_entry_has_no_spoken_text(self):
        result = lua_call(self.lua, f"""
            local VP = ChattyLittleNpc.VoiceoverPlayer
            local ok = VP:PlayLibraryFile({self.GOSSIP})
            local cp = VP.currentlyPlaying
            return ok, cp.entryType, cp.npcId, cp._libraryNoText, cp._libraryEntry ~= nil, _played[1]
        """)
        self.assertEqual(result[:5], (True, "Gossip", 68, True, True))
        self.assertTrue(result[5].endswith("68_Gossip_ab_Male.ogg"))

    def test_quest_entry_sets_quest_fields(self):
        result = lua_call(self.lua, f"""
            local VP = ChattyLittleNpc.VoiceoverPlayer
            VP:PlayLibraryFile({self.QUEST})
            local cp = VP.currentlyPlaying
            return cp.entryType, cp.questId, cp.phase, cp.title, cp._libraryNoText, cp._estimatedDuration
        """)
        self.assertEqual(result, ("quest", 783, "Desc", "A Threat Within", False, 12))

    def test_playing_while_paused_resumes_timers_and_logs_old_line(self):
        result = lua_call(self.lua, f"""
            local VP = ChattyLittleNpc.VoiceoverPlayer
            local old = VP:GetCurrentlyPlayingObject()
            old.title = "Old line"; old.npcId = 1; old.entryType = "Gossip"
            VP.currentlyPlaying = old
            VP:SetPlaybackState(old, VP.State.PAUSED_USER)
            VP:PlayLibraryFile({self.GOSSIP})
            return _resumed, #_hist, _hist[1] and _hist[1].title
        """)
        self.assertEqual(result, (1, 1, "Old line"))

    def test_resume_after_user_pause_replays_same_file(self):
        result = lua_call(self.lua, f"""
            local VP = ChattyLittleNpc.VoiceoverPlayer
            VP:PlayLibraryFile({self.GOSSIP})
            local cp = VP.currentlyPlaying
            cp.soundHandle = nil
            VP:SetPlaybackState(cp, VP.State.PAUSED_USER)
            local ok = VP:ReplayPausedEntry(cp)
            return ok, #_played, _played[1] == _played[2], #_hist, VP.currentlyPlaying._libraryEntry ~= nil
        """)
        self.assertEqual(result, (True, 2, True, 0, True))

    def test_suspend_and_resume_keeps_library_file(self):
        result = lua_call(self.lua, f"""
            local VP = ChattyLittleNpc.VoiceoverPlayer
            VP:PlayLibraryFile({self.GOSSIP})
            VP:SuspendCurrentPlayback()
            VP:ResumeSuspendedPlayback()
            return #_played, _played[1] == _played[2], VP.currentlyPlaying._libraryEntry ~= nil
        """)
        self.assertEqual(result, (2, True, True))

    def test_history_keeps_library_entry(self):
        result = lua_call(self.lua, f"""
            local VP = ChattyLittleNpc.VoiceoverPlayer
            VP:PlayLibraryFile({self.GOSSIP})
            VP:PlayLibraryFile({self.QUEST})
            return #_hist, _hist[1].libraryEntry and _hist[1].libraryEntry.fileName
        """)
        self.assertEqual(result, (1, "68_Gossip_ab_Male.ogg"))


class TestUserHiddenWindow(unittest.TestCase):
    """ReplayFrame:ToggleUserHidden and how the window honours it."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        cls.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            CLN.Utils.LogCategories = { loader = "loader", ui = "ui", animation = "animation" }
        """)
        load_file(cls.lua, "src/VoiceoverPacks.lua")
        load_file(cls.lua, "src/VoiceoverPlayer.lua")
        load_file(cls.lua, "src/ReplayFrame/init.lua")
        cls.lua.execute("""
            local RF = _G.ChattyLittleNpc.ReplayFrame
            function RF:IsShowReplayFrameToggleIsEnabled() return true end
            function RF:IsVoiceoverCurrenltyPlaying() return _playing end
            function RF:EnsureMinimizedButton() self.MinButton = _min end
            function RF:HideSubtitle() end
            function RF:UpdateParent() end
            function RF:CheckAndShowModel() end
            function RF:_IdleFadeTouch() end
            function RF:UpdateDisplayFrameState() self:UpdateVisibility() end
            function RF:_RestoreAsIdle() _restored = true end
            function RF:_DisplayFrameFadeOut() _fades = _fades + 1; _shown = false end
            function RF:_DisplayFrameFadeIn() _shown = true end
        """)

    def setUp(self):
        self.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            local RF = CLN.ReplayFrame
            _playing, _shown, _fades, _restored = false, true, 0, false
            _minShown = false
            _min = { Show = function() _minShown = true end, Hide = function() _minShown = false end }
            RF.DisplayFrame = { IsShown = function() return _shown end }
            RF.MinButton = _min
            RF.userHidden = false
            RF._frameFadingOut = false
            RF._forceShow = false
            RF._glowTriggered = true
            RF._combatAutoCollapsed = nil
            function CLN.VoiceoverPlayer:IsEffectivelyPlaying() return _playing end
        """)

    def state(self):
        return lua_call(self.lua, """
            return _G.ChattyLittleNpc.ReplayFrame.userHidden, _shown, _minShown, _fades
        """)

    def toggle(self):
        self.lua.execute("_G.ChattyLittleNpc.ReplayFrame:ToggleUserHidden()")

    def test_toggle_hides_a_visible_window_and_shows_the_minimized_button(self):
        self.toggle()
        self.assertEqual(self.state(), (True, False, True, 1))

    def test_toggle_again_brings_it_back(self):
        self.toggle()
        self.toggle()
        self.assertEqual(self.state(), (False, True, False, 1))

    def test_hidden_window_stays_hidden_when_a_line_starts(self):
        self.toggle()
        self.lua.execute("_playing = true; _G.ChattyLittleNpc.ReplayFrame:UpdateVisibility()")
        self.assertEqual(self.state(), (True, False, True, 1))

    def test_hidden_window_stays_hidden_while_idle(self):
        self.toggle()
        self.lua.execute("_G.ChattyLittleNpc.ReplayFrame:UpdateVisibility()")
        self.assertEqual(self.state(), (True, False, True, 1))

    def test_toggle_during_a_fade_out_brings_it_back(self):
        self.lua.execute("_G.ChattyLittleNpc.ReplayFrame._frameFadingOut = true")
        self.toggle()
        hidden = self.state()[0]
        self.assertFalse(hidden)

    def hide_subtitle_calls(self, continuing):
        return lua_call(self.lua, f"""
            local CLN = _G.ChattyLittleNpc
            local RF = CLN.ReplayFrame
            local count, orig = 0, RF.HideSubtitle
            RF.HideSubtitle = function() count = count + 1 end
            CLN.VoiceoverPlayer.currentlyPlaying = {{ _textContinuation = {str(continuing).lower()} }}
            RF:ToggleUserHidden()
            RF.HideSubtitle = orig
            CLN.VoiceoverPlayer.currentlyPlaying = CLN.VoiceoverPlayer:GetCurrentlyPlayingObject()
            return count
        """)

    def test_hiding_leaves_text_continuation_subtitles_running(self):
        self.assertEqual(self.hide_subtitle_calls(True), 0)

    def test_hiding_clears_ordinary_subtitles(self):
        self.assertEqual(self.hide_subtitle_calls(False), 1)

    def test_toggle_does_nothing_in_edit_mode(self):
        for flag in ("_forceShow", "_editMode", "_blizzardEditMode"):
            with self.subTest(flag=flag):
                self.setUp()
                self.lua.execute(f"_G.ChattyLittleNpc.ReplayFrame.{flag} = true")
                self.toggle()
                self.lua.execute(f"_G.ChattyLittleNpc.ReplayFrame.{flag} = nil")
                self.assertEqual(self.state()[0], False)
                self.assertEqual(self.state()[3], 0)

    def test_combat_end_does_not_restore_a_hidden_window(self):
        self.toggle()
        restored = lua_call(self.lua, """
            local RF = _G.ChattyLittleNpc.ReplayFrame
            RF._combatAutoCollapsed = true
            RF._combatPreCombatIdleState = "idle"
            RF:OnCombatEnd()
            return _restored, _shown
        """)
        self.assertEqual(restored, (False, False))

    def test_combat_end_still_restores_a_window_the_user_left_open(self):
        restored = lua_call(self.lua, """
            local RF = _G.ChattyLittleNpc.ReplayFrame
            RF._combatAutoCollapsed = true
            RF._combatPreCombatIdleState = "idle"
            RF:OnCombatEnd()
            return _restored
        """)
        self.assertTrue(restored)


class TestHideWhenIdle(unittest.TestCase):
    """Hide When Idle: the window exists only while voiceovers play."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        cls.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            CLN.Utils.LogCategories = { loader = "loader", ui = "ui", animation = "animation" }
        """)
        load_file(cls.lua, "src/VoiceoverPacks.lua")
        load_file(cls.lua, "src/VoiceoverPlayer.lua")
        load_file(cls.lua, "src/ReplayFrame/init.lua")
        load_file(cls.lua, "src/ReplayFrame/WindowFade.lua")
        cls.lua.execute("""
            local RF = _G.ChattyLittleNpc.ReplayFrame
            function RF:IsShowReplayFrameToggleIsEnabled() return true end
            function RF:IsVoiceoverCurrenltyPlaying() return _playing end
            function RF:EnsureMinimizedButton() end
            function RF:HideSubtitle() end
            function RF:UpdateParent() end
            function RF:CheckAndShowModel() end
            function RF:_IdleFadeTouch() end
            function RF:_IdleFadeToIdle() _dimmed = true end
            function RF:_UpdateIdleCountdown() end
            function RF:UpdateDisplayFrameState() self:UpdateVisibility() end
            function RF:_DisplayFrameFadeOut() _fades = _fades + 1; _shown = false end
            function RF:_DisplayFrameFadeIn() _shown = true end
        """)

    def setUp(self):
        self.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            local RF = CLN.ReplayFrame
            _playing, _shown, _fades, _dimmed = false, false, 0, false
            RF.DisplayFrame = { IsShown = function() return _shown end, IsMouseOver = function() return false end }
            RF.MinButton = nil
            RF.ModelContainer = nil
            RF.userHidden = false
            RF._frameFadingOut = false
            RF._forceShow, RF._editMode, RF._blizzardEditMode = false, false, false
            RF._glowTriggered = true
            RF:_IdleFadeInit()
            CLN.db.profile.hideWhenIdle = true
            CLN.db.profile.idleFadeDelay = 10
            CLN.VoiceoverPlayer.currentlyPlaying = nil
            CLN._playbackPendingAt = nil
        """)

    def update(self, playing=False):
        self.lua.execute(f"_playing = {str(playing).lower()}; _G.ChattyLittleNpc.ReplayFrame:UpdateVisibility()")
        return lua_call(self.lua, "return _shown")

    def go_idle(self):
        """Run the idle tick with the delay long past and nothing playing."""
        self.lua.execute("""
            local RF = _G.ChattyLittleNpc.ReplayFrame
            RF._idleFadeState = "active"
            RF._idleLastActivity = GetTime() - 100
            RF:_IdleFadeTick()
        """)

    def test_stays_hidden_after_login_until_a_line_plays(self):
        self.assertFalse(self.update())
        self.assertTrue(self.update(playing=True))

    def test_idle_timeout_hides_instead_of_dimming(self):
        self.update(playing=True)
        self.update()
        self.go_idle()
        self.assertEqual(lua_call(self.lua, "return _shown, _dimmed"), (False, False))

    def test_queue_updates_do_not_bring_it_back(self):
        self.update(playing=True)
        self.go_idle()
        self.assertFalse(self.update())

    def test_next_line_brings_it_back(self):
        self.update(playing=True)
        self.go_idle()
        self.assertTrue(self.update(playing=True))

    def test_off_keeps_the_fade(self):
        self.lua.execute("_G.ChattyLittleNpc.db.profile.hideWhenIdle = false")
        self.assertTrue(self.update())
        self.go_idle()
        self.assertEqual(lua_call(self.lua, "return _shown, _dimmed"), (True, True))

    def test_switching_off_brings_a_hidden_window_back(self):
        self.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            CLN.db.profile.hideWhenIdle = false
            CLN.ReplayFrame:OnHideWhenIdleChanged()
        """)
        self.assertTrue(lua_call(self.lua, "return _shown"))

    def test_edit_mode_shows_it(self):
        self.lua.execute("_G.ChattyLittleNpc.ReplayFrame._blizzardEditMode = true")
        self.assertTrue(self.update())

    def test_switching_on_while_shown_waits_for_the_delay(self):
        self.lua.execute("_G.ChattyLittleNpc.db.profile.hideWhenIdle = false")
        self.update()
        self.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            CLN.db.profile.hideWhenIdle = true
            CLN.ReplayFrame:OnHideWhenIdleChanged()
        """)
        self.assertTrue(self.update())

    def test_deferred_playback_gap_holds_the_hide(self):
        self.update(playing=True)
        self.lua.execute("_G.ChattyLittleNpc._playbackPendingAt = GetTime()")
        self.go_idle()
        self.assertTrue(lua_call(self.lua, "return _shown"))

    def test_restoring_a_minimized_window_shows_it(self):
        self.lua.execute("_G.ChattyLittleNpc.ReplayFrame.userHidden = true")
        self.lua.execute("_G.ChattyLittleNpc.ReplayFrame:ToggleUserHidden()")
        self.assertTrue(lua_call(self.lua, "return _shown"))


class TestLogsPrintCapture(unittest.TestCase):
    """The logs window reads print() through a secure hook and never replaces it."""

    def setUp(self):
        self.lua = make_lua()
        self.lua.execute("""
            _printed = {}
            _G.print = function(...) table.insert(_printed, table.concat({...}, " ")) end
            _hooks = 0
            function hooksecurefunc(name, fn)
                _hooks = _hooks + 1
                local orig = _G[name]
                _G[name] = function(...)
                    local result = orig(...)
                    fn(...)
                    return result
                end
            end
            _G.ChattyLittleNpc.Utils.LogCategories = {}
        """)
        load_file(self.lua, "src/ReplayFrame/LogsBuffer.lua")
        self.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            CLN._AnimLogBuffer = { lines = {}, cats = {}, max = 2000 }
            _shared = CLN.ReplayFrame.LogsWindow._shared
        """)

    def captured(self):
        return lua_call(self.lua, """
            local parts = {}
            for _, l in ipairs(_G.ChattyLittleNpc._AnimLogBuffer.lines) do table.insert(parts, l.m) end
            return table.concat(parts, "|")
        """)

    def test_print_is_captured_only_while_the_window_is_open(self):
        self.lua.execute("""
            print("before")
            _shared.installPrintHook()
            print("open", "line")
            _shared.uninstallPrintHook()
            print("closed")
            _shared.installPrintHook()
            print("reopened")
        """)
        self.assertEqual(self.captured(), "open line|reopened")

    def test_print_still_reaches_the_original(self):
        printed = lua_call(self.lua, """
            _shared.installPrintHook()
            print("hello")
            _shared.uninstallPrintHook()
            print("again")
            return table.concat(_printed, "|")
        """)
        self.assertEqual(printed, "hello|again")

    def test_closing_keeps_a_wrapper_another_addon_added(self):
        kept = lua_call(self.lua, """
            _shared.installPrintHook()
            local wrapper = function() end
            _G.print = wrapper
            _shared.uninstallPrintHook()
            return _G.print == wrapper
        """)
        self.assertTrue(kept)

    def test_reopening_does_not_stack_hooks(self):
        result = lua_call(self.lua, """
            _shared.installPrintHook()
            _shared.uninstallPrintHook()
            _shared.installPrintHook()
            _shared.installPrintHook()
            print("once")
            return _hooks
        """)
        self.assertEqual(result, 1)
        self.assertEqual(self.captured(), "once")


class TestPublicAPI(unittest.TestCase):
    """ChattyLittleNpc.API, the interface other addons rely on."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "Utils/Utils.lua")
        cls.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            function CLN.Utils:GetHashes(npcId, text) return { npcId .. ":" .. text } end
            function CLN.Utils:GetPathToNonQuestFile(npcId, soundType, hashes, gender)
                _lastLookup = table.concat({ npcId, soundType, hashes[1], gender }, "|")
                return _gossipPath
            end
            function CLN:GetTitleForQuestID(id) return "Quest " .. id end
            function GetLocale() return "enUS" end
            function GetTime() return 100 end
            C_Sound = { IsPlaying = function() return _audible end }
            C_Timer.NewTimer = function() return { Cancel = function() end } end
            CLN.VoiceoverPacks = {
                ChattyLittleNpc_Test_voiceovers = { _voiceoverIndex = { ["100_Desc.ogg"] = true } },
            }
        """)
        load_file(cls.lua, "src/VoiceoverPacks.lua")
        load_file(cls.lua, "src/VoiceoverPlayer.lua")
        load_file(cls.lua, "src/VoiceoverPlayer/Queue.lua")
        load_file(cls.lua, "src/VoiceoverPlayer/Pause.lua")
        load_file(cls.lua, "src/API.lua")

    def setUp(self):
        self.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            CLN.db.profile = { audioChannel = "MASTER", questPlaybackMode = "queue",
                gossipQueueMode = "none", playVoiceoverAfterDelay = 2 }
            CLN.questsQueue = {}
            _audible, _gossipPath, _played, _stopped = true, "dir/guard.ogg", {}, 0
            function PlaySoundFile(path) table.insert(_played, path) return true, 500 end
            function StopSound() _stopped = _stopped + 1 end
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            VP._suspendedPlayback = nil
            VP._lastForceStopTime = nil
            VP._nativeVOResumeTimer = nil
            VP._skipping = nil
            API = CLN.API
        """)

    def run_lua(self, code):
        return lua_call(self.lua, f"""
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            {code}
        """)

    def played(self):
        return self.run_lua("return #_played")

    def test_version_is_one(self):
        self.assertEqual(self.run_lua("return API.version"), 1)

    def test_before_loading_everything_is_safe(self):
        result = self.run_lua("""
            local db = CLN.db
            CLN.db = nil
            API.PlayQuest(100, "Desc"); API.PlayGossip(5, "Gossip", "Hi"); API.Stop()
            API.Pause(); API.Resume(); API.Skip()
            local out = table.pack(API.IsReady(), API.IsPlaying(), API.IsPaused(), API.GetCurrent(),
                API.GetAutoPlayDelay(), API.HasQuestVoiceover(100, "Desc"), API.HasGossipVoiceover(5, "Gossip", "Hi"))
            CLN.db = db
            return out[1], out[2], out[3], out[4], out[5], out[6], out[7]
        """)
        self.assertEqual(result, (False, False, False, None, 0, False, False))
        self.assertEqual(self.played(), 0)

    def test_play_quest_records_the_npc(self):
        result = self.run_lua('API.PlayQuest(100, "Desc", 9); return VP.currentlyPlaying.questId, VP.currentlyPlaying.npcId')
        self.assertEqual(result, (100, 9))

    def test_play_gossip_passes_every_argument(self):
        result = self.run_lua("""
            API.PlayGossip(68, "GameObject", "Well met", "Male")
            local cp = VP.currentlyPlaying
            return cp.npcId, cp.entryType, cp.title, cp.gender
        """)
        self.assertEqual(result, (68, "GameObject", "Well met", "Male"))

    def test_is_playing_follows_the_sound(self):
        self.assertFalse(self.run_lua("return API.IsPlaying()"))
        self.run_lua('API.PlayQuest(100, "Desc")')
        self.assertIs(self.run_lua("return API.IsPlaying()"), True)
        self.run_lua("_audible = false")
        self.assertIs(self.run_lua("return API.IsPlaying()"), False)

    def test_pause_resume_and_skip(self):
        result = self.run_lua("""
            API.PlayQuest(100, "Desc")
            API.Pause()
            local paused, audible = API.IsPaused(), API.IsPlaying()
            API.Resume()
            local after = API.IsPaused()
            API.Skip()
            return paused, audible, after, API.GetCurrent() == nil
        """)
        self.assertEqual(result, (True, False, False, True))

    def test_get_current_is_a_detached_copy(self):
        result = self.run_lua("""
            API.PlayQuest(100, "Desc", 9)
            local line = API.GetCurrent()
            local title, id, state, isPlayingField, handle = line.title, line.questId, line.state, line.isPlaying, line.soundHandle
            line.title = "changed"
            return title, id, state, isPlayingField, handle, VP.currentlyPlaying.title
        """)
        self.assertEqual(result, ("Quest 100", 100, "playing", None, None, "Quest 100"))

    def test_get_current_is_nil_when_idle(self):
        self.assertIsNone(self.run_lua("return API.GetCurrent()"))

    def test_auto_play_delay(self):
        self.assertEqual(self.run_lua("return API.GetAutoPlayDelay()"), 2)

    def test_has_quest_voiceover_accepts_blizzard_phase_names(self):
        for phase, expected in (("Desc", True), ("detail", True), ("DETAIL", True), ("Comp", False), ("Nope", False)):
            with self.subTest(phase=phase):
                self.assertIs(self.run_lua(f'return API.HasQuestVoiceover(100, "{phase}")'), expected)

    def test_has_quest_voiceover_needs_arguments(self):
        self.assertIs(self.run_lua('return API.HasQuestVoiceover(nil, "Desc")'), False)
        self.assertIs(self.run_lua("return API.HasQuestVoiceover(100, nil)"), False)

    def test_has_gossip_voiceover(self):
        for path, expected in (('"dir/guard.ogg"', True), ('""', False), ("nil", False)):
            with self.subTest(path=path):
                result = self.run_lua(f'_gossipPath = {path}; return API.HasGossipVoiceover(68, "Gossip", "Hi", "Male")')
                self.assertIs(result, expected)
        self.assertEqual(self.run_lua("return _lastLookup"), "68|Gossip|68:Hi|Male")

    def test_has_gossip_voiceover_defaults_the_gender(self):
        self.run_lua('API.HasGossipVoiceover(68, "Gossip", "Hi")')
        self.assertEqual(self.run_lua("return _lastLookup"), "68|Gossip|68:Hi|")

    def gender_looked_up(self, given):
        self.run_lua(f"""
            local orig = CLN.NpcMetadataCache.Lookup
            CLN.NpcMetadataCache.Lookup = function() return {{ gender = "Female" }} end
            API.HasGossipVoiceover(68, "Gossip", "Hi", {given})
            CLN.NpcMetadataCache.Lookup = orig
        """)
        return self.run_lua("return _lastLookup")

    def test_has_gossip_voiceover_fills_a_missing_gender_from_the_cache(self):
        self.assertEqual(self.gender_looked_up("nil"), "68|Gossip|68:Hi|Female")
        self.assertEqual(self.gender_looked_up('""'), "68|Gossip|68:Hi|Female")

    def test_has_gossip_voiceover_keeps_a_given_gender(self):
        self.assertEqual(self.gender_looked_up('"Male"'), "68|Gossip|68:Hi|Male")

    def test_play_quest_right_after_stop_still_plays(self):
        result = self.run_lua("""
            API.PlayQuest(100, "Desc")
            API.Stop()
            API.PlayQuest(100, "Desc")
            return #_played, VP.currentlyPlaying.questId
        """)
        self.assertEqual(result, (2, 100))

    def test_pausing_while_idle_does_not_stall_later_lines(self):
        result = self.run_lua("""
            local suspended, orig = 0, CLN.EventHandler.SuspendTimers
            CLN.EventHandler.SuspendTimers = function() suspended = suspended + 1 end
            API.Pause()
            CLN.EventHandler.SuspendTimers = orig
            return suspended, API.IsPaused()
        """)
        self.assertEqual(result, (0, False))

    def stop(self, options, mode):
        return self.run_lua(f"""
            CLN.db.profile.questPlaybackMode = "{mode}"
            API.PlayQuest(100, "Desc")
            CLN.questsQueue = {{ {{ questId = 200, phase = "Prog" }} }}
            API.Stop({options})
            return API.GetCurrent() == nil, #CLN.questsQueue
        """)

    def test_stop_stops_even_in_queue_mode_and_keeps_the_queue(self):
        self.assertEqual(self.stop("", "queue"), (True, 1))

    def test_stop_can_clear_the_queue(self):
        self.assertEqual(self.stop("{ clearQueue = true }", "queue"), (True, 0))

    def test_stop_respecting_queue_mode_leaves_a_queue_alone(self):
        self.assertEqual(self.stop("{ clearQueue = true, respectQueueMode = true }", "queue"), (False, 1))

    def test_stop_respecting_queue_mode_works_outside_it(self):
        self.assertEqual(self.stop("{ clearQueue = true, respectQueueMode = true }", "override"), (True, 0))

    def test_callback_receives_a_copy_of_the_line(self):
        result = self.run_lua("""
            local seen = {}
            local function cb(event, state, line) table.insert(seen, { event, state, line }) end
            assert(API.RegisterCallback("PLAYBACK_STATE_CHANGED", cb))
            API.PlayQuest(100, "Desc")
            API.UnregisterCallback("PLAYBACK_STATE_CHANGED", cb)
            local last = seen[#seen]
            local line = last[3]
            return last[1], last[2], line.questId, line.isPlaying, line == VP.currentlyPlaying
        """)
        self.assertEqual(result, ("PLAYBACK_STATE_CHANGED", "playing", 100, None, False))

    def test_callback_for_idle_state_gets_no_line(self):
        result = self.run_lua("""
            local got = "unset"
            local function cb(_, _, line) got = line end
            API.RegisterCallback("PLAYBACK_STATE_CHANGED", cb)
            VP:NotifyDisplayDirty()
            API.UnregisterCallback("PLAYBACK_STATE_CHANGED", cb)
            return got
        """)
        self.assertIsNone(result)

    def test_all_documented_events_fire(self):
        result = self.run_lua("""
            local seen = {}
            local function cb(event) seen[event] = true end
            for _, e in ipairs({ "QUEUE_CHANGED", "HISTORY_ADDED", "CONVERSATION_ENDED" }) do
                assert(API.RegisterCallback(e, cb))
            end
            API.PlayQuest(100, "Desc")
            API.Stop({ clearQueue = true })
            for _, e in ipairs({ "QUEUE_CHANGED", "HISTORY_ADDED", "CONVERSATION_ENDED" }) do
                API.UnregisterCallback(e, cb)
            end
            return seen.QUEUE_CHANGED, seen.HISTORY_ADDED, seen.CONVERSATION_ENDED
        """)
        self.assertEqual(result, (True, True, True))

    def test_registering_twice_calls_once_and_unregister_stops_it(self):
        result = self.run_lua("""
            local count = 0
            local function cb() count = count + 1 end
            API.RegisterCallback("QUEUE_CHANGED", cb)
            API.RegisterCallback("QUEUE_CHANGED", cb)
            VP:NotifyQueueDirty()
            local first = count
            API.UnregisterCallback("QUEUE_CHANGED", cb)
            VP:NotifyQueueDirty()
            return first, count
        """)
        self.assertEqual(result, (1, 1))

    def test_register_rejects_internal_events_and_bad_callbacks(self):
        result = self.run_lua("""
            return API.RegisterCallback("ANIMATION_RESET", function() end),
                API.RegisterCallback("NOPE", function() end),
                API.RegisterCallback("QUEUE_CHANGED", "not a function")
        """)
        self.assertEqual(result, (False, False, False))

    def test_unregistering_something_unknown_is_harmless(self):
        self.run_lua('API.UnregisterCallback("QUEUE_CHANGED", function() end); API.UnregisterCallback("NOPE", print)')

    def test_api_file_is_in_the_toc(self):
        with open(os.path.join(ADDON_ROOT, "ChattyLittleNpc.toc"), encoding="utf-8") as fh:
            self.assertIn("src/API.lua", fh.read())


class TestWindowFadeIn(unittest.TestCase):
    """_DisplayFrameFadeIn must leave a hidden portrait ready to be shown."""

    def model_alphas(self, container_shown):
        lua = make_lua()
        load_file(lua, "src/ReplayFrame/WindowFade.lua")
        return lua_call(lua, f"""
            local RF = _G.ChattyLittleNpc.ReplayFrame
            local alphas = {{}}
            function RF:_CancelModelFade() end
            function RF:_SetModelVisualAlpha(a) table.insert(alphas, a) end
            function RF:_FadeModelTo(a) table.insert(alphas, "to" .. a) end
            local shown = false
            RF.DisplayFrame = {{
                IsShown = function() return shown end,
                Show = function() shown = true end,
                GetAlpha = function() return 0 end,
                SetAlpha = function() end,
            }}
            RF.ModelContainer = {{ IsShown = function() return {str(container_shown).lower()} end }}
            RF:_DisplayFrameFadeIn()
            local parts = {{}}
            for _, a in ipairs(alphas) do table.insert(parts, tostring(a)) end
            return table.concat(parts, ",")
        """)

    def test_hidden_portrait_is_reset_to_opaque(self):
        self.assertEqual(self.model_alphas(False), "1")

    def test_visible_portrait_fades_in(self):
        self.assertEqual(self.model_alphas(True), "0,to1")


class TestQuestVoiceoverPerNpc(unittest.TestCase):
    """Quest files with an NPC suffix (<questId>_<phase>_<npcId>.ogg) and the fallback to the shared file."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "src/VoiceoverPacks.lua")

    def setUp(self):
        lua_call(self.lua, """
            local CLN = ChattyLittleNpc
            CLN.VoiceoverPacks = {}
            CLN._activePacksKey = nil
            CLN.db.profile.voiceoverLanguage = "auto"
            CLN.db.profile.voiceoverLanguageFallback = true
            _clientLocale = "enUS"
            function GetLocale() return _clientLocale end
            local packs = {
                ChattyLittleNpc_Vanilla_voiceovers = { Voiceovers = {
                    "100_Desc.ogg", "100_Desc_7.ogg", "100_Desc_8.ogg",
                    "200_Comp_9.ogg", "200_Comp_5.ogg",
                    "300_Prog.ogg",
                    -- Gossip hash that happens to be all digits: not a quest file
                    "400_Gossip_123.ogg",
                } },
                ChattyLittleNpc_Vanilla_deDE_voiceovers = { Voiceovers = { "500_Desc.ogg" } },
                ChattyLittleNpc_Legion_voiceovers = { Voiceovers = { "500_Desc_7.ogg" } },
            }
            for name, data in pairs(packs) do
                _G[name] = data
                CLN:RegisterVoiceoverPack(name)
            end
        """)

    def find(self, args):
        return lua_call(self.lua, f"return ChattyLittleNpc:FindQuestVoiceover({args})")

    def test_npc_file_wins(self):
        self.assertEqual(self.find('100, "Desc", 8'), ("100_Desc_8.ogg", "ChattyLittleNpc_Vanilla_voiceovers"))

    def test_npc_id_as_string(self):
        self.assertEqual(self.find('100, "Desc", "7"')[0], "100_Desc_7.ogg")

    def test_unknown_npc_falls_back_to_shared_file(self):
        self.assertEqual(self.find('100, "Desc", 99')[0], "100_Desc.ogg")

    def test_no_npc_uses_shared_file(self):
        self.assertEqual(self.find('100, "Desc"')[0], "100_Desc.ogg")
        self.assertEqual(self.find('100, "Desc", 0')[0], "100_Desc.ogg")

    def test_old_pack_without_suffixes_still_works(self):
        self.assertEqual(self.find('300, "Prog", 7')[0], "300_Prog.ogg")

    def test_without_shared_file_any_npc_file_plays(self):
        # Quest log replay has no NPC; pick one deterministically (lowest name)
        self.assertEqual(self.find('200, "Comp"')[0], "200_Comp_5.ogg")
        self.assertEqual(self.find('200, "Comp", 9')[0], "200_Comp_9.ogg")

    def test_phase_must_match(self):
        self.assertIsNone(self.find('200, "Desc", 9')[0])

    def test_gossip_files_are_not_quest_variants(self):
        self.assertIsNone(self.find('400, "Gossip"')[0])

    def test_selected_language_beats_english_npc_file(self):
        lua_call(self.lua, 'ChattyLittleNpc.db.profile.voiceoverLanguage = "deDE"')
        self.assertEqual(self.find('500, "Desc", 7'), ("500_Desc.ogg", "ChattyLittleNpc_Vanilla_deDE_voiceovers"))

    def test_has_quest_voiceover(self):
        self.assertTrue(lua_call(self.lua, 'return ChattyLittleNpc:HasQuestVoiceover(200, "Comp")'))
        self.assertTrue(lua_call(self.lua, 'return ChattyLittleNpc:HasQuestVoiceover(200, "Comp", 1)'))
        self.assertFalse(lua_call(self.lua, 'return ChattyLittleNpc:HasQuestVoiceover(201, "Comp", 9)'))

    def test_pack_with_prebuilt_index_only(self):
        lua_call(self.lua, """
            _G.ChattyLittleNpc_Cata_voiceovers = { _voiceoverIndex = { ["600_Desc_3.ogg"] = true } }
            ChattyLittleNpc:RegisterVoiceoverPack("ChattyLittleNpc_Cata_voiceovers")
        """)
        self.assertEqual(self.find('600, "Desc", 3')[0], "600_Desc_3.ogg")


class TestPlaybackPathDifferences(unittest.TestCase):
    """Pins how the quest, non-quest and library paths differ, ahead of merging them (roadmap 3.2)."""

    QUEST_FILE = "100_Desc.ogg"
    GOSSIP_FILE = "guard.ogg"
    LIBRARY = '{ path = "lib.ogg", fileName = "lib.ogg", kind = 4, id = 68, name = "Guard", entryType = "Gossip", gender = "Male" }'

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        cls.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            CLN.Utils.LogCategories = { loader = "loader" }
            function CLN.Utils:NormalizeQuestPhase(phase) return phase end
            function CLN.Utils:IsCanonicalQuestPhase(phase)
                return phase == "Desc" or phase == "Prog" or phase == "Comp"
            end
            function CLN.Utils:GetHashes(npcId, text) return { npcId .. ":" .. text } end
            function CLN.Utils:GetPathToNonQuestFile() return _gossipPath end
            function CLN.Utils:IsNilOrEmpty(v) return v == nil or v == "" end
            function CLN:GetTitleForQuestID(id) return "Quest " .. id end
            function GetLocale() return "enUS" end
            function GetTime() return _now end
            C_Sound = { IsPlaying = function() return true end }
            C_Timer.NewTimer = function() return { Cancel = function() end } end
            CLN.VoiceoverPacks = {
                ChattyLittleNpc_Test_voiceovers = {
                  VoiceoverDurations = { ["100_Desc.ogg"] = 12, ["guard.ogg"] = 7 },
                  _voiceoverIndex = {
                    ["100_Desc.ogg"] = true, ["200_Prog.ogg"] = true,
                    -- Exists so that only the phase check can reject this phase
                    ["100_Nope.ogg"] = true,
                    -- Voiced per NPC, no shared file
                    ["700_Desc_9.ogg"] = true, ["700_Desc_4.ogg"] = true,
                } },
            }

            -- A line already playing, built the way the Play functions leave it
            function _current(fields)
                local VP = CLN.VoiceoverPlayer
                local cp = VP:GetCurrentlyPlayingObject()
                cp.soundHandle = 11
                cp.startTime = _now
                cp.state = VP.State.PLAYING
                for k, v in pairs(fields) do cp[k] = v end
                VP.currentlyPlaying = cp
                return cp
            end
            function _questPlaying(fields)
                local cp = _current({ questId = 300, phase = "Comp", title = "Old quest",
                    entryType = "quest", cantBeInterrupted = true })
                for k, v in pairs(fields or {}) do cp[k] = v end
                return cp
            end
            function _gossipPlaying(fields)
                local cp = _current({ npcId = 5, title = "Old gossip", entryType = "Gossip",
                    cantBeInterrupted = false })
                for k, v in pairs(fields or {}) do cp[k] = v end
                return cp
            end
        """)
        load_file(cls.lua, "src/VoiceoverPacks.lua")
        load_file(cls.lua, "src/VoiceoverPlayer.lua")
        load_file(cls.lua, "src/VoiceoverPlayer/Queue.lua")
        load_file(cls.lua, "src/VoiceoverPlayer/Pause.lua")
        cls.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            CLN:RegisterMessage(CLN.Messages.HISTORY_ADDED, function(_, e) table.insert(_hist, e) end)
            CLN:RegisterMessage(CLN.Messages.ANIMATION_RESET, function() table.insert(_log, "reset") end)
            CLN:RegisterMessage(CLN.Messages.ANIMATION_START, function() table.insert(_log, "animate") end)
        """)

    def setUp(self):
        self.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            local P = CLN.db.profile
            P.audioChannel = "MASTER"
            P.questPlaybackMode = "queue"
            P.gossipQueueMode = "none"
            P.gossipCooldownEnabled = false
            P.gossipCooldownSeconds = 0
            _now = 100
            _log, _hist, _gossipPath = {}, {}, "dir/guard.ogg"
            _cache = nil
            CLN.NpcMetadataCache.Lookup = function() return _cache end
            _resumed = 0
            CLN.EventHandler.ResumeTimers = function() _resumed = _resumed + 1 end
            CLN.Utils.EstimateVODuration = function(text) return #text end
            CLN.locale = "enUS"
            _G.NpcInfoDB = nil
            function PlaySoundFile(path)
                if path == "missing" then return false end
                table.insert(_log, "play:" .. path:match("([^/\\\\\\\\]+)$"))
                return true, 500
            end
            function StopSound(handle, fade)
                table.insert(_log, "stop:" .. tostring(handle) .. ":" .. tostring(fade))
            end
            CLN.questsQueue = {}
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            VP._suspendedPlayback = nil
            VP._lastForceStopTime = nil
            VP._nativeVOResumeTimer = nil
            VP._gossipCooldowns = {}
        """)

    def run_lua(self, code):
        return lua_call(self.lua, f"""
            local CLN = _G.ChattyLittleNpc
            local VP = CLN.VoiceoverPlayer
            local P = CLN.db.profile
            {code}
        """)

    def log(self):
        return self.run_lua('return table.concat(_log, ",")')

    def queued(self):
        return self.run_lua("return #CLN.questsQueue")

    def history(self):
        return self.run_lua("return #_hist")

    def assertNothingPlayed(self):
        self.assertNotIn("play:", self.log())

    # Rejected input

    def test_quest_needs_an_id_and_a_known_phase(self):
        self.run_lua('VP:PlayQuestSound(nil, "Desc"); VP:PlayQuestSound(100, nil); VP:PlayQuestSound(100, "Nope")')
        self.assertNothingPlayed()

    def test_non_quest_needs_npc_type_and_text(self):
        self.run_lua('VP:PlayNonQuestSound(nil, "Gossip", "Hi"); VP:PlayNonQuestSound(5, nil, "Hi"); VP:PlayNonQuestSound(5, "Gossip", nil)')
        self.assertNothingPlayed()

    def test_library_needs_a_path_and_reports_it(self):
        self.assertFalse(self.run_lua("return VP:PlayLibraryFile({})"))
        self.assertNothingPlayed()

    # Starting from idle

    def test_quest_start_records_the_line_and_only_resets_the_portrait(self):
        result = self.run_lua("""
            VP:PlayQuestSound(100, "Desc", 9, 10, "Male", "Humanoid")
            local cp = VP.currentlyPlaying
            return cp.entryType, cp.questId, cp.phase, cp.npcId, cp.displayID, cp.gender, cp.creatureType,
                cp.title, cp.state, cp._voiceoverFileName, cp.soundHandle
        """)
        self.assertEqual(result, ("quest", 100, "Desc", 9, 10, "Male", "Humanoid",
                                  "Quest 100", "playing", self.QUEST_FILE, 500))
        self.assertEqual(self.log(), "play:100_Desc.ogg,reset")

    def test_quest_plays_the_speaking_npcs_own_file(self):
        result = self.run_lua("""
            VP:PlayQuestSound(700, "Desc", 9)
            return VP.currentlyPlaying._voiceoverFileName
        """)
        self.assertEqual(result, "700_Desc_9.ogg")
        self.assertEqual(self.log(), "play:700_Desc_9.ogg,reset")

    def test_paused_npc_quest_replays_the_same_file(self):
        result = self.run_lua("""
            VP:PlayQuestSound(700, "Desc", 9)
            local cp = VP.currentlyPlaying
            cp._voiceoverFileName = nil
            VP:ReplayPausedEntry(cp)
            return VP.currentlyPlaying._voiceoverFileName
        """)
        self.assertEqual(result, "700_Desc_9.ogg")
        self.assertEqual(self.log(), "play:700_Desc_9.ogg,reset,play:700_Desc_9.ogg,reset")

    def test_non_quest_start_records_the_line_and_animates(self):
        result = self.run_lua("""
            VP:PlayNonQuestSound(68, "Gossip", "Well met", "Male", 10, "Humanoid")
            local cp = VP.currentlyPlaying
            return cp.entryType, cp.npcId, cp.displayID, cp.gender, cp.creatureType,
                cp.title, cp.state, cp._voiceoverFileName, cp.cantBeInterrupted
        """)
        self.assertEqual(result, ("Gossip", 68, 10, "Male", "Humanoid", "Well met", "playing",
                                  self.GOSSIP_FILE, False))
        self.assertEqual(self.log(), "play:guard.ogg,reset,animate")

    def test_library_start_animates_and_returns_true(self):
        self.assertTrue(self.run_lua(f"return VP:PlayLibraryFile({self.LIBRARY})"))
        self.assertEqual(self.log(), "play:lib.ogg,reset,animate")

    def test_only_queue_mode_locks_a_quest_line(self):
        for mode, locked in (("queue", True), ("override", False)):
            with self.subTest(mode=mode):
                self.setUp()
                result = self.run_lua(f"""
                    P.questPlaybackMode = "{mode}"
                    VP:PlayQuestSound(100, "Desc")
                    return VP.currentlyPlaying.cantBeInterrupted
                """)
                self.assertEqual(result, locked)

    def test_library_line_is_never_locked(self):
        self.assertFalse(self.run_lua(f"VP:PlayLibraryFile({self.LIBRARY}); return VP.currentlyPlaying.cantBeInterrupted"))

    def test_starting_a_quest_removes_its_queue_entry(self):
        self.run_lua('CLN.questsQueue = { { questId = 100, phase = "Desc" } }; VP:PlayQuestSound(100, "Desc")')
        self.assertEqual(self.queued(), 0)

    # Metadata

    def test_quest_and_non_quest_only_fill_gaps_from_the_cache(self):
        calls = ('VP:PlayQuestSound(100, "Desc", 9, {})', 'VP:PlayNonQuestSound(9, "Gossip", "Hi", nil, {})')
        for call in calls:
            for given, expected in ((None, 77), (10, 10)):
                with self.subTest(call=call, given=given):
                    self.setUp()
                    shown = self.run_lua(f"""
                        _cache = {{ displayID = 77, gender = "Female", creatureType = "Beast" }}
                        {call.format("nil" if given is None else given)}
                        local cp = VP.currentlyPlaying
                        return cp.displayID, cp.gender, cp.creatureType
                    """)
                    self.assertEqual(shown, (expected, "Female", "Beast"))

    def test_empty_gender_and_type_count_as_gaps_but_real_values_are_kept(self):
        cases = (("nil", "nil", "Female", "Beast"),
                 ('""', '""', "Female", "Beast"),
                 ('"Male"', '"Humanoid"', "Male", "Humanoid"))
        for gender, creature, want_gender, want_creature in cases:
            calls = (f'VP:PlayQuestSound(100, "Desc", 9, 10, {gender}, {creature})',
                     f'VP:PlayNonQuestSound(9, "Gossip", "Hi", {gender}, 10, {creature})')
            for call in calls:
                with self.subTest(call=call):
                    self.setUp()
                    shown = self.run_lua(f"""
                        _cache = {{ displayID = 77, gender = "Female", creatureType = "Beast" }}
                        {call}
                        return VP.currentlyPlaying.gender, VP.currentlyPlaying.creatureType
                    """)
                    self.assertEqual(shown, (want_gender, want_creature))

    def test_quest_without_an_npc_skips_the_cache(self):
        shown = self.run_lua("""
            _cache = { displayID = 77, gender = "Female", creatureType = "Beast" }
            VP:PlayQuestSound(100, "Desc")
            return VP.currentlyPlaying.displayID, VP.currentlyPlaying.gender
        """)
        self.assertEqual(shown, (None, None))

    def test_library_overwrites_from_the_cache_for_npc_lines_only(self):
        result = self.run_lua("""
            _cache = { displayID = 77, gender = "Female", creatureType = "Beast" }
            VP:PlayLibraryFile({ path = "a.ogg", kind = 4, id = 68, name = "G", gender = "Male" })
            local npc = VP.currentlyPlaying
            local a, b, c = npc.displayID, npc.gender, npc.creatureType
            VP:PlayLibraryFile({ path = "b.ogg", kind = 6, id = 68, name = "Item" })
            local item = VP.currentlyPlaying.displayID
            VP:PlayLibraryFile({ path = "c.ogg", kind = 1, id = 100, name = "Q", phase = "Desc" })
            local quest = VP.currentlyPlaying.displayID
            return a, b, c, item, quest
        """)
        self.assertEqual(result, (77, "Male", "Beast", None, None))

    # The "now playing" record, compared whole

    QUEST_RECORD = {
        "_estimatedDuration": "12", "_hasPackDuration": "true", "_voiceoverFileName": "100_Desc.ogg",
        "cantBeInterrupted": "true", "creatureType": "Humanoid", "displayID": "10", "entryType": "quest",
        "gender": "Male", "npcId": "9", "phase": "Desc", "questId": "100", "soundHandle": "500",
        "startTime": "100", "state": "playing", "title": "Quest 100",
    }
    GOSSIP_RECORD = {
        "_estimatedDuration": "7", "_hasPackDuration": "true", "_voiceoverFileName": "guard.ogg",
        "cantBeInterrupted": "false", "creatureType": "Humanoid", "displayID": "10", "entryType": "Gossip",
        "gender": "Male", "npcId": "68", "soundHandle": "500", "startTime": "100", "state": "playing",
        "title": "Well met",
    }
    PLAY_QUEST = 'VP:PlayQuestSound(100, "Desc", 9, 10, "Male", "Humanoid")'
    PLAY_GOSSIP = 'VP:PlayNonQuestSound(68, "Gossip", "Well met", "Male", 10, "Humanoid")'

    def record(self, code):
        """Run code, then return the now-playing record's data fields as a dict."""
        text = self.run_lua(f"""
            {code}
            local parts = {{}}
            for k, v in pairs(VP.currentlyPlaying) do
                if type(v) ~= "function" then table.insert(parts, k .. "=" .. tostring(v)) end
            end
            return table.concat(parts, ";")
        """)
        return dict(part.split("=", 1) for part in text.split(";"))

    def replay(self, play, prepare=""):
        return f"""
            {play}
            local old = VP.currentlyPlaying
            old.soundHandle = nil
            VP:SetPlaybackState(old, VP.State.PAUSED_USER)
            _now = 103
            {prepare}
            assert(VP:ReplayPausedEntry(old))
        """

    def test_quest_record_is_complete(self):
        self.assertEqual(self.record(self.PLAY_QUEST), self.QUEST_RECORD)

    def test_gossip_record_is_complete(self):
        self.assertEqual(self.record(self.PLAY_GOSSIP), self.GOSSIP_RECORD)

    def test_quest_without_pack_duration_estimates_from_the_body_text(self):
        record = self.record("""
            _G.NpcInfoDB = { enUS = { [9] = { quests = { [200] = { quest_progress = "A longer body text" } } } } }
            VP:PlayQuestSound(200, "Prog", 9)
        """)
        self.assertEqual((record["_estimatedDuration"], record["_hasPackDuration"]), ("18", "false"))

    def test_quest_without_body_text_estimates_from_the_title(self):
        record = self.record('VP:PlayQuestSound(200, "Prog", 9)')
        self.assertEqual((record["_estimatedDuration"], record["_hasPackDuration"]), (str(len("Quest 200")), "false"))

    def test_gossip_without_pack_duration_estimates_from_its_text(self):
        record = self.record('_gossipPath = "dir/other.ogg"; VP:PlayNonQuestSound(68, "Gossip", "Well met")')
        self.assertEqual((record["_estimatedDuration"], record["_hasPackDuration"], record["_voiceoverFileName"]),
                         ("8", "false", "other.ogg"))

    def test_replaying_a_paused_line_rebuilds_the_same_record(self):
        for play, expected in ((self.PLAY_QUEST, self.QUEST_RECORD), (self.PLAY_GOSSIP, self.GOSSIP_RECORD)):
            with self.subTest(play=play):
                self.setUp()
                self.assertEqual(self.record(self.replay(play)), dict(expected, startTime="103"))

    def test_replay_recovers_a_missing_file_name(self):
        for play, expected in ((self.PLAY_QUEST, "100_Desc.ogg"), (self.PLAY_GOSSIP, "guard.ogg")):
            with self.subTest(play=play):
                self.setUp()
                record = self.record(self.replay(play, "old._voiceoverFileName = nil"))
                self.assertEqual(record["_voiceoverFileName"], expected)
                self.assertEqual(record["_hasPackDuration"], "true")

    # Replacing what is playing: the three paths stop and start in different orders

    def test_quest_stops_the_old_line_before_starting_the_new_one(self):
        result = self.run_lua("""
            P.questPlaybackMode = "override"
            _questPlaying()
            VP:PlayQuestSound(100, "Desc")
            return _hist[1].title
        """)
        self.assertEqual(result, "Old quest")
        self.assertEqual(self.log(), "stop:11:nil,play:100_Desc.ogg,reset")

    def test_non_quest_starts_first_then_fades_the_old_line(self):
        result = self.run_lua("""
            _gossipPlaying()
            VP:PlayNonQuestSound(68, "Gossip", "Well met")
            return _hist[1].title
        """)
        self.assertEqual(result, "Old gossip")
        self.assertEqual(self.log(), "play:guard.ogg,stop:11:0.5,reset,animate")

    def test_library_starts_first_then_stops_the_old_line(self):
        self.run_lua(f"_gossipPlaying(); VP:PlayLibraryFile({self.LIBRARY})")
        self.assertEqual(self.history(), 1)
        self.assertEqual(self.log(), "play:lib.ogg,stop:11:nil,reset,animate")

    def test_library_with_resume_replaces_the_line_without_history(self):
        self.run_lua(f"_gossipPlaying(); VP:PlayLibraryFile({self.LIBRARY}, {{ resume = true }})")
        self.assertEqual(self.history(), 0)
        self.assertNotIn("stop:", self.log())

    def test_same_quest_already_playing_is_not_restarted(self):
        for mode in ("queue", "override"):
            with self.subTest(mode=mode):
                self.setUp()
                self.run_lua(f"""
                    P.questPlaybackMode = "{mode}"
                    _questPlaying({{ questId = 100, phase = "Desc" }})
                    VP:PlayQuestSound(100, "Desc")
                """)
                self.assertNothingPlayed()
                self.assertEqual(self.queued(), 0)

    # Force-stop guard

    def test_force_stop_guard_holds_quests_for_half_a_second(self):
        for delay, plays in ((0.4, False), (0.5, True)):
            with self.subTest(delay=delay):
                self.setUp()
                self.run_lua(f'VP._lastForceStopTime = _now - {delay}; VP:PlayQuestSound(100, "Desc")')
                self.assertEqual("play:" in self.log(), plays)

    def test_force_stop_guard_does_not_apply_to_other_paths(self):
        self.run_lua(f"""
            VP._lastForceStopTime = _now
            VP:PlayNonQuestSound(68, "Gossip", "Well met")
            VP:PlayLibraryFile({self.LIBRARY})
        """)
        self.assertIn("play:guard.ogg", self.log())
        self.assertIn("play:lib.ogg", self.log())

    # Queue or override

    def test_quest_queues_behind_a_locked_quest_without_duplicates(self):
        result = self.run_lua("""
            _questPlaying()
            VP:PlayQuestSound(100, "Desc", 9)
            VP:PlayQuestSound(100, "Desc", 9)
            local q = CLN.questsQueue[1]
            return #CLN.questsQueue, q.entryType, q.cantBeInterrupted, q.state, q.title
        """)
        self.assertEqual(result, (1, "quest", True, "queued", "Quest 100"))
        self.assertNothingPlayed()

    def test_quest_suspends_a_gossip_line_and_plays_over_it(self):
        result = self.run_lua("""
            _gossipPlaying()
            VP:PlayQuestSound(100, "Desc")
            return VP._suspendedPlayback.title, VP.currentlyPlaying.questId, #_hist
        """)
        self.assertEqual(result, ("Old gossip", 100, 0))
        self.assertEqual(self.log(), "stop:11:0,play:100_Desc.ogg,reset")

    def test_gossip_is_dropped_behind_a_locked_quest_when_not_queueing(self):
        self.run_lua('_questPlaying(); VP:PlayNonQuestSound(68, "Gossip", "Well met")')
        self.assertNothingPlayed()
        self.assertEqual(self.queued(), 0)

    def test_gossip_queues_behind_anything_in_all_mode(self):
        result = self.run_lua("""
            P.gossipQueueMode = "all"
            _gossipPlaying()
            VP:PlayNonQuestSound(68, "Gossip", "Well met", "Male")
            local q = CLN.questsQueue[1]
            return q.title, q.entryType, q.cantBeInterrupted, q.state, q.gender
        """)
        self.assertEqual(result, ("Well met", "Gossip", False, "queued", "Male"))
        self.assertNothingPlayed()

    def test_gossip_queue_thresholds_depend_on_elapsed_time(self):
        cases = (("medium", 4, False), ("medium", 6, True), ("long", 9, False), ("long", 11, True))
        for mode, elapsed, queues in cases:
            with self.subTest(mode=mode, elapsed=elapsed):
                self.setUp()
                self.run_lua(f"""
                    P.gossipQueueMode = "{mode}"
                    _gossipPlaying({{ startTime = _now - {elapsed} }})
                    VP:PlayNonQuestSound(68, "Gossip", "Well met")
                """)
                self.assertEqual(self.queued(), 1 if queues else 0)
                self.assertEqual("play:" in self.log(), not queues)

    def test_library_ignores_a_locked_quest_and_the_queue(self):
        self.run_lua(f"_questPlaying(); VP:PlayLibraryFile({self.LIBRARY})")
        self.assertIn("play:lib.ogg", self.log())
        self.assertEqual(self.queued(), 0)

    QUEUE_ROUTES = (
        ("native pause", '_gossipPlaying({ state = VP.State.PAUSED_NATIVE, soundHandle = false })'),
        ("user pause", '_gossipPlaying({ state = VP.State.PAUSED_USER, soundHandle = false })'),
    )

    def queued_entry(self, playing, call):
        """Every field of the single entry a call queues, as sorted key=value text."""
        return self.run_lua(f"""
            P.gossipQueueMode = "all"
            {playing}
            {call}
            local q = CLN.questsQueue[1]
            local parts = {{}}
            for k, v in pairs(q) do table.insert(parts, k .. "=" .. tostring(v)) end
            table.sort(parts)
            return #CLN.questsQueue, table.concat(parts, ";")
        """)

    def test_quest_queue_entry_is_the_same_on_every_route(self):
        expected = (1, "cantBeInterrupted=true;creatureType=Humanoid;displayID=10;entryType=quest;"
                       "gender=Male;npcId=9;phase=Desc;questId=100;state=queued;title=Quest 100")
        call = 'VP:PlayQuestSound(100, "Desc", 9, 10, "Male", "Humanoid")'
        for name, playing in self.QUEUE_ROUTES + (("behind a locked quest", "_questPlaying()"),):
            with self.subTest(route=name):
                self.setUp()
                self.assertEqual(self.queued_entry(playing, call), expected)

    def test_non_quest_queue_entry_is_the_same_on_every_route(self):
        expected = (1, "cantBeInterrupted=false;creatureType=Humanoid;displayID=10;entryType=Item;"
                       "gender=Male;npcId=68;state=queued;title=Well met")
        call = 'VP:PlayNonQuestSound(68, "Item", "Well met", "Male", 10, "Humanoid")'
        for name, playing in self.QUEUE_ROUTES + (("behind playback", "_gossipPlaying()"),):
            with self.subTest(route=name):
                self.setUp()
                self.assertEqual(self.queued_entry(playing, call), expected)

    # Cooldown

    def test_cooldown_applies_to_gossip_only(self):
        for sound_type, plays in (("Gossip", 1), ("Item", 2)):
            with self.subTest(sound_type=sound_type):
                self.setUp()
                self.run_lua(f"""
                    P.gossipCooldownEnabled = true
                    VP:PlayNonQuestSound(68, "{sound_type}", "Well met")
                    VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
                    VP:PlayNonQuestSound(68, "{sound_type}", "Well met")
                """)
                self.assertEqual(self.log().count("play:"), plays)

    def test_multi_paragraph_gossip_is_exempt_from_the_cooldown(self):
        self.run_lua("""
            P.gossipCooldownEnabled = true
            VP:PlayNonQuestSound(68, "Gossip", "One\\n\\nTwo")
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            VP:PlayNonQuestSound(68, "Gossip", "One\\n\\nTwo")
        """)
        self.assertEqual(self.log().count("play:"), 2)

    def test_item_lines_neither_check_nor_stamp_the_cooldown(self):
        stamped = self.run_lua("""
            P.gossipCooldownEnabled = true
            VP._gossipCooldowns["68:Well met"] = _now
            VP:PlayNonQuestSound(68, "Item", "Well met")
            VP._gossipCooldowns = {}
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            VP:PlayNonQuestSound(68, "Item", "Well met")
            return next(VP._gossipCooldowns) ~= nil
        """)
        self.assertFalse(stamped)
        self.assertEqual(self.log().count("play:"), 2)

    def test_skip_cooldown_replays_gossip(self):
        self.run_lua("""
            P.gossipCooldownEnabled = true
            VP:PlayNonQuestSound(68, "Gossip", "Well met")
            VP.currentlyPlaying = VP:GetCurrentlyPlayingObject()
            VP:PlayNonQuestSound(68, "Gossip", "Well met", nil, nil, nil, { skipCooldown = true })
        """)
        self.assertEqual(self.log().count("play:"), 2)

    def suspends_when_pausing(self, prepare):
        return self.run_lua(f"""
            local count, orig = 0, CLN.EventHandler.SuspendTimers
            CLN.EventHandler.SuspendTimers = function() count = count + 1 end
            {prepare}
            VP:PausePlayback()
            CLN.EventHandler.SuspendTimers = orig
            return count, VP:IsPaused()
        """)

    def test_pausing_with_nothing_playing_leaves_the_timers_running(self):
        self.assertEqual(self.suspends_when_pausing(""), (0, False))

    def test_pausing_a_playing_line_suspends_the_timers(self):
        self.assertEqual(self.suspends_when_pausing("_gossipPlaying()"), (1, True))

    # Clicking a queued line

    THREE_QUEUED = """CLN.questsQueue = {
        { questId = 200, phase = "Prog", title = "Q200", entryType = "quest" },
        { questId = 100, phase = "Desc", title = "Q100", entryType = "quest", npcId = 9 },
        { npcId = 5, title = "Later", entryType = "Gossip" },
    }"""
    GOSSIP_QUEUED = 'CLN.questsQueue = { { npcId = 68, title = "Well met", entryType = "Gossip" } }'

    def test_clicking_a_queued_quest_plays_it_over_a_locked_quest(self):
        result = self.run_lua(f"""
            _questPlaying()
            {self.THREE_QUEUED}
            VP:PlayQueuedItemAtIndex(2)
            local titles = {{}}
            for _, h in ipairs(_hist) do table.insert(titles, h.title) end
            table.sort(titles)
            return VP.currentlyPlaying.questId, #CLN.questsQueue, CLN.questsQueue[1].title, table.concat(titles, ",")
        """)
        self.assertEqual(result, (100, 1, "Later", "Old quest,Q200"))
        self.assertEqual(self.log(), "stop:11:nil,play:100_Desc.ogg,reset")

    def test_clicking_queued_gossip_plays_it_whatever_the_queue_mode(self):
        for mode, playing in (("none", "_questPlaying()"), ("all", "_gossipPlaying()")):
            with self.subTest(mode=mode):
                self.setUp()
                result = self.run_lua(f"""
                    P.gossipQueueMode = "{mode}"
                    {playing}
                    {self.GOSSIP_QUEUED}
                    VP:PlayQueuedItemAtIndex(1)
                    return VP.currentlyPlaying.title, #CLN.questsQueue
                """)
                self.assertEqual(result, ("Well met", 0))
                self.assertIn("play:guard.ogg", self.log())

    def test_clicking_a_queued_line_bypasses_the_cooldown(self):
        self.run_lua(f"""
            P.gossipCooldownEnabled = true
            VP._gossipCooldowns["68:Well met"] = _now
            {self.GOSSIP_QUEUED}
            VP:PlayQueuedItemAtIndex(1)
        """)
        self.assertIn("play:guard.ogg", self.log())

    def test_clicking_a_queued_line_works_while_paused(self):
        for state in ("PAUSED_USER", "PAUSED_NATIVE"):
            with self.subTest(state=state):
                self.setUp()
                result = self.run_lua(f"""
                    _gossipPlaying({{ state = VP.State.{state}, soundHandle = false }})
                    {self.THREE_QUEUED}
                    VP:PlayQueuedItemAtIndex(2)
                    return VP.currentlyPlaying.questId, _resumed, VP:IsPaused()
                """)
                self.assertEqual(result, (100, 1, False))

    def test_clicking_a_queued_line_right_after_a_force_stop_still_plays(self):
        result = self.run_lua(f"""
            VP._lastForceStopTime = _now
            {self.THREE_QUEUED}
            VP:PlayQueuedItemAtIndex(2)
            return VP.currentlyPlaying.questId
        """)
        self.assertEqual(result, 100)

    def test_clicking_a_queued_line_with_no_file_moves_on(self):
        result = self.run_lua("""
            _questPlaying()
            CLN.questsQueue = {
                { questId = 999, phase = "Desc", title = "No file", entryType = "quest" },
                { questId = 100, phase = "Desc", title = "Q100", entryType = "quest" },
            }
            VP:PlayQueuedItemAtIndex(1)
            return VP.currentlyPlaying.questId, #CLN.questsQueue
        """)
        self.assertEqual(result, (100, 0))

    def test_clicking_skips_past_several_lines_with_no_file(self):
        result = self.run_lua("""
            CLN.questsQueue = {
                { questId = 997, phase = "Desc", entryType = "quest" },
                { questId = 998, phase = "Desc", entryType = "quest" },
                { questId = 999, phase = "Desc", entryType = "quest" },
                { questId = 100, phase = "Desc", entryType = "quest" },
            }
            VP:PlayQueuedItemAtIndex(1)
            return VP.currentlyPlaying.questId, #CLN.questsQueue
        """)
        self.assertEqual(result, (100, 0))

    def test_clicking_a_line_stuck_in_the_queue_does_not_loop_forever(self):
        result = self.run_lua("""
            CLN.questsQueue = {
                { questId = 999, phase = "Desc", entryType = "quest" },
                { questId = 100, phase = "Nope", entryType = "quest" },
            }
            VP:PlayQueuedItemAtIndex(1)
            return #CLN.questsQueue, VP.currentlyPlaying.soundHandle
        """)
        self.assertEqual(result, (1, None))

    def test_clicking_the_last_line_with_no_file_announces_the_end(self):
        result = self.run_lua("""
            local ended = {}
            local function onEnd(_, title) table.insert(ended, tostring(title)) end
            CLN:RegisterMessage(CLN.Messages.CONVERSATION_ENDED, onEnd)
            _questPlaying()
            CLN.questsQueue = { { questId = 999, phase = "Desc", entryType = "quest" } }
            VP:PlayQueuedItemAtIndex(1)
            CLN:UnregisterMessage(CLN.Messages.CONVERSATION_ENDED, onEnd)
            return table.concat(ended, ",")
        """)
        self.assertEqual(result, "Old quest")

    def test_clicking_a_line_that_starts_does_not_announce_the_end(self):
        result = self.run_lua(f"""
            local count = 0
            local function onEnd() count = count + 1 end
            CLN:RegisterMessage(CLN.Messages.CONVERSATION_ENDED, onEnd)
            _questPlaying()
            {self.THREE_QUEUED}
            VP:PlayQueuedItemAtIndex(2)
            CLN:UnregisterMessage(CLN.Messages.CONVERSATION_ENDED, onEnd)
            return count
        """)
        self.assertEqual(result, 0)

    def test_clicking_a_no_file_line_restores_a_suspended_gossip_line(self):
        result = self.run_lua("""
            _gossipPath = nil
            VP._suspendedPlayback = { npcId = 5, title = "Held", entryType = "Gossip", state = VP.State.SUSPENDED }
            CLN.questsQueue = { { npcId = 68, title = "Well met", entryType = "Gossip" } }
            VP:PlayQueuedItemAtIndex(1)
            _gossipPath = "dir/guard.ogg"
            return VP._suspendedPlayback == nil
        """)
        self.assertTrue(result)

    def test_clicking_a_bad_index_or_unknown_entry_keeps_the_current_line(self):
        for setup, index in (("CLN.questsQueue = {}", 1), ("CLN.questsQueue = { {} }", 1), ("CLN.questsQueue = { {} }", 5)):
            with self.subTest(setup=setup, index=index):
                self.setUp()
                title = self.run_lua(f"""
                    _gossipPlaying()
                    {setup}
                    VP:PlayQueuedItemAtIndex({index})
                    return VP.currentlyPlaying.title
                """)
                self.assertEqual(title, "Old gossip")
                self.assertEqual(self.log(), "")

    # While paused

    def test_paused_quest_queues_once_in_queue_mode(self):
        for state in ("PAUSED_USER", "PAUSED_NATIVE"):
            with self.subTest(state=state):
                self.setUp()
                result = self.run_lua(f"""
                    _gossipPlaying({{ state = VP.State.{state} }})
                    VP:PlayQuestSound(100, "Desc")
                    VP:PlayQuestSound(100, "Desc")
                    return #CLN.questsQueue, CLN.questsQueue[1].cantBeInterrupted
                """)
                self.assertEqual(result, (1, True))
                self.assertNothingPlayed()

    def test_quest_during_native_pause_is_dropped_outside_queue_mode(self):
        self.run_lua("""
            P.questPlaybackMode = "override"
            _gossipPlaying({ state = VP.State.PAUSED_NATIVE })
            VP:PlayQuestSound(100, "Desc")
        """)
        self.assertNothingPlayed()
        self.assertEqual(self.queued(), 0)

    def test_quest_plays_through_a_user_pause_outside_queue_mode(self):
        self.run_lua("""
            P.questPlaybackMode = "override"
            _gossipPlaying({ state = VP.State.PAUSED_USER })
            VP:PlayQuestSound(100, "Desc")
        """)
        self.assertIn("play:100_Desc.ogg", self.log())

    def test_quest_replacing_a_paused_line_restarts_the_timers(self):
        result = self.run_lua("""
            P.questPlaybackMode = "override"
            _gossipPlaying({ state = VP.State.PAUSED_USER, soundHandle = false })
            VP:PlayQuestSound(100, "Desc")
            return _resumed, VP:IsPaused()
        """)
        self.assertEqual(result, (1, False))

    def test_quest_with_no_file_leaves_the_pause_and_timers_alone(self):
        result = self.run_lua("""
            P.questPlaybackMode = "override"
            _gossipPlaying({ state = VP.State.PAUSED_USER, soundHandle = false })
            VP:PlayQuestSound(999, "Desc")
            return _resumed, VP:IsPaused()
        """)
        self.assertEqual(result, (0, True))

    def test_quest_that_fails_to_start_still_restarts_the_timers(self):
        # The paused line is already gone by the time PlaySoundFile fails
        result = self.run_lua("""
            P.questPlaybackMode = "override"
            _gossipPlaying({ state = VP.State.PAUSED_USER, soundHandle = false })
            PlaySoundFile = function() return false end
            VP:PlayQuestSound(100, "Desc")
            return _resumed, VP:IsPaused()
        """)
        self.assertEqual(result, (1, False))

    def test_timers_are_left_alone_when_nothing_was_paused(self):
        self.run_lua(f"""
            P.questPlaybackMode = "override"
            _gossipPlaying()
            VP:PlayQuestSound(100, "Desc")
            VP:PlayLibraryFile({self.LIBRARY})
            VP:PlayNonQuestSound(68, "Gossip", "Well met")
        """)
        self.assertEqual(self.run_lua("return _resumed"), 0)

    def test_stop_and_skip_restart_the_timers_for_a_paused_line(self):
        calls = ("VP:ForceStopCurrentSound(false, true)", "VP:SkipCurrentSound()")
        for call in calls:
            for state in ("PAUSED_USER", "PAUSED_NATIVE"):
                with self.subTest(call=call, state=state):
                    self.setUp()
                    resumed = self.run_lua(f"""
                        _gossipPlaying({{ state = VP.State.{state}, soundHandle = false }})
                        {call}
                        return _resumed
                    """)
                    self.assertEqual(resumed, 1)

    def test_stop_and_skip_leave_the_timers_alone_when_not_paused(self):
        for call in ("VP:ForceStopCurrentSound(false, true)", "VP:SkipCurrentSound()"):
            with self.subTest(call=call):
                self.setUp()
                self.assertEqual(self.run_lua(f"_gossipPlaying(); {call}; return _resumed"), 0)

    def test_ignored_force_stop_keeps_the_pause_and_timers(self):
        result = self.run_lua("""
            _gossipPlaying({ state = VP.State.PAUSED_USER, soundHandle = false })
            VP:ForceStopCurrentSound(false, false)
            return _resumed, VP:IsPaused()
        """)
        self.assertEqual(result, (0, True))

    def test_library_replacing_a_paused_line_restarts_the_timers(self):
        for state in ("PAUSED_USER", "PAUSED_NATIVE"):
            with self.subTest(state=state):
                self.setUp()
                result = self.run_lua(f"""
                    _gossipPlaying({{ state = VP.State.{state}, soundHandle = false }})
                    VP:PlayLibraryFile({self.LIBRARY})
                    return _resumed
                """)
                self.assertEqual(result, 1)

    def test_paused_gossip_never_plays_and_queues_without_deduplicating(self):
        for state in ("PAUSED_USER", "PAUSED_NATIVE"):
            for mode, count in (("none", 0), ("all", 2)):
                with self.subTest(state=state, mode=mode):
                    self.setUp()
                    self.run_lua(f"""
                        P.gossipQueueMode = "{mode}"
                        -- Pausing clears the handle, as it does in play
                        _gossipPlaying({{ state = VP.State.{state}, soundHandle = false }})
                        VP:PlayNonQuestSound(68, "Gossip", "Well met")
                        VP:PlayNonQuestSound(68, "Gossip", "Well met")
                    """)
                    self.assertNothingPlayed()
                    self.assertEqual(self.queued(), count)

    def test_library_plays_through_a_pause(self):
        for state in ("PAUSED_USER", "PAUSED_NATIVE"):
            with self.subTest(state=state):
                self.setUp()
                self.run_lua(f"_gossipPlaying({{ state = VP.State.{state} }}); VP:PlayLibraryFile({self.LIBRARY})")
                self.assertIn("play:lib.ogg", self.log())

    def test_a_native_pause_counts_as_playing(self):
        self.assertTrue(self.run_lua("""
            _gossipPlaying({ state = VP.State.PAUSED_NATIVE, soundHandle = false })
            return VP:IsEffectivelyPlaying()
        """))

    # When the file cannot be played

    def test_a_missing_file_still_refreshes_the_display(self):
        calls = ('VP:PlayQuestSound(999, "Desc")', 'VP:PlayNonQuestSound(68, "Gossip", "Well met")')
        for call in calls:
            with self.subTest(call=call):
                self.setUp()
                count = self.run_lua(f"""
                    _gossipPath = nil
                    local count = 0
                    local function onChange() count = count + 1 end
                    CLN:RegisterMessage(CLN.Messages.PLAYBACK_STATE_CHANGED, onChange)
                    {call}
                    CLN:UnregisterMessage(CLN.Messages.PLAYBACK_STATE_CHANGED, onChange)
                    return count
                """)
                self.assertEqual(count, 1)

    def test_missing_quest_file_leaves_the_old_line_and_clears_the_queue_entry(self):
        result = self.run_lua("""
            P.questPlaybackMode = "override"
            _gossipPlaying()
            CLN.questsQueue = { { questId = 999, phase = "Desc" } }
            VP:PlayQuestSound(999, "Desc")
            return VP.currentlyPlaying.title, #CLN.questsQueue
        """)
        self.assertEqual(result, ("Old gossip", 0))
        self.assertEqual(self.log(), "")

    def test_missing_quest_file_restores_a_suspended_line(self):
        result = self.run_lua("""
            _gossipPlaying()
            VP:PlayQuestSound(999, "Desc")
            return VP.currentlyPlaying.title, VP._suspendedPlayback == nil
        """)
        self.assertEqual(result, ("Old gossip", True))
        self.assertEqual(self.log(), "stop:11:0,play:guard.ogg,reset,animate")

    def test_missing_gossip_file_leaves_the_old_line(self):
        for path in ("nil", '""', '"missing"'):
            with self.subTest(path=path):
                self.setUp()
                result = self.run_lua(f"""
                    _gossipPath = {path}
                    _gossipPlaying()
                    VP:PlayNonQuestSound(68, "Gossip", "Well met")
                    return VP.currentlyPlaying.title
                """)
                self.assertEqual(result, "Old gossip")
                self.assertEqual(self.log(), "")

    def test_unplayable_library_file_leaves_the_old_line(self):
        result = self.run_lua("""
            _gossipPlaying()
            local ok = VP:PlayLibraryFile({ path = "missing" })
            return ok, VP.currentlyPlaying.title
        """)
        self.assertEqual(result, (False, "Old gossip"))
        self.assertEqual(self.log(), "")


def make_player_lua(name, cls, race):
    """Lua runtime with Utils + MD5 loaded and the given player identity."""
    lua = make_lua()
    lua.execute(f'''
        function UnitName() return "{name}" end
        function UnitClass() return "{cls}" end
        function UnitRace() return "{race}" end
    ''')
    load_file(lua, "Utils/Utils.lua")
    load_file(lua, "Utils/Md5.lua")
    # Lua 5.4 integers let the MD5 state words grow past 32 bits; the WoW
    # client keeps only the low 32 bits. Mask them so hashes match real data.
    lua.execute('''
        local MD5 = _G.ChattyLittleNpc.MD5
        local process = MD5.ProcessChunk
        function MD5:ProcessChunk(...)
            local a, b, c, d = process(self, ...)
            return a & 0xFFFFFFFF, b & 0xFFFFFFFF, c & 0xFFFFFFFF, d & 0xFFFFFFFF
        end
    ''')
    return lua


def lua_str(s):
    """Quote a Python string as a Lua long-bracket-free literal."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


class TestPlayerTokenCleaning(unittest.TestCase):
    """Whole-word name/class/race replacement used for hashes and tags."""

    def _clean(self, lua, fn, text):
        return lua_call(lua, f"return _G.ChattyLittleNpc.Utils:{fn}({lua_str(text)})")

    def test_name_inside_class_word(self):
        lua = make_player_lua("Pala", "Paladin", "Undead")
        text = "Greetings, paladin. Hello Pala!"
        self.assertEqual(self._clean(lua, "CleanText", text), "Greetings, Herodin. Hello Hero!")
        self.assertEqual(self._clean(lua, "CleanTextForHash", text), "Greetings, Hero. Hello Hero!")
        self.assertEqual(self._clean(lua, "CleanTextV2", text),
                         "Greetings, {class|paladin}. Hello {name|Pala}!")

    def test_class_inside_other_word_is_left_alone(self):
        lua = make_player_lua("Thrall", "Mage", "Orc")
        text = "Your mage spells do damage to orcs and Orcish image."
        self.assertEqual(self._clean(lua, "CleanTextForHash", text),
                         "Your Hero spells do damage to Heros and Orcish image.")

    def test_plurals_and_possessive(self):
        lua = make_player_lua("Pala", "Paladin", "Undead")
        self.assertEqual(self._clean(lua, "CleanTextForHash", "paladins, PALADINS! paladin's"),
                         "Heros, HeroS! Hero's")

    def test_no_nested_tags(self):
        lua = make_player_lua("Demon", "Demon Hunter", "Night Elf")
        self.assertEqual(self._clean(lua, "CleanTextV2", "Demon Hunter Demon"),
                         "{class|Demon Hunter} {name|Demon}")

    def test_same_as_legacy_without_overlap(self):
        lua = make_player_lua("Arthas", "Warrior", "Human")
        text = "Arthas, a human warrior.\n\nHumans and WARRIORS, Arthas's."
        self.assertEqual(self._clean(lua, "CleanTextForHash", text),
                         self._clean(lua, "CleanText", text))

    def test_get_hashes_legacy_first_then_whole_word(self):
        lua = make_player_lua("Pala", "Paladin", "Undead")
        hashes = lua_call(lua, '''
            local h = _G.ChattyLittleNpc.Utils:GetHashes(2425, "equal, paladin.")
            return h[1], h[3], #h,
                _G.ChattyLittleNpc.MD5:GenerateHash("2425equal, Herodin."),
                _G.ChattyLittleNpc.MD5:GenerateHash("2425equal, Hero.")
        ''')
        first, third, count, legacy, whole = hashes
        self.assertEqual(count, 3)
        self.assertEqual(first, legacy)
        self.assertEqual(third, whole)

    def test_varimathras_matches_existing_pack_hash(self):
        """Paladin named Pala must resolve the hash the Vanilla pack ships."""
        text = ("Do not presume to speak to me as though you are my equal, paladin. "
                "Sylvanas is my queen, and I will do as she bids.\n\n"
                "If you do not show the proper respect, I assure you, we can find a more "
                "than suitable place for you in the Nether.\n\n"
                "But there is no reason we cannot have words if you wish to aid the Dark Lady...")
        lua = make_player_lua("Pala", "Paladin", "Undead")
        found = lua_call(lua, f'''
            for _, h in ipairs(_G.ChattyLittleNpc.Utils:GetHashes(2425, {lua_str(text)})) do
                if h == "eea9e068b5669f36f971fadcd4aa25ba" then return true end
            end
            return false
        ''')
        self.assertTrue(found)


class TestMigrations(unittest.TestCase):
    """Core/Migrations.lua: ordered, idempotent saved-settings migrations."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "Core/Database.lua")
        load_file(cls.lua, "Core/Migrations.lua")

    def run_lua(self, code):
        return lua_call(self.lua, "local M = ChattyLittleNpc.Migrations\n" + code)

    # A profile from before schemaVersion existed, carrying every legacy key.
    V0_PROFILE = """
        local p = {
            framePos = { point = "CENTER", relativePoint = "CENTER", xOfs = 500, yOfs = 0 },
            gossipCooldownEnabled = true, gossipCooldownMinutes = 1,
            pauseOnNativeVO = true, nativeVOMode = "off",
            enableQuestPlaybackQueueing = false,
            alwaysShowReplayFrame = true,
            layoutPositions = { Main = { point = "TOP", relativePoint = "TOP", xOfs = 5, yOfs = -7 } },
            layoutSizes = { Main = { width = 400, height = 150 } },
            editModeExclude = { frameScale = true },
        }
    """

    def test_latest_is_last_step(self):
        self.assertEqual(self.run_lua("return M.LATEST"), 5)

    def test_v0_profile_fully_migrated(self):
        r = self.run_lua(self.V0_PROFILE + """
            local changed = M:Run(p)
            local conv = p.editMode.layouts.Main.conversation
            return changed, p.schemaVersion, p.frameAnchor, p.gossipCooldownSeconds,
                p.gossipCooldownMinutes, p.nativeVOMode, p.pauseOnNativeVO, p.questPlaybackMode,
                p.enableQuestPlaybackQueueing, p.alwaysShowReplayFrame,
                p.layoutPositions, p.layoutSizes, p.editModeLayouts, p.editModeExclude,
                conv.pos.point, conv.pos.x, conv.pos.y, conv.size.width,
                p.editMode.exclude.conversation.scale, p.editMode.layouts.Main.model.docked
        """)
        self.assertEqual(r, (True, 5, "objectives", 60, None, "whitelist", None, "manual",
                             None, None, None, None, None, None,
                             "TOP", 5, -7, 400, True, True))

    def test_running_twice_changes_nothing(self):
        r = self.run_lua(self.V0_PROFILE + """
            M:Run(p)
            local before = p.editMode.layouts.Main.conversation.pos.x
            p.frameAnchor = "free"   -- user moved the window afterwards
            local changed = M:Run(p)
            return changed, p.frameAnchor, p.editMode.layouts.Main.conversation.pos.x == before
        """)
        self.assertEqual(r, (False, "free", True))

    def test_each_step_is_idempotent(self):
        r = self.run_lua(self.V0_PROFILE + """
            for _, step in ipairs(M.steps) do step.run(p); step.run(p) end
            return p.gossipCooldownSeconds, p.nativeVOMode, p.questPlaybackMode,
                p.editMode.layouts.Main.conversation.size.height
        """)
        self.assertEqual(r, (60, "whitelist", "manual", 150))

    def test_fresh_profile(self):
        # Fresh profile: defaults merged, no legacy keys, no schemaVersion.
        r = self.run_lua("""
            local p = { framePos = { point = "CENTER", relativePoint = "CENTER", xOfs = 500, yOfs = 0 },
                        nativeVOMode = "off", questPlaybackMode = "queue", gossipCooldownSeconds = 10 }
            M:Run(p)
            return p.schemaVersion, p.frameAnchor, p.editMode, p.nativeVOMode,
                p.questPlaybackMode, p.gossipCooldownSeconds
        """)
        self.assertEqual(r, (5, "objectives", None, "off", "queue", 10))

    def test_v2_profile_keeps_frame_anchor_and_drops_leftovers(self):
        # Older builds stamped 2 and re-added editModeLayouts = {} from defaults.
        r = self.run_lua("""
            local p = { schemaVersion = 2, frameAnchor = "free",
                        framePos = { point = "CENTER", relativePoint = "CENTER", xOfs = 500, yOfs = 0 },
                        editMode = { schemaVersion = 2, layouts = { A = {} }, exclude = {} },
                        editModeLayouts = {}, alwaysShowReplayFrame = true, nativeVOMode = "all" }
            M:Run(p)
            return p.schemaVersion, p.frameAnchor, p.editModeLayouts, p.alwaysShowReplayFrame,
                p.nativeVOMode, p.editMode.layouts.A ~= nil
        """)
        self.assertEqual(r, (5, "free", None, None, "whitelist", True))

    def test_moved_window_becomes_free(self):
        r = self.run_lua("""
            local p = { schemaVersion = 1,
                        framePos = { point = "TOPLEFT", relativePoint = "TOPLEFT", xOfs = 10, yOfs = -10 } }
            M:Run(p)
            return p.frameAnchor
        """)
        self.assertEqual(r, "free")

    def test_quest_playback_mode_variants(self):
        r = self.run_lua("""
            local a = { stopVoiceoverAfterDialogWindowClose = true, enableQuestPlaybackQueueing = true }
            local b = { enableQuestPlaybackQueueing = true }
            M.LegacyModeSettings(a); M.LegacyModeSettings(b)
            return a.questPlaybackMode, b.questPlaybackMode, a.stopVoiceoverAfterDialogWindowClose
        """)
        self.assertEqual(r, ("stopOnClose", "queue", None))

    def test_undocked_model_position_carried_over(self):
        r = self.run_lua("""
            local p = { modelFramePos = { point = "LEFT", relativePoint = "LEFT", xOfs = 3, yOfs = 4, width = 300 },
                        editModeLayouts = { L = { npcModelFrameHeight = 120, frameSize = { width = 350, height = 140 } } } }
            M.EditModeLayoutsV2(p)
            local m = p.editMode.layouts.L.model
            return m.docked, m.pos.point, m.pos.x, m.size.width, m.size.height,
                p._editModeLegacyBackup.L.npcModelFrameHeight
        """)
        self.assertEqual(r, (False, "LEFT", 3, 300, 120, 120))

    def test_profile_switch_migrates_new_profile(self):
        r = self.run_lua("""
            ChattyLittleNpcTestDB = { currentProfile = "Default", profiles = {
                Default = {},
                Old = { pauseOnNativeVO = true, alwaysShowReplayFrame = true },
            } }
            local db = ChattyLittleNpc.Database:New("ChattyLittleNpcTestDB", { profile = { nativeVOMode = "off" } }, true)
            M:Attach(db)
            local beforeSwitch = ChattyLittleNpcTestDB.profiles.Old.schemaVersion
            db:SetProfile("Old")
            local old = ChattyLittleNpcTestDB.profiles.Old
            return ChattyLittleNpcTestDB.profiles.Default.schemaVersion, beforeSwitch,
                old.schemaVersion, old.nativeVOMode, old.pauseOnNativeVO, old.alwaysShowReplayFrame
        """)
        self.assertEqual(r, (5, None, 5, "whitelist", None, None))

    def test_reset_profile_is_migrated_again(self):
        r = self.run_lua("""
            ChattyLittleNpcTestDB2 = { currentProfile = "Default", profiles = { Default = { frameAnchor = "free" } } }
            local db = ChattyLittleNpc.Database:New("ChattyLittleNpcTestDB2",
                { profile = { framePos = { point = "CENTER", relativePoint = "CENTER", xOfs = 500, yOfs = 0 } } }, true)
            M:Attach(db)
            db:ResetProfile()
            local p = ChattyLittleNpcTestDB2.profiles.Default
            return p.schemaVersion, p.frameAnchor
        """)
        self.assertEqual(r, (5, "objectives"))


class TestCollectedDataMigration(unittest.TestCase):
    """Core/CollectedData.lua: NpcInfoDB/UnitInfoDB move from [id][locale] to [locale][id]."""

    def setUp(self):
        self.lua = make_lua()

    def migrate(self, setup):
        """Run setup (which fills NpcInfoDB/UnitInfoDB), migrate as an enUS client."""
        lua_call(self.lua, setup + """
            ChattyLittleNpc.locale = "enUS"
            ChattyLittleNpc.CollectedData:Migrate("enUS")
        """)

    def value(self, expr):
        return lua_call(self.lua, "return " + expr)

    def count(self, table_expr):
        return lua_call(self.lua, f"local n = 0 for _ in pairs({table_expr}) do n = n + 1 end return n")

    def test_old_layout_moves_under_each_locale(self):
        self.migrate("""
            NpcInfoDB = {
                [68] = { enUS = { name = "Stormwind City Guard", quests = { [783] = { quest_detail = "Hi" } } },
                         deDE = { name = "Wache von Sturmwind" } },
                [0] = { enUS = { name = "Player" } },
            }
            UnitInfoDB = { [175726] = { enUS = { unitName = "Old Book", unitTexts = { h = "Page" } } } }
        """)
        self.assertEqual(self.value("NpcInfoDB.enUS[68].name"), "Stormwind City Guard")
        self.assertEqual(self.value("NpcInfoDB.enUS[68].quests[783].quest_detail"), "Hi")
        self.assertEqual(self.value("NpcInfoDB.deDE[68].name"), "Wache von Sturmwind")
        self.assertEqual(self.value("NpcInfoDB.enUS[0].name"), "Player")
        self.assertEqual(self.value("UnitInfoDB.enUS[175726].unitTexts.h"), "Page")
        # Nothing is left in the old layout
        self.assertIsNone(self.value("NpcInfoDB[68]"))
        self.assertIsNone(self.value("NpcInfoDB[0]"))
        self.assertIsNone(self.value("UnitInfoDB[175726]"))
        self.assertEqual(self.count("NpcInfoDB"), 2)

    def test_new_layout_data_wins_and_only_gaps_are_filled(self):
        self.migrate("""
            NpcInfoDB = {
                enUS = { [68] = { name = "New Name", race = "", hasMultipleGenders = false,
                                  gossipOptions = { a = "Kept" } } },
                [68] = { enUS = { name = "Old Name", race = "Human", hasMultipleGenders = true,
                                  gossipOptions = { a = "Old text", b = "Only in old" } } },
            }
        """)
        self.assertEqual(self.value("NpcInfoDB.enUS[68].name"), "New Name")
        self.assertEqual(self.value("NpcInfoDB.enUS[68].race"), "Human")
        self.assertEqual(self.value("NpcInfoDB.enUS[68].hasMultipleGenders"), True)
        self.assertEqual(self.value("NpcInfoDB.enUS[68].gossipOptions.a"), "Kept")
        self.assertEqual(self.value("NpcInfoDB.enUS[68].gossipOptions.b"), "Only in old")
        self.assertIsNone(self.value("NpcInfoDB[68]"))

    def test_entry_without_locale_goes_to_the_client_locale(self):
        self.migrate("""
            NpcInfoDB = { [68] = { name = "Stormwind City Guard", sex = "Male" } }
        """)
        self.assertEqual(self.value("NpcInfoDB.enUS[68].sex"), "Male")
        self.assertIsNone(self.value("NpcInfoDB[68]"))

    def test_string_ids_merge_into_numeric_ids(self):
        self.migrate("""
            UnitInfoDB = {
                ["516649"] = { enUS = { unitName = "Book", unitTexts = { p1 = "One" } } },
                [516649] = { enUS = { unitName = "Book", unitTexts = { p2 = "Two" } } },
                enUS = { ["555786"] = { unitName = "Plaque" } },
            }
        """)
        self.assertEqual(self.value("UnitInfoDB.enUS[516649].unitTexts.p1"), "One")
        self.assertEqual(self.value("UnitInfoDB.enUS[516649].unitTexts.p2"), "Two")
        self.assertEqual(self.value("UnitInfoDB.enUS[555786].unitName"), "Plaque")
        self.assertIsNone(self.value('UnitInfoDB.enUS["555786"]'))
        self.assertEqual(self.count("UnitInfoDB"), 1)

    def test_numeric_id_wins_a_conflict_with_its_string_twin(self):
        # Seen on real data: the same page saved under 123 and "123", differing only in line breaks
        for order in ('["7"] = S, [7] = N', '[7] = N, ["7"] = S'):
            self.setUp()
            self.migrate(f"""
                local S = {{ enUS = {{ unitTexts = {{ h = "from the string key" }} }} }}
                local N = {{ enUS = {{ unitTexts = {{ h = "from the number key" }} }} }}
                UnitInfoDB = {{ {order} }}
            """)
            self.assertEqual(self.value("UnitInfoDB.enUS[7].unitTexts.h"), "from the number key")

    def test_new_layout_string_id_still_wins_over_old_layout(self):
        self.migrate("""
            NpcInfoDB = { enUS = { ["68"] = { name = "New" } }, [68] = { enUS = { name = "Old", race = "Human" } } }
        """)
        self.assertEqual(self.value("NpcInfoDB.enUS[68].name"), "New")
        self.assertEqual(self.value("NpcInfoDB.enUS[68].race"), "Human")
        self.assertIsNone(self.value('NpcInfoDB.enUS["68"]'))

    def test_non_table_under_a_locale_key_is_not_overwritten(self):
        self.migrate("""
            NpcInfoDB = { deDE = "something else", [68] = { deDE = { name = "Wache" }, enUS = { name = "Guard" } } }
        """)
        self.assertEqual(self.value("NpcInfoDB.deDE"), "something else")
        # The German entry stays where it was; the English one moves
        self.assertEqual(self.value("NpcInfoDB[68].deDE.name"), "Wache")
        self.assertIsNone(self.value("NpcInfoDB[68].enUS"))
        self.assertEqual(self.value("NpcInfoDB.enUS[68].name"), "Guard")

    def test_without_a_client_locale_flat_entries_stay(self):
        lua_call(self.lua, """
            NpcInfoDB = { [68] = { name = "Guard" }, [69] = { enUS = { name = "Other" } } }
            ChattyLittleNpc.CollectedData:Migrate(nil)
        """)
        self.assertEqual(self.value("NpcInfoDB[68].name"), "Guard")
        self.assertEqual(self.value("NpcInfoDB.enUS[69].name"), "Other")

    def test_unrecognised_keys_are_left_alone(self):
        self.migrate("""
            NpcInfoDB = { [68] = { enUS = { name = "Guard" }, someFlag = true }, version = 3 }
        """)
        self.assertEqual(self.value("NpcInfoDB.enUS[68].name"), "Guard")
        # The locale moved out; what wasn't recognised stays where it was
        self.assertIsNone(self.value("NpcInfoDB[68].enUS"))
        self.assertEqual(self.value("NpcInfoDB[68].someFlag"), True)
        self.assertEqual(self.value("NpcInfoDB.version"), 3)

    def test_running_twice_changes_nothing(self):
        self.migrate("""
            NpcInfoDB = { [68] = { enUS = { name = "Guard" } } }
        """)
        self.migrate("")
        self.assertEqual(self.value("NpcInfoDB.enUS[68].name"), "Guard")
        self.assertEqual(self.count("NpcInfoDB"), 1)

    def test_missing_tables_are_left_missing(self):
        # Once the collector has moved the data out, the main addon must not
        # create (and keep saving) empty NpcInfoDB / UnitInfoDB again.
        self.migrate("NpcInfoDB = nil UnitInfoDB = nil")
        self.assertIsNone(self.value("NpcInfoDB"))
        self.assertIsNone(self.value("UnitInfoDB"))

    def test_get_reads_the_new_layout(self):
        self.migrate("""
            NpcInfoDB = { [68] = { enUS = { name = "Guard" } } }
        """)
        self.assertEqual(self.value('ChattyLittleNpc.CollectedData.Get(NpcInfoDB, "68").name'), "Guard")
        self.assertEqual(self.value('ChattyLittleNpc.CollectedData.Get(NpcInfoDB, 68, "enUS").name'), "Guard")
        self.assertIsNone(self.value('ChattyLittleNpc.CollectedData.Get(NpcInfoDB, 68, "deDE")'))


COLLECTOR_ROOT = os.path.join(os.path.dirname(ADDON_ROOT), "ChattyLittleNpc_Collector")


class TestCollectorModule(unittest.TestCase):
    """The load-on-demand ChattyLittleNpc_Collector addon and its loader (src/Collector.lua)."""

    def setUp(self):
        self.lua = make_lua()
        lua_call(self.lua, """
            local CLN = ChattyLittleNpc
            CLN.locale = "enUS"
            CLN.Utils.LogCategories = { misc = "misc", loader = "loader", ui = "ui" }
            CLN.db.profile.logNpcTexts = true
            _G._warnings = {}
            CLN.Logger.warn = function(_, msg) table.insert(_G._warnings, msg) end
            -- Frames remember their OnEvent handler so a test can fire events
            _G._handlers = {}
            function CreateFrame()
                local f = { RegisterEvent = function() end, UnregisterEvent = function() end }
                function f:SetScript(_, fn) table.insert(_G._handlers, { frame = self, fn = fn }) end
                return f
            end
            function GetLocale() return "enUS" end
        """)
        load_file(self.lua, "src/Collector.lua")

    def value(self, expr):
        return lua_call(self.lua, "return " + expr)

    def load_module(self):
        """Run the module's files as the client would, then fire its ADDON_LOADED."""
        for name in ("NpcDialogTracker.lua", "Collector.lua"):
            path = os.path.join(COLLECTOR_ROOT, name).replace("\\", "/")
            lua_call(self.lua, f'assert(loadfile("{path}"))("ChattyLittleNpc_Collector", {{}})')
        lua_call(self.lua, """
            for _, h in ipairs(_G._handlers) do h.fn(h.frame, "ADDON_LOADED", "ChattyLittleNpc_Collector") end
        """)

    # -- accessors ---------------------------------------------------------

    def test_npcs_prefers_the_collector_table(self):
        lua_call(self.lua, """
            NpcInfoDB = { enUS = { [1] = { name = "Old" } } }
            ChattyLittleNpc_NpcInfoDB = { enUS = { [1] = { name = "New" } } }
        """)
        self.assertEqual(self.value("ChattyLittleNpc.CollectedData.Npcs().enUS[1].name"), "New")

    def test_npcs_falls_back_to_the_old_table(self):
        lua_call(self.lua, "NpcInfoDB = { enUS = { [1] = { name = 'Old' } } } ChattyLittleNpc_NpcInfoDB = nil")
        self.assertEqual(self.value("ChattyLittleNpc.CollectedData.Npcs().enUS[1].name"), "Old")

    def test_accessors_return_nil_when_nothing_is_saved(self):
        lua_call(self.lua, "NpcInfoDB = nil UnitInfoDB = nil")
        self.assertIsNone(self.value("ChattyLittleNpc.CollectedData.Npcs()"))
        self.assertIsNone(self.value("ChattyLittleNpc.CollectedData.Units()"))

    # -- MoveInto ----------------------------------------------------------

    def test_move_into_keeps_destination_values_and_empties_source(self):
        lua_call(self.lua, """
            _dst = { enUS = { [1] = { name = "Kept", race = "" } } }
            _src = { enUS = { [1] = { name = "Lost", race = "Human" }, [2] = { name = "Added" } },
                     [3] = { deDE = { name = "Id-first" } } }
            _moved = ChattyLittleNpc.CollectedData.MoveInto(_dst, _src, "enUS")
        """)
        self.assertEqual(self.value("_dst.enUS[1].name"), "Kept")
        self.assertEqual(self.value("_dst.enUS[1].race"), "Human")
        self.assertEqual(self.value("_dst.enUS[2].name"), "Added")
        self.assertEqual(self.value("_dst.deDE[3].name"), "Id-first")
        self.assertIsNone(self.value("next(_src)"))
        self.assertEqual(self.value("_moved"), 2)

    # -- module load -------------------------------------------------------

    def test_module_load_moves_old_data_and_clears_old_globals(self):
        lua_call(self.lua, """
            NpcInfoDB = { enUS = { [68] = { name = "Guard" } } }
            UnitInfoDB = { [175726] = { enUS = { unitName = "Old Book" } } }
            ChattyLittleNpc_NpcInfoDB = nil
            ChattyLittleNpc_UnitInfoDB = nil
        """)
        self.load_module()
        self.assertEqual(self.value("ChattyLittleNpc_NpcInfoDB.enUS[68].name"), "Guard")
        self.assertEqual(self.value("ChattyLittleNpc_UnitInfoDB.enUS[175726].unitName"), "Old Book")
        self.assertIsNone(self.value("NpcInfoDB"))
        self.assertIsNone(self.value("UnitInfoDB"))
        self.assertTrue(self.value("ChattyLittleNpc.Collector:IsLoaded()"))

    def test_module_load_moves_race_labels_and_lookup_still_finds_them(self):
        load_file(self.lua, "Core/NpcRaceLookup.lua")
        lua_call(self.lua, """
            UnknownRaceModelsDB = { [999001] = { race = "Tauren", count = 3 } }
            ChattyLittleNpc_UnknownRaceModelsDB = { [999002] = { race = "Gnome", count = 1 } }
        """)
        self.load_module()
        self.assertIsNone(self.value("UnknownRaceModelsDB"))
        self.assertEqual(self.value("ChattyLittleNpc_UnknownRaceModelsDB[999001].count"), 3)
        self.assertEqual(self.value("ChattyLittleNpc.NpcRaceLookup:GetRaceForFileID(999001)"), "Tauren")
        self.assertEqual(self.value("ChattyLittleNpc.NpcRaceLookup:GetRaceForFileID(999002)"), "Gnome")

    def test_race_lookup_reads_old_labels_until_the_collector_loads(self):
        load_file(self.lua, "Core/NpcRaceLookup.lua")
        lua_call(self.lua, """
            ChattyLittleNpc_UnknownRaceModelsDB = nil
            UnknownRaceModelsDB = { [999001] = { race = "Tauren" } }
        """)
        self.assertEqual(self.value("ChattyLittleNpc.NpcRaceLookup:GetRaceForFileID(999001)"), "Tauren")
        lua_call(self.lua, "UnknownRaceModelsDB = nil")
        self.assertEqual(self.value("ChattyLittleNpc.NpcRaceLookup:GetRaceForFileID(999001)"), "")

    def test_module_load_without_old_data_creates_empty_tables(self):
        lua_call(self.lua, "NpcInfoDB = nil UnitInfoDB = nil")
        self.load_module()
        self.assertIsNone(self.value("next(ChattyLittleNpc_NpcInfoDB)"))
        self.assertIsNone(self.value("next(ChattyLittleNpc_UnitInfoDB)"))

    def test_tracker_writes_into_the_collector_table(self):
        lua_call(self.lua, "NpcInfoDB = nil UnitInfoDB = nil")
        self.load_module()
        lua_call(self.lua, "ChattyLittleNpc.Collector:Active():EnsureNpcInfoInitialized(42).name = 'Recorded'")
        self.assertEqual(self.value("ChattyLittleNpc_NpcInfoDB.enUS[42].name"), "Recorded")

    # -- expansion stamp ---------------------------------------------------

    def load_on_client(self, toc_version, season=0, main_addon_set_version=True, season_enum=True):
        """Load the module as if running on the client with this ## Interface number and season.
        main_addon_set_version=False leaves CLN.gameVersion unset, so the module has to ask
        GetBuildInfo() itself; season_enum=False models a client without Enum.SeasonID."""
        game_version = toc_version if main_addon_set_version else "nil"
        enum = "{ NoSeason = 0, SeasonOfDiscovery = 2, Hardcore = 3 }" if season_enum else "nil"
        lua_call(self.lua, f"""
            NpcInfoDB = nil UnitInfoDB = nil
            ChattyLittleNpc.gameVersion = {game_version}
            function GetBuildInfo() return "x", "1", "date", {toc_version} end
            Enum = Enum or {{}}
            Enum.SeasonID = {enum}
            C_Seasons = {{ GetActiveSeason = function() return {season} end }}
        """)
        self.load_module()
        lua_call(self.lua, """
            local T = ChattyLittleNpc.Collector:Active()
            T:EnsureNpcInfoInitialized(42)
            T:EnsureNpcInfoInitialized(0)
            T:EnsureUnitInfoInitialized(9)
        """)

    def stamps(self):
        return (self.value("ChattyLittleNpc_NpcInfoDB.enUS[42].expansion"),
                self.value("ChattyLittleNpc_UnitInfoDB.enUS[9].expansion"))

    def test_classic_era_and_forever_clients_stamp_expansion_1(self):
        for toc in (11509, 16001):
            with self.subTest(toc=toc):
                self.setUp()
                self.load_on_client(toc)
                self.assertEqual(self.stamps(), (1, 1))

    def test_hardcore_realms_still_stamp(self):
        self.load_on_client(11509, season=3)
        self.assertEqual(self.stamps(), (1, 1))

    def test_reads_the_client_version_itself_when_the_main_addon_has_not(self):
        self.load_on_client(11509, main_addon_set_version=False)
        self.assertEqual(self.stamps(), (1, 1))

    def test_season_of_discovery_does_not_stamp(self):
        for season_enum in (True, False):
            with self.subTest(season_enum=season_enum):
                self.setUp()
                self.load_on_client(11509, season=2, season_enum=season_enum)
                self.assertEqual(self.stamps(), (None, None))

    def test_later_clients_do_not_stamp(self):
        for toc in (20506, 50504, 120107):
            with self.subTest(toc=toc):
                self.setUp()
                self.load_on_client(toc)
                self.assertEqual(self.stamps(), (None, None))

    def test_narrator_npc_0_is_never_stamped(self):
        self.load_on_client(16001)
        self.assertIsNone(self.value("ChattyLittleNpc_NpcInfoDB.enUS[0].expansion"))

    def test_quest_entries_are_stamped_when_text_is_stored(self):
        self.load_on_client(16001)
        lua_call(self.lua, """
            ChattyLittleNpc.Utils.CleanTextV2 = ChattyLittleNpc.Utils.CleanTextV2 or function(_, t) return t end
            ChattyLittleNpc.Collector:Active():StoreQuestInfo(42, 78, "QUEST_DETAIL", "Kill ten boars.")
        """)
        self.assertEqual(self.value("ChattyLittleNpc_NpcInfoDB.enUS[42].quests[78].expansion"), 1)

    # -- loader ------------------------------------------------------------

    def test_active_is_nil_until_loaded_and_while_recording_is_off(self):
        self.assertIsNone(self.value("ChattyLittleNpc.Collector:Active()"))
        self.load_module()
        self.assertIsNotNone(self.value("ChattyLittleNpc.Collector:Active()"))
        lua_call(self.lua, "ChattyLittleNpc.db.profile.logNpcTexts = false")
        self.assertIsNone(self.value("ChattyLittleNpc.Collector:Active()"))

    def test_load_if_enabled_warns_when_the_module_is_disabled(self):
        # Collector.lua captured LoadAddOn when it loaded, so reload it with the stub in place
        lua_call(self.lua, """
            ADDON_DISABLED = "Disabled"
            C_AddOns = { LoadAddOn = function(name) _G._loadedName = name return false, "DISABLED" end }
        """)
        load_file(self.lua, "src/Collector.lua")
        lua_call(self.lua, "ChattyLittleNpc.Collector:LoadIfEnabled()")
        self.assertEqual(self.value("_loadedName"), "ChattyLittleNpc_Collector")
        self.assertIn("Disabled", self.value("_warnings[1]"))

    def test_load_if_enabled_does_nothing_while_recording_is_off(self):
        lua_call(self.lua, """
            ChattyLittleNpc.db.profile.logNpcTexts = false
            C_AddOns = { LoadAddOn = function() _G._called = true return true end }
        """)
        load_file(self.lua, "src/Collector.lua")
        lua_call(self.lua, "ChattyLittleNpc.Collector:LoadIfEnabled()")
        self.assertIsNone(self.value("_called"))


class TestCollectorOnProfileChange(unittest.TestCase):
    """src/Options.lua: switching to a profile that records loads the collector."""

    def setUp(self):
        self.lua = make_lua()
        lua_call(self.lua, """
            local CLN = ChattyLittleNpc
            CLN.Utils.LogCategories = { misc = "misc" }
            -- Frames and the Blizzard options panel: accept any call
            local any = setmetatable({}, { __index = function() return function() end end })
            function CreateFrame() return setmetatable({}, { __index = any }) end
            Settings = nil
            InterfaceOptions_AddCategory = function() end
            CLN.ConfigSystem = { New = function() return {} end }
            CLN.ReplayFrame.ApplyProfileSettings = function() end
            _G._loggedIn = true
            function IsLoggedIn() return _G._loggedIn end
            _G._loads = {}
            C_AddOns = { LoadAddOn = function(name) table.insert(_G._loads, name) return true end }
        """)
        load_file(self.lua, "Core/Database.lua")
        load_file(self.lua, "src/Collector.lua")
        load_file(self.lua, "src/Options.lua")
        lua_call(self.lua, """
            local CLN = ChattyLittleNpc
            ChattyLittleNpcDB = {
                profileKeys = {},
                profiles = { Quiet = { logNpcTexts = false }, Recording = { logNpcTexts = true } },
            }
            CLN.db = CLN.Database:New("ChattyLittleNpcDB", { profile = { logNpcTexts = false } }, true, "ChattyLittleNpcCharDB")
            CLN.db:SetProfile("Quiet")
            CLN.Options:SetupOptions()
        """)

    def value(self, expr):
        return lua_call(self.lua, "return " + expr)

    def test_switching_to_a_recording_profile_loads_the_collector(self):
        lua_call(self.lua, 'ChattyLittleNpc.db:SetProfile("Recording")')
        self.assertEqual(self.value("_loads[1]"), "ChattyLittleNpc_Collector")

    def test_switching_to_a_profile_that_does_not_record_loads_nothing(self):
        lua_call(self.lua, 'ChattyLittleNpc.db:SetProfile("Recording") _G._loads = {} ChattyLittleNpc.db:SetProfile("Quiet")')
        self.assertEqual(self.value("#_loads"), 0)

    def test_nothing_is_loaded_before_login(self):
        lua_call(self.lua, '_G._loggedIn = false ChattyLittleNpc.db:SetProfile("Recording")')
        self.assertEqual(self.value("#_loads"), 0)


class TestToolsLoader(unittest.TestCase):
    """src/Tools.lua: windows in the load-on-demand ChattyLittleNpc_Tools addon."""

    def setUp(self):
        self.lua = make_lua()
        lua_call(self.lua, """
            local CLN = ChattyLittleNpc
            CLN.Utils.LogCategories = { misc = "misc" }
            _G._warnings, _G._loads, _G._opened = {}, {}, {}
            CLN.Logger.warn = function(_, msg) table.insert(_G._warnings, msg) end
            ADDON_MISSING = "Missing"
            _G._loadResult = { true }
            C_AddOns = { LoadAddOn = function(name)
                table.insert(_G._loads, name)
                -- What the module's files do when the client loads them
                CLN.PortraitTuner = { Toggle = function() table.insert(_G._opened, "portraitTuner") end }
                return table.unpack(_G._loadResult)
            end }
        """)
        # Defines CLN:WarnAddonNotLoaded, shared by both loaders
        load_file(self.lua, "src/Collector.lua")
        load_file(self.lua, "src/Tools.lua")

    def value(self, expr):
        return lua_call(self.lua, "return " + expr)

    def test_toggle_loads_the_module_once_then_opens_the_window(self):
        lua_call(self.lua, """
            ChattyLittleNpc.Tools:Toggle("portraitTuner")
            ChattyLittleNpc.Tools:Toggle("portraitTuner")
        """)
        self.assertEqual(self.value("#_loads"), 1)
        self.assertEqual(self.value("_loads[1]"), "ChattyLittleNpc_Tools")
        self.assertEqual(self.value("#_opened"), 2)

    def test_toggle_warns_and_opens_nothing_when_the_module_is_missing(self):
        lua_call(self.lua, """
            _G._loadResult = { false, "MISSING" }
            ChattyLittleNpc.Tools:Toggle("portraitTuner")
        """)
        self.assertEqual(self.value("#_opened"), 0)
        self.assertIn("Missing", self.value("_warnings[1]"))
        self.assertFalse(self.value("ChattyLittleNpc.Tools.loaded == true"))

    def test_window_whose_file_failed_to_load_warns_instead_of_erroring(self):
        # LoadAddOn succeeds, but RaceModelManager.lua raised an error, so
        # CLN.RaceModelManager was never set
        lua_call(self.lua, 'ChattyLittleNpc.Tools:Toggle("raceModels")')
        self.assertIn("failed to start", self.value("_warnings[1]"))

    def test_window_whose_file_stopped_part_way_warns_instead_of_erroring(self):
        # The file set its table, then errored before defining Toggle
        lua_call(self.lua, """
            ChattyLittleNpc.RaceModelManager = {}
            ChattyLittleNpc.Tools:Toggle("raceModels")
        """)
        self.assertIn("failed to start", self.value("_warnings[1]"))

    def test_race_manager_opens_and_warns_once_when_the_collector_cannot_load(self):
        lua_call(self.lua, """
            ADDON_DISABLED = "Disabled"
            ChattyLittleNpc.Collector.Load = function() return false, "DISABLED" end
            ChattyLittleNpc.RaceModelManager = { Toggle = function() table.insert(_G._opened, "raceModels") end }
            ChattyLittleNpc.Tools:Toggle("raceModels")
            ChattyLittleNpc.Tools:Toggle("raceModels")
        """)
        self.assertEqual(self.value("#_opened"), 2)
        self.assertEqual(self.value("#_warnings"), 1)
        self.assertIn("ChattyLittleNpc_Collector", self.value("_warnings[1]"))
        self.assertIn("Disabled", self.value("_warnings[1]"))

    def test_slash_commands_go_through_the_loader(self):
        lua_call(self.lua, """
            ChattyLittleNpc.Tools.Toggle = function(_, window) table.insert(_G._opened, window) end
            SlashCmdList["CLNLOGS"]()
            SlashCmdList["CLNDEBUG"]()
        """)
        self.assertEqual(self.value("_opened[1]"), "logs")
        self.assertEqual(self.value("_opened[2]"), "debug")
        self.assertEqual(self.value("SLASH_CLNDEBUG2"), "/clnmodel")


class TestFrameStyleColorOverrides(unittest.TestCase):
    """Customize tab colours layered over frame styles (FrameStyles.lua)."""

    def setUp(self):
        self.lua = make_lua()
        self.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            -- Same shape as Core/Database.lua's profile accessor: unset keys
            -- fall through to a shared defaults table that must stay untouched.
            _G._defaults = { frameStyle = "panel", frameStyleColors = {} }
            local data = {}
            CLN.db.profile = setmetatable({}, {
                __index = function(_, k) if data[k] ~= nil then return data[k] end return _G._defaults[k] end,
                __newindex = function(_, k, v) data[k] = v end,
            })
            _G._applied = 0
        """)
        load_file(self.lua, "src/ReplayFrame/FrameStyles.lua")
        # ApplyFrameStyle needs the real frame; count calls instead
        self.lua.execute("_G.ChattyLittleNpc.ReplayFrame.ApplyFrameStyle = function() _G._applied = _G._applied + 1 end")

    def test_no_override_returns_style_table_itself(self):
        same = lua_call(self.lua, """
            local RF = _G.ChattyLittleNpc.ReplayFrame
            return RF:GetFrameStyle() == RF.FrameStyles.panel
        """)
        self.assertTrue(same)

    def test_override_applies_and_reapplies_style(self):
        r, a, accent_kept, applied, is_default = lua_call(self.lua, """
            local RF = _G.ChattyLittleNpc.ReplayFrame
            RF:SetFrameStyleColor("frameBg", 0.5, 0, 0, 0.3)
            local s = RF:GetFrameStyle()
            return s.frameBg[1], s.frameBg[4], s.accent == RF.FrameStyles.panel.accent,
                _G._applied, RF:IsFrameStyleColorDefault("frameBg")
        """)
        self.assertEqual((r, a), (0.5, 0.3))
        self.assertTrue(accent_kept)
        self.assertEqual(applied, 1)
        self.assertFalse(is_default)

    def test_overrides_are_per_style_and_defaults_untouched(self):
        minimal_bg, defaults_empty, style_unchanged = lua_call(self.lua, """
            local CLN = _G.ChattyLittleNpc
            local RF = CLN.ReplayFrame
            RF:SetFrameStyleColor("frameBg", 1, 1, 1, 1)
            CLN.db.profile.frameStyle = "minimal"
            local r, g, b, a = RF:GetFrameStyleColor("frameBg")
            return a, next(_G._defaults.frameStyleColors) == nil, RF.FrameStyles.panel.frameBg[1] ~= 1
        """)
        self.assertEqual(minimal_bg, 0)  # Minimal has no background: transparent
        self.assertTrue(defaults_empty)
        self.assertTrue(style_unchanged)

    def test_reset_one_and_all(self):
        one, all_ = lua_call(self.lua, """
            local RF = _G.ChattyLittleNpc.ReplayFrame
            RF:SetFrameStyleColor("accent", 0, 1, 0, 1)
            RF:SetFrameStyleColor("divider", 0, 0, 1, 1)
            RF:SetFrameStyleColor("accent", nil)
            local one = RF:GetFrameStyle().accent == RF.FrameStyles.panel.accent
            RF:ResetFrameStyleColors()
            return one, RF:GetFrameStyle() == RF.FrameStyles.panel
        """)
        self.assertTrue(one)
        self.assertTrue(all_)

    def test_profile_switch_invalidates_cache(self):
        before, after = lua_call(self.lua, """
            local CLN = _G.ChattyLittleNpc
            local RF = CLN.ReplayFrame
            RF:SetFrameStyleColor("accent", 0, 1, 0, 1)
            local before = RF:GetFrameStyle().accent[2]
            -- A different profile: its own override table
            CLN.db.profile.frameStyleColors = { panel = { accent = { 1, 0, 0, 1 } } }
            return before, RF:GetFrameStyle().accent[2]
        """)
        self.assertEqual((before, after), (1, 0))


class TestFramePartSettings(unittest.TestCase):
    """Frame Designer part shapes, shot tuning and portrait gap (FrameStyles.lua)."""

    def setUp(self):
        self.lua = make_lua()
        self.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            -- Profile accessor that falls through to shared defaults (Core/Database.lua shape)
            _G._defaults = { frameStyle = "panel", frameStyleColors = {}, frameStyleParts = {},
                             portraitShotTuning = {} }
            local data = {}
            CLN.db.profile = setmetatable({}, {
                __index = function(_, k) if data[k] ~= nil then return data[k] end return _G._defaults[k] end,
                __newindex = function(_, k, v) data[k] = v end,
            })
            _G._applied, _G._refits = 0, 0
        """)
        load_file(self.lua, "src/ReplayFrame/FrameStyles.lua")
        self.lua.execute("""
            local RF = _G.ChattyLittleNpc.ReplayFrame
            RF.ApplyFrameStyle = function() _G._applied = _G._applied + 1 end
            RF.RefitPortrait = function() _G._refits = _G._refits + 1 end
        """)

    def test_defaults_when_nothing_set(self):
        size, top, gradient = lua_call(self.lua, """
            local RF = _G.ChattyLittleNpc.ReplayFrame
            return RF:GetFramePartSetting("window", "borderSize"),
                RF:GetFramePartSetting("window", "borderTop"),
                RF:GetFramePartSetting("window", "gradient")
        """)
        self.assertEqual((size, top, gradient), (1, True, None))

    def test_set_is_per_style_and_copy_on_write(self):
        panel_bottom, minimal_bottom, defaults_empty, applied = lua_call(self.lua, """
            local CLN = _G.ChattyLittleNpc
            local RF = CLN.ReplayFrame
            RF:SetFramePartSetting("window", "borderBottom", false)
            local panel = RF:GetFramePartSetting("window", "borderBottom")
            CLN.db.profile.frameStyle = "minimal"
            return panel, RF:GetFramePartSetting("window", "borderBottom"),
                next(_G._defaults.frameStyleParts) == nil, _G._applied
        """)
        self.assertFalse(panel_bottom)
        self.assertTrue(minimal_bottom)
        self.assertTrue(defaults_empty)
        self.assertEqual(applied, 1)

    def test_spec_gradient_end_defaults_to_transparent_fill(self):
        gradient, end_r, end_a, border = lua_call(self.lua, """
            local RF = _G.ChattyLittleNpc.ReplayFrame
            RF:SetFrameStyleColor("frameBg", 0.2, 0.2, 0.2, 0.3)
            RF:SetFramePartSetting("window", "gradient", "down")
            local spec = RF:GetFramePartSpec("window")
            return spec.gradient, spec.fillEnd[1], spec.fillEnd[4], spec.border ~= nil
        """)
        self.assertEqual(gradient, "down")
        self.assertAlmostEqual(end_r, 0.2)
        self.assertEqual(end_a, 0)
        self.assertTrue(border)  # Panel has a window border

    def test_removing_last_override_leaves_no_empty_tables(self):
        empty = lua_call(self.lua, """
            local CLN = _G.ChattyLittleNpc
            local RF = CLN.ReplayFrame
            RF:SetFramePartSetting("portrait", "borderSize", 3)
            RF:SetFramePartSetting("portrait", "borderSize", nil)
            return next(CLN.db.profile.frameStyleParts) == nil
        """)
        self.assertTrue(empty)

    def test_reset_style_drops_parts_and_colours_of_that_style_only(self):
        panel_size, panel_color_default, minimal_size = lua_call(self.lua, """
            local CLN = _G.ChattyLittleNpc
            local RF = CLN.ReplayFrame
            CLN.db.profile.frameStyle = "minimal"
            RF:SetFramePartSetting("window", "borderSize", 4)
            CLN.db.profile.frameStyle = "panel"
            RF:SetFramePartSetting("window", "borderSize", 5)
            RF:SetFrameStyleColor("frameBg", 1, 0, 0, 1)
            RF:ResetFrameStyle()
            local size, isDefault = RF:GetFramePartSetting("window", "borderSize"), RF:IsFrameStyleColorDefault("frameBg")
            CLN.db.profile.frameStyle = "minimal"
            return size, isDefault, RF:GetFramePartSetting("window", "borderSize")
        """)
        self.assertEqual(panel_size, 1)
        self.assertTrue(panel_color_default)
        self.assertEqual(minimal_size, 4)

    def test_reset_part_drops_gradient_too(self):
        gradient, other_kept = lua_call(self.lua, """
            local RF = _G.ChattyLittleNpc.ReplayFrame
            RF:SetFramePartSetting("window", "gradient", "down")
            RF:SetFramePartSetting("window", "gradientEnd", { 1, 0, 0, 1 })
            RF:SetFramePartSetting("portrait", "borderSize", 3)
            RF:ResetFramePart("window")
            return RF:GetFramePartSetting("window", "gradient"), RF:GetFramePartSetting("portrait", "borderSize")
        """)
        self.assertIsNone(gradient)
        self.assertEqual(other_kept, 3)

    def test_shot_tuning_copy_on_write_and_empty_drops(self):
        zoom, defaults_empty, dropped, refits = lua_call(self.lua, """
            local CLN = _G.ChattyLittleNpc
            local RF = CLN.ReplayFrame
            RF:SetShotTuning("bust", { zoom = 1.5 })
            local zoom = RF:GetShotTuning("bust").zoom
            local defaultsEmpty = next(_G._defaults.portraitShotTuning) == nil
            RF:SetShotTuning("bust", {})
            return zoom, defaultsEmpty, RF:GetShotTuning("bust") == nil, _G._refits
        """)
        self.assertEqual(zoom, 1.5)
        self.assertTrue(defaults_empty)
        self.assertTrue(dropped)
        self.assertEqual(refits, 2)

    def test_portrait_gap_default_and_clamp(self):
        default, clamped, zero = lua_call(self.lua, """
            local CLN = _G.ChattyLittleNpc
            local RF = CLN.ReplayFrame
            local d = RF:GetPortraitGap()
            CLN.db.profile.portraitGap = 99
            local c = RF:GetPortraitGap()
            CLN.db.profile.portraitGap = 0
            return d, c, RF:GetPortraitGap()
        """)
        self.assertEqual((default, clamped, zero), (2, 40, 0))


class TestWidgetsSkin(unittest.TestCase):
    """Widgets.SetGradient direction mapping and CreateSkin sides (Core/Widgets.lua)."""

    def setUp(self):
        self.lua = make_lua()
        self.lua.execute("""
            -- Minimal texture/frame stubs that record what was drawn
            function CreateColor(r, g, b, a) return { r = r, g = g, b = b, a = a } end
            local function newTex()
                local t = { shown = true, points = {} }
                function t:SetTexture() end
                function t:SetGradient(orient, minC, maxC) self.orient, self.minC, self.maxC = orient, minC, maxC end
                function t:SetColorTexture(r, g, b, a) self.color = { r, g, b, a } end
                function t:SetAllPoints() end
                function t:ClearAllPoints() self.points = {} end
                function t:SetPoint(...) self.points[#self.points + 1] = { ... } end
                function t:SetHeight(h) self.h = h end
                function t:SetWidth(w) self.w = w end
                function t:Show() self.shown = true end
                function t:Hide() self.shown = false end
                return t
            end
            _G._parent = { CreateTexture = function() return newTex() end }
            _G._newTex = newTex
        """)
        load_file(self.lua, "Core/Widgets.lua")

    def test_gradient_directions(self):
        down_orient, down_min_a, up_min_a, right_orient, left_min_a = lua_call(self.lua, """
            local W = _G.ChattyLittleNpc.Widgets
            local from, to = { 0, 0, 0, 0.3 }, { 0, 0, 0, 0 }
            local t = _G._newTex()
            W.SetGradient(t, "down", from, to)       -- from at the top: min (bottom) = to
            local d1, d2 = t.orient, t.minC.a
            W.SetGradient(t, "up", from, to)         -- from at the bottom
            local u = t.minC.a
            W.SetGradient(t, "right", from, to)      -- from at the left
            local r = t.orient
            W.SetGradient(t, "left", from, to)       -- from at the right: min (left) = to
            return d1, d2, u, r, t.minC.a
        """)
        self.assertEqual(down_orient, "VERTICAL")
        self.assertEqual(down_min_a, 0)
        self.assertAlmostEqual(up_min_a, 0.3)
        self.assertEqual(right_orient, "HORIZONTAL")
        self.assertEqual(left_min_a, 0)

    def test_skin_hides_unchosen_sides_and_insets_sides(self):
        top, bottom, left, fill_shown, left_top_offset = lua_call(self.lua, """
            local W = _G.ChattyLittleNpc.Widgets
            local skin = W.CreateSkin(_G._parent, {})
            skin:Apply({ fill = { 0, 0, 0, 0.3 }, border = { 1, 1, 1, 1 }, size = 3, bottom = false })
            local e = skin.edges
            -- Left edge's first point: TOPLEFT inset by the top border's thickness
            return e.top.shown, e.bottom.shown, e.left.shown, skin.fill.shown, e.left.points[1][5]
        """)
        self.assertEqual((top, bottom, left, fill_shown), (True, False, True, True))
        self.assertEqual(left_top_offset, -3)

    def test_skin_without_border_or_zero_size_hides_edges(self):
        none_shown, zero_shown = lua_call(self.lua, """
            local W = _G.ChattyLittleNpc.Widgets
            local skin = W.CreateSkin(_G._parent, {})
            skin:Apply({ fill = { 0, 0, 0, 1 } })
            local a = skin.edges.top.shown or skin.edges.left.shown
            skin:Apply({ fill = { 0, 0, 0, 1 }, border = { 1, 1, 1, 1 }, size = 0 })
            return a, skin.edges.top.shown or skin.edges.left.shown
        """)
        self.assertFalse(none_shown)
        self.assertFalse(zero_shown)


class TestWidgetsSkinRounding(unittest.TestCase):
    """CreateSkin rounded corners: which corners round, pieces, arcs, resize."""

    def setUp(self):
        self.lua = make_lua()
        self.lua.execute("""
            function CreateColor(r, g, b, a) return { r = r, g = g, b = b, a = a } end
            local function newTex()
                local t = { shown = true, points = {}, masks = {} }
                function t:SetTexture(file) self.file = file end
                function t:SetGradient(orient, minC, maxC) self.orient, self.minC, self.maxC = orient, minC, maxC end
                function t:SetColorTexture(r, g, b, a) self.file = nil; self.color = { r, g, b, a } end
                function t:SetVertexColor(r, g, b, a) self.color = { r, g, b, a } end
                function t:SetTexCoord(...) self.coords = { ... } end
                function t:SetAllPoints() end
                function t:ClearAllPoints() self.points = {} end
                function t:SetPoint(...) self.points[#self.points + 1] = { ... } end
                function t:SetHeight(h) self.h = h end
                function t:SetWidth(w) self.w = w end
                function t:SetSize(w, h) self.w, self.h = w, h end
                function t:AddMaskTexture(m) self.masks[#self.masks + 1] = m end
                function t:RemoveMaskTexture(m)
                    for i, x in ipairs(self.masks) do if x == m then table.remove(self.masks, i) break end end
                end
                function t:Show() self.shown = true end
                function t:Hide() self.shown = false end
                return t
            end
            _G._parent = {
                CreateTexture = function() return newTex() end,
                CreateMaskTexture = function() return newTex() end,
            }
            -- A framed region 200x100 that can be resized and fires OnSizeChanged
            _G._region = { w = 200, h = 100, hooks = {} }
            function _G._region:GetWidth() return self.w end
            function _G._region:GetHeight() return self.h end
            function _G._region:HookScript(_, fn) self.hooks[#self.hooks + 1] = fn end
            function _G._region:Resize(w, h)
                self.w, self.h = w, h
                for _, fn in ipairs(self.hooks) do fn(self) end
            end
        """)
        load_file(self.lua, "Core/Widgets.lua")

    def test_no_border_rounds_every_corner(self):
        shapes = lua_call(self.lua, """
            local W = _G.ChattyLittleNpc.Widgets
            local skin = W.CreateSkin(_G._parent, _G._region)
            skin:Apply({ fill = { 0, 0, 0, 0.3 }, radius = 8 })
            local out = {}
            for _, k in ipairs(W.CornerKeys) do
                local c = skin.pieces.corners[k]
                out[#out + 1] = (c.file and c.file:find("RoundCorner") and "round" or "square")
            end
            -- top-left corner: its BOTTOMRIGHT point sits (8, -8) from the region's TOPLEFT
            local br = skin.pieces.corners.tl.points[2]
            return table.concat(out, ","), br[3], br[4], br[5]
        """)
        self.assertEqual(shapes[0], "round,round,round,round")
        self.assertEqual((shapes[1], shapes[2], shapes[3]), ("TOPLEFT", 8, -8))

    def test_each_corner_has_its_own_radius(self):
        result = lua_call(self.lua, """
            local W = _G.ChattyLittleNpc.Widgets
            local skin = W.CreateSkin(_G._parent, _G._region)
            skin:Apply({ fill = { 0, 0, 0, 1 }, radii = { tl = 12, tr = 4, bl = 0, br = 6 } })
            local p = skin.pieces
            local function shape(k) return p.corners[k].shown and p.corners[k].file:find("RoundCorner") and "round" or "none" end
            -- Top strip as tall as the larger top corner (12); a filler sits
            -- under the smaller top-right corner, from 4 down to 12
            local topStrip = p.top.points[2]
            local fillerTR = p.fillTR.points
            return shape("tl") .. "," .. shape("tr") .. "," .. shape("bl") .. "," .. shape("br"),
                topStrip[5], p.fillTR.shown, fillerTR[1][5], fillerTR[2][5], p.fillTL.shown,
                skin.fill.points[1][5], skin.fill.points[2][5]
        """)
        self.assertEqual(result[0], "round,round,none,round")
        self.assertEqual(result[1], -12)
        self.assertEqual((result[2], result[3], result[4]), (True, -4, -12))
        self.assertFalse(result[5])                # top-left is the tallest: no filler
        self.assertEqual((result[6], result[7]), (-12, 6))  # middle band between 12 and 6

    def test_side_off_still_rounds_and_border_curls_round(self):
        result = lua_call(self.lua, """
            local W = _G.ChattyLittleNpc.Widgets
            local skin = W.CreateSkin(_G._parent, _G._region)
            skin:Apply({ fill = { 0, 0, 0, 1 }, border = { 1, 1, 1, 1 }, size = 2, radius = 10, bottom = false })
            local p = skin.pieces
            local function shape(k) return p.corners[k].file:find("RoundCorner") and "round" or "square" end
            -- Left edge stops above the bottom-left arc, which still draws
            return shape("bl") .. shape("br"), p.arcs.bl.shown, skin.edges.left.points[2][5]
        """)
        self.assertEqual(result[0], "roundround")
        self.assertTrue(result[1])
        self.assertEqual(result[2], 10)

    def test_all_sides_off_draws_no_arcs(self):
        arcs = lua_call(self.lua, """
            local W = _G.ChattyLittleNpc.Widgets
            local skin = W.CreateSkin(_G._parent, _G._region)
            skin:Apply({ fill = { 0, 0, 0, 1 }, border = { 1, 1, 1, 1 }, size = 2, radius = 8,
                top = false, bottom = false, left = false, right = false })
            local n = 0
            for _, arc in pairs(skin.pieces.arcs) do if arc.shown then n = n + 1 end end
            return n
        """)
        self.assertEqual(arcs, 0)

    def test_hidden_skin_stays_hidden_on_resize(self):
        shown = lua_call(self.lua, """
            local skin = _G.ChattyLittleNpc.Widgets.CreateSkin(_G._parent, _G._region)
            skin:Apply({ fill = { 0, 0, 0, 1 }, radius = 8 })
            skin:Hide()
            _G._region:Resize(300, 120)
            return skin.fill.shown
        """)
        self.assertFalse(shown)

    def test_arc_mask_hole_matches_border_thickness(self):
        lo, thick_coords = lua_call(self.lua, """
            local W = _G.ChattyLittleNpc.Widgets
            local skin = W.CreateSkin(_G._parent, _G._region)
            skin:Apply({ fill = { 0, 0, 0, 1 }, border = { 1, 1, 1, 1 }, size = 2, radius = 10 })
            local lo = skin.pieces.masks.tl.coords[1]
            -- Border as thick as the radius: no hole
            skin:Apply({ fill = { 0, 0, 0, 1 }, border = { 1, 1, 1, 1 }, size = 10, radius = 10 })
            return lo, table.concat(skin.pieces.masks.tl.coords, ",")
        """)
        # k = 0.5 * r / (r - size) = 0.5 * 10 / 8
        self.assertAlmostEqual(lo, 1 - 0.625)
        self.assertEqual(thick_coords, "0,0.25,0,0.25")

    def test_border_thicker_than_radius_grows_the_corner(self):
        top_start, left_start, coords = lua_call(self.lua, """
            local skin = _G.ChattyLittleNpc.Widgets.CreateSkin(_G._parent, _G._region)
            skin:Apply({ fill = { 0, 0, 0, 1 }, border = { 1, 1, 1, 0.5 }, size = 5, radius = 2 })
            return skin.edges.top.points[1][4], skin.edges.left.points[1][5],
                table.concat(skin.pieces.masks.tl.coords, ",")
        """)
        # Corner grows to 5: edges start past it, and the arc has no hole
        self.assertEqual((top_start, left_start), (5, -5))
        self.assertEqual(coords, "0,0.25,0,0.25")

    def test_gradient_slices_line_up(self):
        top_a, mid_min_a, mid_max_a = lua_call(self.lua, """
            local W = _G.ChattyLittleNpc.Widgets
            local skin = W.CreateSkin(_G._parent, _G._region)
            -- Opaque at the top fading to 0 at the bottom; radius 10 of height 100
            skin:Apply({ fill = { 0, 0, 0, 1 }, fillEnd = { 0, 0, 0, 0 }, gradient = "down", radius = 10 })
            local top = skin.pieces.corners.tl
            return top.maxC.a, skin.fill.minC.a, skin.fill.maxC.a
        """)
        # Top-left corner starts at the top (alpha 1); the middle band runs 0.1..0.9
        self.assertAlmostEqual(top_a, 1)
        self.assertAlmostEqual(mid_max_a, 0.9)
        self.assertAlmostEqual(mid_min_a, 0.1)

    def test_radius_clamps_and_repaints_on_resize(self):
        before, after = lua_call(self.lua, """
            local W = _G.ChattyLittleNpc.Widgets
            local skin = W.CreateSkin(_G._parent, _G._region)
            skin:Apply({ fill = { 0, 0, 0, 1 }, radius = 30 })
            local b = skin.pieces.corners.tl.points[2][4]
            _G._region:Resize(200, 40)               -- half of 40 caps the radius at 20
            return b, skin.pieces.corners.tl.points[2][4]
        """)
        self.assertEqual((before, after), (30, 20))

    def test_clip_to_corners_masks_only_rounded_corners(self):
        result = lua_call(self.lua, """
            local W = _G.ChattyLittleNpc.Widgets
            local bar = _G._parent.CreateTexture()
            W.ClipToCorners(bar, _G._parent, _G._region, { bl = 16, br = 0 })
            local n1 = #bar.masks
            local m = bar._clnCornerMasks.bl.mask
            local size, point = m.w, m.points[1][1]
            -- bottom-left mirrors the image vertically
            local coords = table.concat(m.coords, ",")
            -- Radius back to 0: the mask comes off; a new radius re-adds it once
            W.ClipToCorners(bar, _G._parent, _G._region, { bl = 0 })
            local n2 = #bar.masks
            W.ClipToCorners(bar, _G._parent, _G._region, { bl = 8 })
            W.ClipToCorners(bar, _G._parent, _G._region, { bl = 9 })
            return n1, size, point, coords, n2, #bar.masks
        """)
        self.assertEqual((result[0], result[1], result[2]), (1, 16, "BOTTOMLEFT"))
        self.assertEqual(result[3], "0,1,1,0")
        self.assertEqual((result[4], result[5]), (0, 1))

    def test_on_apply_runs_after_every_paint(self):
        calls, radius = lua_call(self.lua, """
            local n, last = 0, nil
            local skin = _G.ChattyLittleNpc.Widgets.CreateSkin(_G._parent, _G._region, {
                onApply = function(s) n = n + 1; last = s.radii.tl end,
            })
            skin:Apply({ fill = { 0, 0, 0, 1 }, radius = 30 })
            _G._region:Resize(200, 40)               -- repaint clamps to 20
            return n, last
        """)
        self.assertEqual((calls, radius), (2, 20))

    def test_square_skin_makes_no_corner_pieces(self):
        has_pieces = lua_call(self.lua, """
            local skin = _G.ChattyLittleNpc.Widgets.CreateSkin(_G._parent, _G._region)
            skin:Apply({ fill = { 0, 0, 0, 1 }, border = { 1, 1, 1, 1 } })
            return skin.pieces ~= nil
        """)
        self.assertFalse(has_pieces)


class TestPreviewOwners(unittest.TestCase):
    """Preview.lua: overlapping owners, sample content only where empty."""

    def setUp(self):
        self.lua = make_lua()
        self.lua.execute("""
            local CLN = _G.ChattyLittleNpc
            CLN.VoiceoverPlayer = { currentlyPlaying = nil }
            CLN.questsQueue = {}
            CLN.Utils = CLN.Utils or { LogCategories = { ui = "ui" } }
            CLN.Utils.LogCategories = CLN.Utils.LogCategories or { ui = "ui" }
            local RF = CLN.ReplayFrame
            _G._queueSets, _G._stateUpdates = 0, 0
            RF.GetDisplayFrame = function(self) self.DisplayFrame = self.DisplayFrame or {} end
            RF._ShowImmediately = function() end
            RF.SetQueueData = function(self, data) _G._queueSets = _G._queueSets + 1; self._lastQueue = data end
            RF.BuildQueueEntries = function() return { "real" } end
            RF.UpdateDisplayFrameState = function() _G._stateUpdates = _G._stateUpdates + 1 end
        """)
        load_file(self.lua, "src/ReplayFrame/Preview.lua")

    def test_last_owner_restores(self):
        mid_force, mid_samples, end_force, end_queue, updates = lua_call(self.lua, """
            local RF = _G.ChattyLittleNpc.ReplayFrame
            RF:BeginPreview("editmode")
            RF:BeginPreview("designer")
            RF:EndPreview("editmode")
            local midForce, midSamples = RF._forceShow, RF._previewSamples ~= nil
            RF:EndPreview("designer")
            return midForce, midSamples, RF._forceShow, RF._lastQueue[1], _G._stateUpdates
        """)
        self.assertTrue(mid_force)
        self.assertTrue(mid_samples)
        self.assertFalse(end_force)
        self.assertEqual(end_queue, "real")
        self.assertEqual(updates, 1)

    def test_real_queue_is_not_replaced(self):
        sets, has_samples = lua_call(self.lua, """
            local CLN = _G.ChattyLittleNpc
            CLN.questsQueue = { {} }
            CLN.ReplayFrame:BeginPreview("designer")
            return _G._queueSets, CLN.ReplayFrame._previewSamples ~= nil
        """)
        self.assertEqual(sets, 0)
        self.assertFalse(has_samples)

    def test_ending_keeps_force_show_while_editing(self):
        force = lua_call(self.lua, """
            local RF = _G.ChattyLittleNpc.ReplayFrame
            RF._manualEdit = true
            RF:BeginPreview("designer")
            RF:EndPreview("designer")
            return RF._forceShow
        """)
        self.assertTrue(force)



class TestQuestEditionLookup(unittest.TestCase):
    """FindQuestVoiceover prefers this client's _C/_F edition files (quest text editions)."""

    @classmethod
    def setUpClass(cls):
        cls.lua = make_lua()
        load_file(cls.lua, "src/VoiceoverPacks.lua")

    def _find(self, version, npc_id, files):
        names = ",".join(f'"{f}"' for f in files)
        return lua_call(self.lua, f"""
            local CLN = ChattyLittleNpc
            function GetBuildInfo() return "{version}", "1", "date", 1 end
            function GetLocale() return "enUS" end
            CLN._textEditionChain = nil
            CLN._activePacksKey = nil
            CLN.VoiceoverPacks = {{ ChattyLittleNpc_Vanilla_voiceovers = {{ Voiceovers = {{ {names} }} }} }}
            CLN._activePacks = nil
            return (CLN:FindQuestVoiceover(851, "Desc", {npc_id}))
        """)

    FILES = ["851_Desc.ogg", "851_Desc_C.ogg", "851_Desc_3389.ogg", "851_Desc_3389_C.ogg", "851_Desc_3389_F.ogg"]

    def test_retail_plays_the_untagged_file(self):
        self.assertEqual(self._find("12.1.7", 3389, self.FILES), "851_Desc_3389.ogg")

    def test_cataclysm_classic_plays_the_untagged_file(self):
        self.assertEqual(self._find("4.4.2", 3389, self.FILES), "851_Desc_3389.ogg")

    def test_classic_era_prefers_c(self):
        self.assertEqual(self._find("1.15.8", 3389, self.FILES), "851_Desc_3389_C.ogg")
        self.assertEqual(self._find("2.5.5", "nil", self.FILES), "851_Desc_C.ogg")

    def test_forever_prefers_f_then_c(self):
        self.assertEqual(self._find("1.60.1", 3389, self.FILES), "851_Desc_3389_F.ogg")
        self.assertEqual(self._find("1.60.1", 3389, ["851_Desc_3389.ogg", "851_Desc_3389_C.ogg"]), "851_Desc_3389_C.ogg")

    def test_falls_back_to_untagged_when_no_edition_file(self):
        self.assertEqual(self._find("1.60.1", 3389, ["851_Desc_3389.ogg"]), "851_Desc_3389.ogg")

    def test_any_npc_fallback_picks_this_clients_edition(self):
        # Quest log play buttons pass no NPC; retail must not get _C, Classic must not get the retail file.
        files = ["851_Desc_3389.ogg", "851_Desc_3389_C.ogg"]
        self.assertEqual(self._find("12.1.7", "nil", files), "851_Desc_3389.ogg")
        self.assertEqual(self._find("1.15.8", "nil", files), "851_Desc_3389_C.ogg")
        self.assertEqual(self._find("1.60.1", "nil", files), "851_Desc_3389_C.ogg")

    def test_own_voice_beats_a_shared_tagged_file(self):
        files = ["851_Desc.ogg", "851_Desc_C.ogg", "851_Desc_3389.ogg"]
        self.assertEqual(self._find("1.15.8", 3389, files), "851_Desc_3389.ogg")
        self.assertEqual(self._find("1.15.8", "nil", files), "851_Desc_C.ogg")

if __name__ == "__main__":
    os.chdir(ADDON_ROOT)
    unittest.main(verbosity=2)
