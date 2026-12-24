-- CapForge 4 - Grab Style: reads the look of the caption under the playhead (after you tweaked it in
-- Fusion / the Inspector) so CapForge can save it as a kit.
local function get(t, name)
  local ok, v = pcall(function() return t:GetInput(name) end)
  if ok then return v end
end

local function tc_frames(tc, fps)
  local h, m, s, f = tostring(tc or ""):match("(%d+)[:;](%d+)[:;](%d+)[:;](%d+)")
  if not h then return nil end
  local n = math.floor(fps + 0.5)
  return ((tonumber(h) * 60 + tonumber(m)) * 60 + tonumber(s)) * n + tonumber(f)
end

HANDLERS.grab = function()
  local p, err = get_project(); if not p then return report({error = err}) end
  local tl; tl, err = get_timeline(p); if not tl then return report({error = err}) end
  local track = find_track(tl)
  if track == 0 then
    return report({error = "No \"" .. TRACK_NAME .. "\" track here. Place captions first, tweak one, then run this."})
  end
  local items = list(tl:GetItemListInTrack("video", track))
  if #items == 0 then return report({error = "The captions track is empty."}) end
  local item
  local now = tc_frames(select(2, pcall(function() return tl:GetCurrentTimecode() end)), fps_of(tl, p))
  if now then
    for _, it in ipairs(items) do
      if it:GetStart() <= now and now < it:GetEnd() then item = it; break end
    end
  end
  item = item or items[1]
  local comp = item:GetFusionCompByIndex(1)
  if not comp then return report({error = "That caption has no Fusion comp."}) end
  local tp = first_tool(comp, "TextPlus", "Template")
  if not tp then return report({error = "That caption has no Text+ node."}) end
  local text = {}
  for _, n in ipairs({"Font", "Style", "Size", "CharacterSpacingClone", "LineSpacingClone", "Red1", "Green1", "Blue1",
                      "Center", "Enabled2", "Thickness2", "Red2", "Green2", "Blue2", "Enabled3", "Opacity3",
                      "SoftnessX3", "Offset3"}) do
    text[n] = get(tp, n)
  end
  local out = {action = "grab", caption = item:GetName(), text = text, glow = false}
  local gl = comp:FindTool(TOOL_PREFIX .. "Glow")
  if gl then out.glow = {Gain = get(gl, "Gain"), XGlowSize = get(gl, "XGlowSize")} end
  local bl = comp:FindTool(TOOL_PREFIX .. "Blur")
  if bl then out.blur = get(bl, "XBlurSize") end
  -- a coloured word layer (keyword / highlight) tells us the highlight colour
  for _, t in ipairs(list(comp:GetToolList(false, "TextPlus"))) do
    local name = t:GetAttrs().TOOLS_Name or ""
    if name ~= "Template" and (name:find("Key") or name:find("Highlight") or name:find("Word")) then
      local r, g, b = get(t, "Red1"), get(t, "Green1"), get(t, "Blue1")
      if r and (math.abs(r - (text.Red1 or 1)) + math.abs(g - (text.Green1 or 1)) + math.abs(b - (text.Blue1 or 1))) > 0.05 then
        out.key_color = string.format("#%02x%02x%02x", math.floor(r * 255 + 0.5), math.floor(g * 255 + 0.5),
                                      math.floor(b * 255 + 0.5))
        break
      end
    end
  end
  return report(out)
end
