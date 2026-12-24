-- CapForge 1 - Get Audio: reports the timeline, In/Out and the source clips under them.
-- (No Resolve render: free Resolve only renders inside its media storage and it would change
-- the user's Deliver settings. CapForge reads the clips' audio files directly.)

-- Where the item's first frame sits in its source, in seconds from the source's start.
-- Resolve gives the position on the source's own clock, which starts at its "Start TC"
-- (00:02:57:00 on a section cut from a longer recording; 01:00:00:00 on most timelines), not at 0.
local function source_start(it, tc0, clip_fps)
  local raw
  local oks, v = pcall(function() return it:GetSourceStartTime() end)
  if oks and v then raw = tonumber(v) end
  if not raw then
    local okf, f = pcall(function() return it:GetSourceStartFrame() end)
    raw = (okf and tonumber(f) or 0) / clip_fps
  end
  if raw >= tc0 - 0.01 then return raw - tc0, raw end
  return raw, raw
end

-- Audio clips of `tl` between its frames a and b, laid out so frame a lands at `out0` seconds.
-- Nested timelines have no file of their own: the timeline inside them is read. Compound clips would be
-- too, but Resolve (as of Dec 2026) gives no timeline for them, so they land in `skipped` with any other
-- clip that has no file, and Generate asks for Decompose in Place.
local function collect(p, tl, a, b, out0, depth, segs, skipped)
  local fps = fps_of(tl, p)
  for t = 1, tl:GetTrackCount("audio") do
    local enabled = true
    pcall(function() enabled = tl:GetIsTrackEnabled("audio", t) end)
    if enabled then
      for _, it in ipairs(list(tl:GetItemListInTrack("audio", t))) do
        local s, e = it:GetStart(), it:GetEnd()
        if e > a and s < b then
          local cs, ce = math.max(s, a), math.min(e, b)  -- the part of the clip inside the window
          local rec_start, rec_end = out0 + (cs - a) / fps, out0 + (ce - a) / fps
          local mpi = it:GetMediaPoolItem()
          local path, props = "", {}
          if mpi then
            local okp, pr = pcall(function() return mpi:GetClipProperty() end)
            if okp and type(pr) == "table" then props = pr; path = pr["File Path"] or "" end
          end
          local inner
          if path == "" and mpi and depth < 8 then
            local okt, itl = pcall(function() return mpi:GetTimeline() end)
            if okt and itl then inner = itl end
          end
          if path ~= "" then
            local clip_fps = tonumber(props["FPS"]) or fps
            local tc0 = 0
            local h, m, sec, ff = tostring(props["Start TC"] or ""):match("(%d+)[:;](%d+)[:;](%d+)[:;](%d+)")
            if h then tc0 = tonumber(h) * 3600 + tonumber(m) * 60 + tonumber(sec) + tonumber(ff) / clip_fps end
            local src, raw = source_start(it, tc0, clip_fps)
            segs[#segs + 1] = {path = path, rec_start = rec_start, rec_end = rec_end, src_start = src + (cs - s) / fps,
                               src_raw = raw, start_tc = tc0}
          elseif inner then
            local ifps = fps_of(inner, p)
            local istart = inner:GetStartFrame()
            local src = source_start(it, istart / ifps, ifps)
            local ia = istart + (src + (cs - s) / fps) * ifps
            collect(p, inner, ia, ia + (ce - cs) / fps * ifps, rec_start, depth + 1, segs, skipped)
          elseif mpi then
            local okn, name = pcall(function() return it:GetName() end)
            skipped[#skipped + 1] = okn and name or "a clip"
          end
        end
      end
    end
  end
end

HANDLERS.get_audio = function()
  local p, err = get_project(); if not p then return report({error = err}) end
  local tl; tl, err = get_timeline(p); if not tl then return report({error = err}) end
  local fps = fps_of(tl, p)
  local mi, mo, has_marks = marks(tl)
  local info = {
    action = "get_audio", project = p:GetName(), timeline = tl:GetName(), timeline_id = tl:GetUniqueId(),
    fps = fps, start_frame = tl:GetStartFrame(), mark_in = mi, mark_out = mo, has_marks = has_marks,
    template = find_template(p) ~= nil, caption_track = find_track(tl),
  }
  if not has_marks then
    info.error = "Set In and Out marks around the part to caption (I and O keys), then run this again."
    return report(info)
  end

  -- source clips under In/Out (inside compound clips too)
  local segs, skipped = {}, {}
  collect(p, tl, mi, mo, 0, 0, segs, skipped)
  info.segments = segs
  info.skipped = skipped

  return report(info)
end
