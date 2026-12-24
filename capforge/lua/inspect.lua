-- Read a placed caption's Fusion setup back (for troubleshooting through "CapForge 0 - Connect"):
-- every tool, the Follower's timing inputs, and the keys of every curve. data = {index = n} or the caption under
-- the playhead.
HANDLERS.inspect = function()
  local p, err = get_project(); if not p then return report({error = err}) end
  local tl; tl, err = get_timeline(p); if not tl then return report({error = err}) end
  local track = find_track(tl)
  if track == 0 then return report({error = "No captions track."}) end
  local want = (CF.data or {}).index
  local fps = fps_of(tl, p)
  local now
  local h, m, sec, ff = tostring(tl:GetCurrentTimecode() or ""):match("(%d+)[:;](%d+)[:;](%d+)[:;](%d+)")
  if h then now = ((tonumber(h) * 60 + tonumber(m)) * 60 + tonumber(sec)) * math.floor(fps + 0.5) + tonumber(ff) end
  local item
  for _, it in ipairs(list(tl:GetItemListInTrack("video", track))) do
    local comp = it:GetFusionCompByIndex(1)
    local idx = comp and comp:GetData("CapForge.index")
    if (want ~= nil and idx == want) or (want == nil and now and it:GetStart() <= now and now < it:GetEnd()) then
      item = it
      break
    end
  end
  if not item then return report({error = "No caption with that index / under the playhead."}) end
  local comp = item:GetFusionCompByIndex(1)
  local out = {action = "inspect", name = item:GetName(), start = item:GetStart(), duration = item:GetDuration(),
               comp_time = comp_now(comp), index = comp:GetData("CapForge.index"), tools = {}, curves = {}}
  for _, t in ipairs(list(comp:GetToolList(false))) do
    local a = t:GetAttrs()
    out.tools[#out.tools + 1] = tostring(a.TOOLS_Name) .. ":" .. tostring(a.TOOLS_RegID)
    if a.TOOLS_RegID == "BezierSpline" then
      local ok, kf = pcall(function() return t:GetKeyFrames() end)
      local keys = {}
      if ok and type(kf) == "table" then
        local fs = {}
        for f in pairs(kf) do if type(f) == "number" then fs[#fs + 1] = f end end
        table.sort(fs)
        for _, f in ipairs(fs) do
          local v = kf[f]
          keys[#keys + 1] = {f, type(v) == "table" and type(v[1]) == "number" and v[1] or "styled"}
        end
      end
      out.curves[tostring(a.TOOLS_Name)] = keys
    elseif a.TOOLS_RegID == "StyledTextFollower" then
      local f = {}
      for _, n in ipairs({"Order", "Delay", "DelayType"}) do
        local ok, v = pcall(function() return t:GetInput(n) end)
        f[n] = ok and v or nil
      end
      out.follower = f
    end
  end
  return report(out)
end
