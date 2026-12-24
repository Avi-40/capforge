-- Layouts and frames (Connect only):
--   frame         export the frame under the playhead to a file (the timeline without captions, or the clip's own
--                 source frame) for CapForge's previews
--   layout_probe  the clips a layout would go on, with the timeline's and each clip's resolution
--   layout_apply  turn each clip into stacked layers: the clip itself at the bottom, video-only copies above it
--                 on "Layout · <role>" tracks, each with its Inspector values (+ a Fusion blur/dim)
--   layout_grab   read back a layout built by hand: the clips stacked under the playhead
-- The maths (which Zoom/Position/Crop show which part where) is done in capforge/layout.py.

local LAYOUT_PREFIX = "Layout · "

local function setting(obj, key)
  local ok, s = pcall(function() return obj:GetSettings() end)
  if ok and type(s) == "table" and s[key] ~= nil then return s[key] end
  local ok2, v = pcall(function() return obj:GetSetting(key) end)
  if ok2 and v ~= nil and v ~= "" then return v end
end

local function timeline_info(p, tl)
  local w = tonumber(setting(tl, "timelineResolutionWidth") or setting(p, "timelineResolutionWidth")) or 1920
  local h = tonumber(setting(tl, "timelineResolutionHeight") or setting(p, "timelineResolutionHeight")) or 1080
  local beh = setting(tl, "timelineInputResMismatchBehavior") or setting(p, "timelineInputResMismatchBehavior")
  return w, h, tostring(beh or "scaleToFit")
end

local function tc_count(tc, fps)
  local h, m, s, f = tostring(tc or ""):match("(%d+)[:;](%d+)[:;](%d+)[:;](%d+)")
  if not h then return nil end
  return ((tonumber(h) * 60 + tonumber(m)) * 60 + tonumber(s)) * math.floor(fps + 0.5) + tonumber(f)
end

-- The playhead as a timeline frame: counted from the timeline's start timecode, so it's right whatever the
-- start timecode is.
local function playhead(tl, fps)
  local cur = tc_count(select(2, pcall(function() return tl:GetCurrentTimecode() end)), fps)
  if not cur then return nil end
  local s0 = tc_count(select(2, pcall(function() return tl:GetStartTimecode() end)), fps)
  if s0 then return tl:GetStartFrame() + (cur - s0) end
  return cur
end

