-- Development only (built into Connect when CAPFORGE_DEV=1): a scratch timeline for checking how a real Resolve
-- measures things. "begin" makes the timeline, imports test media and puts it on V1; "end" deletes all of it and
-- goes back to the timeline that was open.
local scratch = {}

HANDLERS.dev = function()
  local d = CF.data or {}
  local p, err = get_project(); if not p then return report({error = err}) end
  local mp = p:GetMediaPool()
  if d.op == "begin" then
    if scratch.tl then return report({error = "a scratch timeline is already open"}) end
    scratch.prev = p:GetCurrentTimeline()
    local tl = mp:CreateEmptyTimeline(d.name or ("CapForge Layout Test " .. os.time()))
    if not tl then return report({error = "CreateEmptyTimeline failed"}) end
    scratch.tl = tl
    p:SetCurrentTimeline(tl)
    local okS, resS = pcall(function()
      return tl:SetSettings({useCustomSettings = "1", timelineResolutionWidth = tostring(d.w or 1080),
                             timelineResolutionHeight = tostring(d.h or 1920)})
    end)
    -- the import call's shape changed between Resolve versions: try each
    local clips, tried = {}, {}
    local forms = {
      function() return mp:ImportMedia(d.paths or {}) end,
      function() local t = {} for i, x in ipairs(d.paths or {}) do t[i] = {FilePath = x} end return mp:ImportMedia(t) end,
      function() return resolve:GetMediaStorage():AddItemListToMediaPool(d.paths or {}) end,
    }
    for i, f in ipairs(forms) do
      local ok, r = pcall(f)
      tried[#tried + 1] = i .. ":" .. (ok and tostring(#list(r)) or tostring(r))
      if ok and #list(r) > 0 then clips = list(r) break end
    end
    scratch.clips = clips
    local placed = {}
    for i, c in ipairs(clips) do
      local items = list(mp:AppendToTimeline({{mediaPoolItem = c, trackIndex = 1,
                                               recordFrame = tl:GetStartFrame() + (i - 1) * 600}}))
      if items[1] then placed[#placed + 1] = {start = items[1]:GetStart(), dur = items[1]:GetDuration()} end
    end
    return report({action = "dev", timeline_id = tl:GetUniqueId(), start = tl:GetStartFrame(),
                   settings_ok = okS and resS ~= false, settings_err = (not okS) and tostring(resS) or nil,
                   imported = #clips, tried = tried, placed = placed})
  elseif d.op == "end" then
    if d.back then
      for i = 1, p:GetTimelineCount() do
        local t = p:GetTimelineByIndex(i)
        if t and t:GetUniqueId() == d.back then scratch.prev = t end
      end
    end
    if scratch.prev then pcall(function() p:SetCurrentTimeline(scratch.prev) end) end
    if not scratch.tl and d.name then
      for i = 1, p:GetTimelineCount() do
        local t = p:GetTimelineByIndex(i)
        if t and t:GetName() == d.name then scratch.tl = t end
      end
    end
    if not scratch.clips and d.clip then
      scratch.clips = {}
      walk(mp:GetRootFolder(), function(folder)
        for _, c in ipairs(list(folder:GetClipList())) do
          if c:GetName() == d.clip then scratch.clips[#scratch.clips + 1] = c end
        end
      end)
    end
    local okT = scratch.tl and mp:DeleteTimelines({scratch.tl})
    local okC = (#(scratch.clips or {}) == 0) or mp:DeleteClips(scratch.clips)
    scratch = {}
    return report({action = "dev", deleted_timeline = okT and true or false, deleted_clips = okC and true or false})
  elseif d.op == "props" then
    local tl = p:GetCurrentTimeline()
    local it = list(tl:GetItemListInTrack("video", d.track or 1))[d.index or 1]
    if not it then return report({error = "no item"}) end
    local okp, props = pcall(function() return it:GetProperties() end)
    local out = {}
    if okp and type(props) == "table" then
      for k, v in pairs(props) do if type(v) ~= "table" and type(v) ~= "userdata" then out[k] = v end end
    end
    return report({action = "dev", props = out, start = it:GetStart(), dur = it:GetDuration(),
                   left = it:GetLeftOffset()})
  elseif d.op == "res" then
    local tl = p:GetCurrentTimeline()
    local ok, r = pcall(function()
      return tl:SetSettings({timelineResolutionWidth = tostring(d.w), timelineResolutionHeight = tostring(d.h)})
    end)
    return report({action = "dev", ok = ok and r ~= false, err = (not ok) and tostring(r) or nil})
  elseif d.op == "set" then
    local tl = p:GetCurrentTimeline()
    local it = list(tl:GetItemListInTrack("video", d.track or 1))[d.index or 1]
    if not it then return report({error = "no item"}) end
    local ok, r = pcall(function() return it:SetProperties(d.props or {}) end)
    return report({action = "dev", ok = ok and r ~= false, err = (not ok) and tostring(r) or nil})
  end
  return report({error = "unknown dev op " .. tostring(d.op)})
end
