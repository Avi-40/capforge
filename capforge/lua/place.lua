-- CapForge 2 - Place Captions: puts the captions prepared in the CapForge window on the timeline.
HANDLERS.place = function()
  if not CF.data or not CF.data.captions then
    return report({error = "Nothing to place yet. In CapForge press Place / Update first, then run this."})
  end
  local p, err = get_project(); if not p then return report({error = err}) end
  local tl; tl, err = get_timeline(p); if not tl then return report({error = err}) end
  if CF.data.timeline_id and tl:GetUniqueId() ~= CF.data.timeline_id then
    return report({error = "These captions were made for timeline \"" .. tostring(CF.data.timeline_name) ..
                   "\". Switch to it in Resolve and run this again."})
  end
  local mp = p:GetMediaPool()
  local fps = fps_of(tl, p)
  local tmpl = ensure_template(p, fps)
  if not tmpl then return report({error = "TEMPLATE_MISSING"}) end
  local track = ensure_track(tl)
  if not track then return report({error = "Couldn't add a video track for the captions."}) end
  pcall(function() tl:SetTrackLock("video", track, false) end)
  -- Clips CapForge placed before that sit exactly where a caption goes are restyled in place (faster,
  -- and the timeline isn't churned); everything else on the track is removed first.
  local keep, drop = {}, {}
  for _, it in ipairs(list(tl:GetItemListInTrack("video", track))) do
    local key
    pcall(function()
      local comp = it:GetFusionCompByIndex(1)
      if comp and comp:GetData("CapForge.index") ~= nil then
        key = math.floor(it:GetStart() + 0.5) .. ":" .. math.floor(it:GetDuration() + 0.5)
      end
    end)
    -- restyling in place is opt-in (CF.data.reuse): fresh clips start at comp time 0, which is proven to work
    if key and CF.data.reuse and not keep[key] then keep[key] = it else drop[#drop + 1] = it end
  end
  local wanted = {}
  for _, c in ipairs(CF.data.captions) do
    wanted[c.start_frame .. ":" .. math.max(2, c.end_frame - c.start_frame)] = true
  end
  for key, it in pairs(keep) do
    if not wanted[key] then drop[#drop + 1] = it; keep[key] = nil end
  end
  if #drop > 0 then tl:DeleteClips(drop, false) end

  local warns, placed, failed, delta, diag, reused = {}, 0, 0, 0, nil, 0
  -- startFrame/endFrame count the title's own frames, not the timeline's (measured in Resolve 21.2: the clip gets
  -- floor(endFrame * timeline fps / title fps) frames). Every clip's length is checked, and corrected once.
  local tfps = template_fps(tmpl) or fps
  local ratio = tfps / fps
  local function append(rec, dur)
    local want = math.max(1, ratio < 1 and math.floor(dur * ratio) or math.ceil(dur * ratio - 1e-6))
    local item
    for try = 1, 2 do
      item = list(mp:AppendToTimeline({{mediaPoolItem = tmpl, startFrame = 0, endFrame = want + delta,
                                        trackIndex = track, recordFrame = rec}}))[1]
      if not item or try == 2 then break end
      local off = (dur - math.floor(item:GetDuration() + 0.5)) * ratio
      local step = off < 0 and math.ceil(off) or math.floor(off)
      if step == 0 then break end
      delta = delta + step
      tl:DeleteClips({item}, false)
    end
    return item
  end

  for _, c in ipairs(CF.data.captions) do
    local rec = c.start_frame
    local dur = math.max(2, c.end_frame - c.start_frame)
    local item = keep[rec .. ":" .. dur]
    if item then
      keep[rec .. ":" .. dur] = nil
      reused = reused + 1
    else
      item = append(rec, dur)
    end
    if not item then
      failed = failed + 1
    else
      pcall(function() item:SetName(c.text:sub(1, 60)) end)
      local comp = item:GetFusionCompByIndex(1)
      if not comp then
        warns.comp = "A caption has no Fusion comp (is the template a Fusion title?)"
      else
        style_comp(comp, {text = c.text, recipe = c.recipe, spec = c.spec}, CF.data.style or {}, fps, dur, warns)
        -- tag the comp so "CapForge 5 - Read Edits" can match this clip to its caption in CapForge
        pcall(function() comp:SetData("CapForge.index", c.index) end)
        if not diag then
          diag = {build = c.spec and "single" or "layered"}
          local function rd(t, n, tm) local ok, v = pcall(function() return t:GetInput(n, tm) end); return ok and v or nil end
          local tp = comp:FindTool("Template")
          if tp then
            local mid = math.floor(dur / 2)
            diag.tracking = rd(tp, "CharacterSpacingClone", mid)
            diag.char_spacing = rd(tp, "CharacterSpacing", mid)
            diag.size = rd(tp, "Size", mid)
            local okf, fol = pcall(function() return tp.StyledText:GetConnectedOutput():GetTool() end)
            if okf and fol then
              diag.follower = fol:GetAttrs().TOOLS_RegID
              diag.fol_spacing = rd(fol, "CharacterSpacing", mid)
              diag.fol_size = rd(fol, "CharacterSizeX", mid)
            end
          end
          diag.tools = {}
          for _, t in ipairs(list(comp:GetToolList(false))) do
            local a = t:GetAttrs()
            local txt = (a.TOOLS_RegID == "TextPlus") and rd(t, "StyledText", 0) or nil
            diag.tools[#diag.tools + 1] = tostring(a.TOOLS_Name) .. ":" .. tostring(a.TOOLS_RegID) ..
              (txt and (":" .. tostring(txt):sub(1, 30)) or "")
          end
          local gr = comp:FindTool("CF_Grow")
          if gr then diag.grow_end = rd(gr, "Size", dur - 1) end
        end
      end
      placed = placed + 1
    end
  end
  return report({action = "place", placed = placed, reused = reused, failed = failed, track = track, delta = delta,
          template = tmpl:GetName(), template_fps = tfps,
          diag = diag,
          warnings = warn_list(warns), timeline_id = tl:GetUniqueId()})
end