local function is_ours(tl, track)
  local name = tostring(tl:GetTrackName("video", track) or "")
  return name == TRACK_NAME or name:sub(1, #LAYOUT_PREFIX) == LAYOUT_PREFIX
end

local function source_size(it)
  local mpi = it:GetMediaPoolItem()
  if not mpi then return nil end
  local ok, props = pcall(function() return mpi:GetClipProperty() end)
  local res = ok and type(props) == "table" and tostring(props.Resolution or "") or ""
  local w, h = res:match("(%d+)%s*[xX]%s*(%d+)")
  if not w then return nil end
  return tonumber(w), tonumber(h), mpi
end

local function track_enabled(tl, t)
  local ok, en = pcall(function() return tl:GetIsTrackEnabled("video", t) end)
  return not ok or en ~= false
end

-- The lowest clip under the playhead that isn't on a CapForge track (the "real" picture), or on track `want`.
local function clip_at(tl, now, want)
  for t = 1, tl:GetTrackCount("video") do
    if (want == nil or want == 0 or t == want) and not is_ours(tl, t) and track_enabled(tl, t) then
      for _, it in ipairs(list(tl:GetItemListInTrack("video", t))) do
        if it:GetStart() <= now and now < it:GetEnd() then return it, t end
      end
    end
  end
end

HANDLERS.frame = function()
  local d = CF.data or {}
  local p, err = get_project(); if not p then return report({error = err}) end
  local tl; tl, err = get_timeline(p); if not tl then return report({error = err}) end
  local fps = fps_of(tl, p)
  local now = playhead(tl, fps) or tl:GetStartFrame()
  local opts = {outputType = "file", filePath = d.path, maxDimension = tonumber(d.max) or 1280, quality = 90}
  local tw, th = timeline_info(p, tl)
  local out = {action = "frame", width = tw, height = th, timeline_id = tl:GetUniqueId()}
  local res
  if d.kind == "source" then
    local it = clip_at(tl, now, tonumber(d.track))
    if not it then return report({error = "Put the playhead on the clip first (no clip under it on a normal track)."}) end
    local sw, sh, mpi = source_size(it)
    if not mpi then return report({error = "That clip has no media (is it a title or generator?)."}) end
    local left = 0
    pcall(function() left = math.floor((tonumber(it:GetLeftOffset()) or 0) + 0.5) end)
    local ok, r = pcall(function() return mpi:ExportFrame(left + (now - it:GetStart()), opts) end)
    res = ok and r or {success = false, error = tostring(r)}
    out.source_w, out.source_h, out.clip = sw, sh, it:GetName()
  else
    -- hide the captions (and nothing else) while the frame is exported, then put them back as they were
    local hidden = {}
    if d.hide_captions ~= false then
      for t = 1, tl:GetTrackCount("video") do
        if tl:GetTrackName("video", t) == TRACK_NAME and track_enabled(tl, t) then
          if pcall(function() tl:SetTrackEnable("video", t, false) end) then hidden[#hidden + 1] = t end
        end
      end
    end
    local ok, r = pcall(function() return tl:ExportFrame(now - tl:GetStartFrame(), opts) end)
    for _, t in ipairs(hidden) do pcall(function() tl:SetTrackEnable("video", t, true) end) end
    res = ok and r or {success = false, error = tostring(r)}
  end
  if type(res) ~= "table" or not res.success then
    return report({error = "Resolve couldn't export the frame: " ..
                   tostring(type(res) == "table" and res.error or res) .. " (needs Resolve 21.1.2 or newer)"})
  end
  out.path, out.image_w, out.image_h = d.path, res.width, res.height
  return report(out)
end

-- The clips a layout goes on: on track `track` (0 = the lowest normal track with a clip there) between In and
-- Out, or only the clip under the playhead.
local function targets(tl, p, d)
  local fps = fps_of(tl, p)
  local now = playhead(tl, fps) or tl:GetStartFrame()
  local track = tonumber(d.track) or 0
  local out = {}
  if d.scope == "range" then
    local a, b, has = marks(tl)
    if not has then return nil, "Set In and Out around the clips first (or use the clip under the playhead)." end
    if track == 0 then
      for t = 1, tl:GetTrackCount("video") do
        if not is_ours(tl, t) then
          for _, it in ipairs(list(tl:GetItemListInTrack("video", t))) do
            if it:GetEnd() > a and it:GetStart() < b then track = t break end
          end
        end
        if track > 0 then break end
      end
    end
    if track == 0 then return nil, "No clips between In and Out." end
    if is_ours(tl, track) then return nil, "That's one of CapForge's own tracks." end
    for _, it in ipairs(list(tl:GetItemListInTrack("video", track))) do
      if it:GetEnd() > a and it:GetStart() < b then out[#out + 1] = {it, track} end
    end
  else
    local it, t = clip_at(tl, now, track)
    if it then out[1] = {it, t} end
  end
  if #out == 0 then return nil, "No clip under the playhead (on a normal, enabled video track)." end
  return out
end

HANDLERS.layout_probe = function()
  local d = CF.data or {}
  local p, err = get_project(); if not p then return report({error = err}) end
  local tl; tl, err = get_timeline(p); if not tl then return report({error = err}) end
  local found; found, err = targets(tl, p, d)
  if not found then return report({error = err}) end
  local tw, th, beh = timeline_info(p, tl)
  local clips = {}
  for _, f in ipairs(found) do
    local it, t = f[1], f[2]
    local sw, sh = source_size(it)
    clips[#clips + 1] = {track = t, start = it:GetStart(), ["end"] = it:GetEnd(), name = it:GetName(),
                         source_w = sw, source_h = sh}
  end
  -- with Resolve's SCALE_FIT constant every layer is set to Fit, so the maths doesn't depend on the project setting
  local fit
  pcall(function() fit = resolve and resolve.SCALE_FIT end)
  return report({action = "layout_probe", timeline_id = tl:GetUniqueId(), timeline = tl:GetName(), width = tw,
                 height = th, behavior = fit and "scaleToFit" or beh, clips = clips})
end

local CROP_KEYS = {"CropLeft", "CropRight", "CropTop", "CropBottom"}

local function prop(it, k)
  local v
  pcall(function() v = (it:GetProperties() or {})[k] end)
  if v == nil then pcall(function() v = it:GetProperty(k) end) end
  return v
end

-- The clip's full width and height in crop units. They depend on the timeline's shape, so ask Resolve: the largest
-- CropLeft / CropTop it accepts is the whole clip. Changes the clip's crop: callers set or restore it afterwards.
local function crop_units(it)
  local mx, my
  pcall(function()
    it:SetProperties({CropLeft = 0, CropRight = 0, CropTop = 0, CropBottom = 0})
    it:SetProperties({CropLeft = 1e9}); mx = tonumber(prop(it, "CropLeft"))
    it:SetProperties({CropLeft = 0, CropTop = 1e9}); my = tonumber(prop(it, "CropTop"))
    it:SetProperties({CropTop = 0})
  end)
  if mx and my and mx > 1 and my > 1 and mx < 1e8 and my < 1e8 then return mx, my end
end

-- Blur / dim in the clip's Fusion comp: MediaIn -> CF_LayoutBlur -> CF_LayoutDim -> MediaOut.
local function fusion_look(it, blur, dim, warns)
  local comp
  local n = 0
  pcall(function() n = it:GetFusionCompCount() or 0 end)
  if n > 0 then comp = it:GetFusionCompByIndex(1) end
  if not comp then
    if blur <= 0 and dim <= 0 then return end
    local ok, c = pcall(function() return it:AddFusionComp() end)
    comp = ok and c or nil
  end
  if not comp then warns.blur = "couldn't add a Fusion comp to the clip for its blur"; return end
  local mo = first_tool(comp, "MediaOut", "MediaOut1")
  local mi = first_tool(comp, "MediaIn", "MediaIn1")
  if not mo or not mi then warns.blur = "the clip's Fusion comp has no MediaIn/MediaOut"; return end
  local function ensure(id, name, after)
    local t = comp:FindTool(name)
    if not t then
      t = comp:AddTool(id, -32768, -32768)
      t:SetAttrs({TOOLS_Name = name})
    end
    t:ConnectInput("Input", after)
    return t
  end
  comp:Lock()
  local ok, e = pcall(function()
    -- whatever fed MediaOut before (the user's own nodes) still comes first; ours sit right before MediaOut
    local src = mi
    local okc, cur = pcall(function() return mo.Input:GetConnectedOutput():GetTool() end)
    if okc and cur and cur ~= comp:FindTool("CF_LayoutBlur") and cur ~= comp:FindTool("CF_LayoutDim") then
      src = cur
    elseif comp:FindTool("CF_LayoutBlur") then
      local okb, prev = pcall(function()
        return comp:FindTool("CF_LayoutBlur").Input:GetConnectedOutput():GetTool() end)
      if okb and prev then src = prev end
    end
    local bt = ensure("Blur", "CF_LayoutBlur", src)
    set(bt, "XBlurSize", blur, warns)
    local dt = ensure("BrightnessContrast", "CF_LayoutDim", bt)
    set(dt, "Gain", 1 - dim, warns)
    mo:ConnectInput("Input", dt)
  end)
  comp:Unlock()
  if not ok then warns.blur = tostring(e) end
end

-- the video track named "Layout · <name>" above `above` (made at the top when there's none above it)
local function layout_track(tl, name, above, made)
  local full = LAYOUT_PREFIX .. name
  for t = above + 1, tl:GetTrackCount("video") do
    if tl:GetTrackName("video", t) == full then return t end
  end
  if not tl:AddTrack("video") then return nil end
  local t = tl:GetTrackCount("video")
  tl:SetTrackName("video", t, full)
  made[#made + 1] = full
  return t
end

-- Captions belong on top. If layout tracks were added above the captions track, move the captions up to a
-- new top track (Resolve 21.1.2+ MoveItems); otherwise ask for an Update, which re-places them on top.
local function captions_on_top(tl, warns)
  local cap = find_track(tl)
  local top = tl:GetTrackCount("video")
  if cap == 0 or cap == top then return end
  local items = list(tl:GetItemListInTrack("video", cap))
  if not tl:AddTrack("video") then warns.captions = "press Update so the captions go back on top"; return end
  local new = tl:GetTrackCount("video")
  local ok, moved = pcall(function() return tl:MoveItems(items, {trackIndex = new}) end)
  if #items == 0 or (ok and moved) then
    tl:SetTrackName("video", cap, "Video " .. cap)
    tl:SetTrackName("video", new, TRACK_NAME)
    if #list(tl:GetItemListInTrack("video", cap)) == 0 then pcall(function() tl:DeleteTrack("video", cap) end) end
  else
    pcall(function() tl:DeleteTrack("video", new) end)
    warns.captions = "the captions are now under the layout: press Update so they're placed on top again"
  end
end

HANDLERS.layout_apply = function()
  local d = CF.data or {}
  local p, err = get_project(); if not p then return report({error = err}) end
  local tl; tl, err = get_timeline(p); if not tl then return report({error = err}) end
  if d.timeline_id and tl:GetUniqueId() ~= d.timeline_id then
    return report({error = "The timeline changed since the clips were picked. Try again."})
  end
  local mp = p:GetMediaPool()
  local warns, made, done, copies = {}, {}, 0, 0
  local delta
  local units = {}  -- "<w>x<h>" of the clip -> its crop units (same for every clip of that size here)
  local fit
  pcall(function() fit = resolve and resolve.SCALE_FIT end)
  for _, c in ipairs(d.clips or {}) do
    local it
    for _, x in ipairs(list(tl:GetItemListInTrack("video", c.track))) do
      if math.abs(x:GetStart() - c.start) < 0.5 then it = x break end
    end
    if not it then
      warns["clip " .. tostring(c.name)] = "not found any more"
    else
      local s, e = it:GetStart(), it:GetEnd()
      local dur = e - s
      local left = 0
      pcall(function() left = math.floor((tonumber(it:GetLeftOffset()) or 0) + 0.5) end)
      local mpi = it:GetMediaPoolItem()
      for n, L in ipairs(c.layers or {}) do
        local target = it
        if n > 1 then
          target = nil
          local t = mpi and layout_track(tl, L.name or ("Layer " .. n), c.track, made)
          if not t then
            warns.track = "couldn't add a video track for the layout"
          else
            -- an earlier layout on this clip is replaced, not stacked
            local old = {}
            for _, x in ipairs(list(tl:GetItemListInTrack("video", t))) do
              if x:GetEnd() > s and x:GetStart() < e then old[#old + 1] = x end
            end
            if #old > 0 then tl:DeleteClips(old, false) end
            local function append(extra)
              local r = mp:AppendToTimeline({{mediaPoolItem = mpi, startFrame = left, endFrame = left + dur - 1 + extra,
                                              mediaType = 1, trackIndex = t, recordFrame = s}})
              return list(r)[1]
            end
            target = append(delta or 0)
            if target and delta == nil then  -- is endFrame inclusive here? (same check as placing captions)
              local got = math.floor(target:GetDuration() + 0.5)
              delta = dur - got
              if got ~= dur then tl:DeleteClips({target}, false); target = append(delta) end
            end
            if target then copies = copies + 1 else warns.copy = "Resolve didn't add the copy of " .. tostring(c.name) end
          end
        end
        if target then
          local props = {}
          for k, v in pairs(L.props or {}) do props[k] = v end
          if fit then props.Scaling = fit end
          local ok, res = pcall(function() return target:SetProperties(props) end)
          if not ok or res == false then
            -- older Resolve: one key at a time, and skip the ones it doesn't know
            for k, v in pairs(props) do
              local ok1 = pcall(function() return target:SetProperty(k, v) end)
              if not ok1 then warns["property " .. k] = "not supported by this Resolve" end
            end
          end
          -- crop edges arrive as fractions of the clip: turn them into this Resolve's crop units
          local cr = L.crop or {0, 0, 0, 0}
          local sw, sh = source_size(target)
          local key = tostring(sw) .. "x" .. tostring(sh)
          if not units[key] then
            local mx, my = crop_units(target)
            if not mx then
              mx, my = sw or 1920, sh or 1080
              warns.crop = "couldn't measure this Resolve's crop units; the crop may be off"
            end
            units[key] = {mx, my}
          end
          local mx, my = units[key][1], units[key][2]
          pcall(function() target:SetProperties({CropLockAspectRatio = false}) end)
          local okc, rc = pcall(function()
            return target:SetProperties({CropLeft = cr[1] * mx, CropRight = cr[2] * mx, CropTop = cr[3] * my,
                                         CropBottom = cr[4] * my, CropSoftness = tonumber(L.soft) or 0})
          end)
          if not okc or rc == false then warns.crop = "Resolve didn't take the crop: " .. tostring(rc) end
          fusion_look(target, (tonumber(L.blur) or 0) * (tonumber(d.blur_max) or 60), tonumber(L.dim) or 0, warns)
        end
      end
      done = done + 1
    end
  end
  if #made > 0 then captions_on_top(tl, warns) end
  return report({action = "layout_apply", clips = done, copies = copies, tracks = made, warnings = warn_list(warns)})
end

local GRAB_KEYS = {"ZoomX", "ZoomY", "Pan", "Tilt", "CropLeft", "CropRight", "CropTop", "CropBottom", "CropSoftness",
                   "RotationAngle", "Opacity", "FlipX", "FlipY"}

HANDLERS.layout_grab = function()
  local p, err = get_project(); if not p then return report({error = err}) end
  local tl; tl, err = get_timeline(p); if not tl then return report({error = err}) end
  local fps = fps_of(tl, p)
  local now = playhead(tl, fps)
  if not now then return report({error = "Couldn't read the playhead."}) end
  local tw, th, beh = timeline_info(p, tl)
  local items, base = {}, nil
  for t = 1, tl:GetTrackCount("video") do
    if tl:GetTrackName("video", t) ~= TRACK_NAME and track_enabled(tl, t) then
      for _, it in ipairs(list(tl:GetItemListInTrack("video", t))) do
        if it:GetStart() <= now and now < it:GetEnd() then
          local sw, sh, mpi = source_size(it)
          local id = mpi and mpi:GetUniqueId()
          base = base or id
          if id and id == base then  -- only the copies of the bottom clip, not titles or overlays
            local all = {}
            pcall(function() all = it:GetProperties() or {} end)
            local props = {}
            for _, k in ipairs(GRAB_KEYS) do
              local v = all[k]
              if v == nil then pcall(function() v = it:GetProperty(k) end) end
              if type(v) == "number" or type(v) == "boolean" then props[k] = v end
            end
            local blur, gain
            pcall(function()
              local comp = it:GetFusionCompByIndex(1)
              local bt = comp and (comp:FindTool("CF_LayoutBlur") or first_tool(comp, "Blur", "Blur1"))
              if bt then blur = bt:GetInput("XBlurSize") end
              local dt = comp and comp:FindTool("CF_LayoutDim")
              if dt then gain = dt:GetInput("Gain") end
            end)
            -- the clip's own Scaling setting decides its size at Zoom 1 (Project Settings = the timeline's)
            local item_beh = beh
            pcall(function()
              local sc = all.Scaling
              if sc == nil then sc = it:GetProperty("Scaling") end
              local map = {[resolve.SCALE_FIT] = "scaleToFit", [resolve.SCALE_FILL] = "scaleToCrop",
                           [resolve.SCALE_CROP] = "centerCrop", [resolve.SCALE_STRETCH] = "stretch"}
              if sc ~= nil and map[sc] then item_beh = map[sc] end
            end)
            items[#items + 1] = {track = t, name = it:GetName(), source_w = sw, source_h = sh, props = props,
                                 blur = blur, gain = gain, behavior = item_beh}
          end
          break
        end
      end
    end
  end
  if #items == 0 then return report({error = "No clip under the playhead."}) end
  local crop_max
  for _, x in ipairs(items) do
    for _, k in ipairs(CROP_KEYS) do
      if (tonumber(x.props[k]) or 0) > 0 then crop_max = crop_max or x end
    end
  end
  if crop_max then  -- measure on that clip, then give it back its own crop
    local it
    for _, y in ipairs(list(tl:GetItemListInTrack("video", crop_max.track))) do
      if y:GetStart() <= now and now < y:GetEnd() then it = y break end
    end
    local saved = {}
    for _, k in ipairs(CROP_KEYS) do saved[k] = tonumber(crop_max.props[k]) or 0 end
    local mx, my = crop_units(it)
    pcall(function() it:SetProperties(saved) end)
    crop_max = mx and {mx, my} or nil
  end
  return report({action = "layout_grab", width = tw, height = th, behavior = beh, items = items, crop_max = crop_max})
end
