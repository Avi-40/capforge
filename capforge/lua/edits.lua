-- CapForge 5 - Read Edits: reads every caption on the "CapForge Captions" track (its text, where it
-- starts and ends) so CapForge can take in changes you made in Resolve.
local function text_of(comp)
  local tp = first_tool(comp, "TextPlus", "Template")
  if not tp then return nil end
  local function str(v)
    if type(v) == "string" then return v end
    if type(v) == "table" and type(v.Value) == "string" then return v.Value end
  end
  -- the end of the chain first (shows an edit wherever Fusion stored it), then the modifiers' own text
  local ok, v = pcall(function() return tp:GetInput("StyledText", 0) end)
  local s = ok and str(v)
  if s then return s end
  local t = tp
  for _ = 1, 3 do
    local okc, src = pcall(function()
      local inp = (t == tp) and t.StyledText or t.Text
      return inp:GetConnectedOutput():GetTool()
    end)
    if not okc or not src then break end
    local okv, tv = pcall(function() return src:GetInput("Text", 0) end)
    s = okv and str(tv)
    if s then return s end
    t = src
  end
end

HANDLERS.edits = function()
  local p, err = get_project(); if not p then return report({error = err}) end
  local tl; tl, err = get_timeline(p); if not tl then return report({error = err}) end
  if CF.data and CF.data.timeline_id and tl:GetUniqueId() ~= CF.data.timeline_id then
    return report({error = "These captions belong to timeline \"" .. tostring(CF.data.timeline_name) ..
                   "\". Switch to it in Resolve and run this again."})
  end
  local track = find_track(tl)
  if track == 0 then return report({error = "No \"" .. TRACK_NAME .. "\" track on this timeline."}) end
  local out = {}
  for _, it in ipairs(list(tl:GetItemListInTrack("video", track))) do
    local comp = it:GetFusionCompByIndex(1)
    local idx, text
    if comp then
      pcall(function() idx = comp:GetData("CapForge.index") end)
      text = text_of(comp)
    end
    out[#out + 1] = {index = tonumber(idx), text = text, start = it:GetStart(), ["end"] = it:GetEnd()}
  end
  return report({action = "edits", items = out, timeline_id = tl:GetUniqueId()})
end
