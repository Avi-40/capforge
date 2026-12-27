-- CapForge shared Lua (runs inside DaVinci Resolve's script sandbox: no io/require/os.execute).
-- Results are reported with error("CAPFORGE_RESULT <nonce> <json>"), which Resolve writes to
-- ResolveDebug.txt where the CapForge window reads it.

local TRACK_NAME = "CapForge Captions"
local TEMPLATE_NAMES = {"CapForge Caption", "CapForge", "Text+"}
local TOOL_PREFIX = "CF_"

-- ------------------------------------------------------------------ json
local function json_str(s)
  s = tostring(s):gsub('[%c"\\]', function(c)
    local map = {['"'] = '\\"', ['\\'] = '\\\\', ['\n'] = '\\n', ['\r'] = '\\r', ['\t'] = '\\t'}
    return map[c] or string.format("\\u%04x", c:byte())
  end)
  return '"' .. s .. '"'
end

local function json(v)
  local t = type(v)
  if t == "nil" then return "null"
  elseif t == "boolean" then return v and "true" or "false"
  elseif t == "number" then
    if v ~= v or v == math.huge or v == -math.huge then return "null" end
    if v == math.floor(v) and math.abs(v) < 1e15 then return string.format("%d", v) end
    return string.format("%.6g", v)
  elseif t == "string" then return json_str(v)
  elseif t == "table" then
    local n = #v
    local is_array = n > 0 or next(v) == nil
    if is_array then
      for k in pairs(v) do if type(k) ~= "number" then is_array = false break end end
    end
    local out = {}
    if is_array then
      for i = 1, n do out[#out + 1] = json(v[i]) end
      return "[" .. table.concat(out, ",") .. "]"
    end
    for k, val in pairs(v) do out[#out + 1] = json_str(k) .. ":" .. json(val) end
    return "{" .. table.concat(out, ",") .. "}"
  end
  return json_str(tostring(v))
end

-- JSON decoder (the payload arrives as one JSON string)
local function utf8_char(cp)
  if cp < 0x80 then return string.char(cp) end
  if cp < 0x800 then return string.char(0xC0 + math.floor(cp / 0x40), 0x80 + cp % 0x40) end
  if cp < 0x10000 then
    return string.char(0xE0 + math.floor(cp / 0x1000), 0x80 + math.floor(cp / 0x40) % 0x40, 0x80 + cp % 0x40)
  end
  return string.char(0xF0 + math.floor(cp / 0x40000), 0x80 + math.floor(cp / 0x1000) % 0x40,
                     0x80 + math.floor(cp / 0x40) % 0x40, 0x80 + cp % 0x40)
end

local function json_decode(s)
  if type(s) ~= "string" then return nil end
  local pos = 1
  local ESC = {n = "\n", t = "\t", r = "\r", b = "\b", f = "\f"}
  local function ws() pos = s:find("[^ \t\r\n]", pos) or (#s + 1) end
  local function str()
    pos = pos + 1
    local buf = {}
    while true do
      local j = s:find('["\\]', pos)
      if not j then error("bad JSON string") end
      buf[#buf + 1] = s:sub(pos, j - 1)
      if s:sub(j, j) == '"' then pos = j + 1; break end
      local e = s:sub(j + 1, j + 1)
      if e == "u" then
        local cp = tonumber(s:sub(j + 2, j + 5), 16)
        pos = j + 6
        if cp >= 0xD800 and cp <= 0xDBFF and s:sub(pos, pos + 1) == "\\u" then
          local lo = tonumber(s:sub(pos + 2, pos + 5), 16)
          cp = 0x10000 + (cp - 0xD800) * 0x400 + (lo - 0xDC00)
          pos = pos + 6
        end
        buf[#buf + 1] = utf8_char(cp)
      else
        buf[#buf + 1] = ESC[e] or e
        pos = j + 2
      end
    end
    return table.concat(buf)
  end
  local val
  val = function()
    ws()
    local c = s:sub(pos, pos)
    if c == "{" then
      pos = pos + 1
      local t = {}
      ws()
      if s:sub(pos, pos) == "}" then pos = pos + 1; return t end
      while true do
        ws(); local k = str(); ws(); pos = pos + 1  -- ':'
        t[k] = val(); ws()
        local d = s:sub(pos, pos); pos = pos + 1
        if d == "}" then return t end
      end
    elseif c == "[" then
      pos = pos + 1
      local t, n = {}, 0
      ws()
      if s:sub(pos, pos) == "]" then pos = pos + 1; return t end
      while true do
        n = n + 1; t[n] = val(); ws()
        local d = s:sub(pos, pos); pos = pos + 1
        if d == "]" then return t end
      end
    elseif c == '"' then return str()
    elseif s:sub(pos, pos + 3) == "true" then pos = pos + 4; return true
    elseif s:sub(pos, pos + 4) == "false" then pos = pos + 5; return false
    elseif s:sub(pos, pos + 3) == "null" then pos = pos + 4; return nil
    end
    local num = s:match("^-?[%d%.eE%+%-]+", pos)
    if not num then error("bad JSON at " .. pos) end
    pos = pos + #num
    return tonumber(num)
  end
  return val()
end

-- Every action is a handler in HANDLERS that *returns* its result (`return report({...})`). A menu script
-- delivers it through the log (run_menu); the resident bridge writes it to a file (bridge.lua).
local HANDLERS = {}
local function report(payload) return payload end

local function deliver(payload)
  error("CAPFORGE_RESULT " .. CF.nonce .. " " .. json(payload), 0)
end

-- ------------------------------------------------------------------ resolve helpers
local function app()
  return resolve or (bmd and bmd.scriptapp and bmd.scriptapp("Resolve"))
end

local function get_project()
  local r = app()
  if not r then return nil, "No Resolve scripting object." end
  local pm = r:GetProjectManager()
  local p = pm and pm:GetCurrentProject()
  if not p then return nil, "No project is open in Resolve." end
  return p
end

local function get_timeline(p)
  local tl = p:GetCurrentTimeline()
  if not tl then return nil, "Open a timeline in Resolve first." end
  return tl
end

local function fps_of(tl, p)
  local v
  local ok, s = pcall(function() return tl:GetSettings() end)
  if ok and type(s) == "table" then v = s.timelineFrameRate end
  if not v then
    ok, v = pcall(function() return tl:GetSetting("timelineFrameRate") end)
    if not ok then v = nil end
  end
  if not v and p then
    ok, v = pcall(function() return p:GetSetting("timelineFrameRate") end)
    if not ok then v = nil end
  end
  v = tostring(v or "24"):gsub("DF", "")
  return tonumber(v) or 24
end

local function marks(tl)
  local start = tl:GetStartFrame()
  local mi, mo
  local ok, m = pcall(function() return tl:GetMarkInOut() end)
  if ok and type(m) == "table" then
    for _, key in ipairs({"video", "audio"}) do
      local r = m[key]
      if type(r) == "table" and r["in"] and r["out"] then
        mi, mo = tonumber(r["in"]), tonumber(r["out"])
        break
      end
    end
  end
  if not mi then return start, tl:GetEndFrame(), false end
  if mi < start then mi, mo = mi + start, mo + start end -- reported relative to timeline start
  return mi, mo, true
end

-- Resolve hands back lists in several shapes ({obj,...}, {[1.0]=obj}, {name=obj}, even {obj=index}).
-- Collect only the API objects (userdata/tables), whichever side of the pair they sit on.
local function is_obj(x) local t = type(x); return t == "userdata" or t == "table" end
local function list(t)
  local out = {}
  if type(t) ~= "table" then return out end
  local keyed = {}
  for k, v in pairs(t) do
    if is_obj(v) then keyed[#keyed + 1] = {type(k) == "number" and k or math.huge, v}
    elseif is_obj(k) then keyed[#keyed + 1] = {type(v) == "number" and v or math.huge, k} end
  end
  table.sort(keyed, function(a, b) return a[1] < b[1] end)
  for _, kv in ipairs(keyed) do out[#out + 1] = kv[2] end
  return out
end

local function find_track(tl)
  for i = 1, tl:GetTrackCount("video") do
    if tl:GetTrackName("video", i) == TRACK_NAME then return i end
  end
  return 0
end

local function ensure_track(tl)
  local idx = find_track(tl)
  if idx > 0 then return idx end
  if not tl:AddTrack("video") then return nil end
  idx = tl:GetTrackCount("video")
  tl:SetTrackName("video", idx, TRACK_NAME)
  return idx
end

local function walk(folder, fn)
  if not is_obj(folder) then return end
  fn(folder)
  for _, sub in ipairs(list(folder:GetSubFolderList())) do walk(sub, fn) end
end

-- The media pool title every caption is a copy of. Returns the best one that is usable on a timeline at `fps`, and
-- the best one of any kind (nil if there's none).
-- A title runs at its own frame rate, and its length on the timeline can only be a whole number of ITS frames, so one
-- slower than the timeline can't make every caption length.
local function template_fps(clip)
  local ok, v = pcall(function() return clip:GetClipProperty("FPS") end)
  if ok and type(v) == "table" then v = v.FPS end
  return ok and tonumber(v) or nil
end

local function find_template(p, fps)
  local good, good_rank, any, any_rank
  walk(p:GetMediaPool():GetRootFolder(), function(folder)
    for _, clip in ipairs(list(folder:GetClipList())) do
      local ok, props = pcall(function() return clip:GetClipProperty() end)
      local ctype = (ok and type(props) == "table" and tostring(props.Type or "")) or ""
      local name = tostring(clip:GetName())
      -- our own title goes by name alone: Resolve translates "Type" with its interface language
      if name == TEMPLATE_NAMES[1] or ctype:find("Fusion") or ctype:find("Title") or ctype:find("Generator") then
        local rank
        for i, n in ipairs(TEMPLATE_NAMES) do if n == name then rank = i end end
        if rank and (template_fps(clip) or fps) > fps - 0.01 and (not good_rank or rank < good_rank) then
          good, good_rank = clip, rank
        end
        if not rank and name:lower():find("text") then rank = #TEMPLATE_NAMES + 1 end
        if rank and (not any_rank or rank < any_rank) then any, any_rank = clip, rank end
      end
    end
  end)
  return good, any
end

-- Finds the title, or adds CapForge's own: a "CapForge" bin with one Text+ in it (assets/capforge-caption.drb).
local function ensure_template(p, fps)
  local good, any = find_template(p, fps)
  if good or not CF.template_bin then return good or any end
  local mp = p:GetMediaPool()
  local prev
  pcall(function() prev = mp:GetCurrentFolder(); mp:SetCurrentFolder(mp:GetRootFolder()) end)
  pcall(function() mp:ImportFolderFromFile(CF.template_bin) end)
  if prev then pcall(function() mp:SetCurrentFolder(prev) end) end
  good, any = find_template(p, fps)
  return good or any
end

local function frames_to_tc(frame, fps)
  local nominal = math.floor(fps + 0.5)
  frame = math.floor(frame)
  local ff = frame % nominal
  local s = math.floor(frame / nominal)
  return string.format("%02d:%02d:%02d:%02d", math.floor(s / 3600), math.floor(s / 60) % 60, s % 60, ff)
end

-- ------------------------------------------------------------------ fusion styling
local function rgb(hex)
  hex = tostring(hex or "#ffffff"):gsub("#", "")
  return tonumber(hex:sub(1, 2), 16) / 255, tonumber(hex:sub(3, 4), 16) / 255, tonumber(hex:sub(5, 6), 16) / 255
end

local EASE = {smooth = {0.33, 0.0}, linear = {0.33, 0.33}, snappy = {0.15, 0.7}, slow = {0.6, 0.0}}

local function set(tool, name, value, warns)
  local ok, err = pcall(function() tool:SetInput(name, value) end)
  if not ok then warns[name] = tostring(err) end
end

-- The comp's current time. On a clip restyled in place it's wherever the playhead was; the Resolve API may not
-- expose comp.CurrentTime, so try the attribute too.
local function comp_now(comp)
  local now
  pcall(function() now = tonumber(comp.CurrentTime) end)
  if not now then pcall(function() now = tonumber(comp:GetAttrs().COMPN_CurrentTime) end) end
  return now or 0
end

-- Fusion drops a key holding the old value at the current time when an input gets animated, and that key
-- survives SetKeyFrames. Read the curve back and delete every key we didn't set, wherever it landed.
local function prune(spl, kf)
  local ok, got = pcall(function() return spl:GetKeyFrames() end)
  if not ok or type(got) ~= "table" then return end
  for f in pairs(got) do
    if type(f) == "number" and kf[f] == nil then
      local keep = false
      for k in pairs(kf) do if math.abs(k - f) < 1e-4 then keep = true end end
      if not keep then pcall(function() spl:DeleteKeyFrames(f, f) end) end
    end
  end
end

-- Self-check: after a caption is built, every curve CapForge made is read back from Resolve; keys it didn't set
-- are reported as warnings (the evidence lands in CapForge's reply file).
local KEYCHECK
local function check_keys(label, spl, kf)
  if not KEYCHECK then return end
  local ok, got = pcall(function() return spl:GetKeyFrames() end)
  if not ok or type(got) ~= "table" then
    KEYCHECK[#KEYCHECK + 1] = label .. ": can't read its keys back"
    return
  end
  local extra = {}
  for f in pairs(got) do
    if type(f) == "number" then
      local mine = false
      for k in pairs(kf) do if math.abs(k - f) < 1e-4 then mine = true end end
      if not mine then extra[#extra + 1] = f end
    end
  end
  if #extra > 0 then
    table.sort(extra)
    KEYCHECK[#KEYCHECK + 1] = label .. " has keys CapForge didn't set at " .. table.concat(extra, ",")
  end
end

local function number_keys(comp, tool, inp, keys, ease, warns)
  local ok, err = pcall(function()
    tool[inp] = comp:BezierSpline()
    local out = tool[inp]:GetConnectedOutput()
    if not out then
      tool:ConnectInput(inp, comp:BezierSpline())
      out = tool[inp]:GetConnectedOutput()
    end
    if not out then error("Resolve won't animate " .. inp .. " from a script") end
    local spl = out:GetTool()
    local e = EASE[ease] or EASE.smooth
    -- Animating an input makes Fusion drop a key at the comp's current time holding the old value, and
    -- that key survives SetKeyFrames. Pin frame 0 (and the current time) to our own starting value.
    if keys[1] and keys[1][1] > 0 then table.insert(keys, 1, {0, keys[1][2]}) end
    local now = comp_now(comp)
    if now > 0 then
      local v = keys[1][2]
      for _, k in ipairs(keys) do if k[1] <= now then v = k[2] end end
      local has = false
      for _, k in ipairs(keys) do if k[1] == now then has = true end end
      if not has then
        local at = 1
        while keys[at] and keys[at][1] < now do at = at + 1 end
        table.insert(keys, at, {now, v})
      end
    end
    local kf = {}
    for i, k in ipairs(keys) do
      local f, v = k[1], k[2]
      local entry = {v}
      if keys[i + 1] then
        local nf, nv = keys[i + 1][1], keys[i + 1][2]
        entry.RH = {(nf - f) * e[1], (nv - v) * e[2]}  -- SetKeyFrames handles are offsets from the key
      end
      if keys[i - 1] then
        local pf, pv = keys[i - 1][1], keys[i - 1][2]
        entry.LH = {-(f - pf) * e[1], -(v - pv) * e[2]}  -- (absolute positions made curves overshoot)
      end
      kf[f] = entry
    end
    spl:SetKeyFrames(kf, true)
    prune(spl, kf)
    check_keys(inp, spl, kf)
  end)
  if not ok then warns["keys " .. inp] = tostring(err) end
end

local function point_keys(comp, tool, inp, keys, warns)
  local ok, err = pcall(function()
    if keys[1] and keys[1][1] > 0 then table.insert(keys, 1, {0, keys[1][2]}) end  -- see number_keys
    tool[inp] = comp:PolyPath()
    for _, k in ipairs(keys) do tool[inp][k[1]] = {k[2][1], k[2][2]} end
  end)
  if not ok then warns["keys " .. inp] = tostring(err) end
end

local function first_tool(comp, id, name)
  local t = name and comp:FindTool(name)
  if t then return t end
  local tools = list(comp:GetToolList(false, id))
  return tools[1]
end

local function keyed(comp, tool, inp, v, ease, warns)
  if type(v) == "table" then number_keys(comp, tool, inp, v, ease or "linear", warns)
  elseif v ~= nil then set(tool, inp, v, warns) end
end

local POS_Y = {top = 0.82, middle = 0.5, bottom = 0.18}

local function center_of(st)
  local adv = st.advanced or {}
  return 0.5 + (tonumber(adv.x_offset) or 0), (POS_Y[st.position or "bottom"] or 0.18) + (tonumber(st.y_offset) or 0)
end

-- Stepped keys ({x, value} pairs): the value jumps at each key and holds. x is a frame, or a character
-- index for the Follower's DelayByCharacterPosition curve. Like number_keys, pins 0 and the current time.
local function step_keys(comp, tool, inp, keys, warns)
  local ok, err = pcall(function()
    tool[inp] = comp:BezierSpline()
    local out = tool[inp]:GetConnectedOutput()
    if not out then error("Resolve won't animate " .. inp .. " from a script") end
    local spl = out:GetTool()
    local now = comp_now(comp)
    local kf, held = {}, keys[1][2]
    for _, k in ipairs(keys) do
      kf[k[1]] = {k[2], Flags = {StepIn = true}}
      if k[1] <= now then held = k[2] end
    end
    if not kf[0] then kf[0] = {keys[1][2], Flags = {StepIn = true}} end
    if now > 0 and not kf[now] then kf[now] = {held, Flags = {StepIn = true}} end
    spl:SetKeyFrames(kf, true)
    prune(spl, kf)
    check_keys(inp, spl, kf)
  end)
  if not ok then warns["keys " .. inp] = tostring(err) end
end

-- Character Level Styling: colour runs {first char, last char (both 0-based), "#rrggbb"} on the fill
-- (style element index 0). keys = {{frame, runs}, ...}; one key = static colours.
local function styled_text(runs)
  local arr = {}
  for _, r in ipairs(runs) do
    local cr, cg, cb = rgb(r[3])
    arr[#arr + 1] = {2000, r[1], r[2], Value = 1, __flags = 256, Index = 0}
    arr[#arr + 1] = {2401, r[1], r[2], Value = cr, __flags = 256, Index = 0}
    arr[#arr + 1] = {2402, r[1], r[2], Value = cg, __flags = 256, Index = 0}
    arr[#arr + 1] = {2403, r[1], r[2], Value = cb, __flags = 256, Index = 0}
  end
  return {__ctor = "StyledText", Array = arr, Flags = {StepIn = true, LockedY = true, __flags = 256}}
end

local function cls_keys(comp, cls, keys, warns)
  local ok, err = pcall(function()
    cls.CharacterLevelStyling = comp:BezierSpline()
    local out = cls.CharacterLevelStyling:GetConnectedOutput()
    if not out then error("Resolve won't animate the word colours from a script") end
    local spl = out:GetTool()
    local now = comp_now(comp)
    local at = {}
    for _, k in ipairs(keys) do at[math.floor(k[1])] = k[2] end
    if not at[0] then at[0] = keys[1][2] end
    local frames = {}
    for f in pairs(at) do frames[#frames + 1] = f end
    table.sort(frames)
    if now > 0 and not at[now] then
      local held = at[0]
      for _, f in ipairs(frames) do if f <= now then held = at[f] end end
      at[now] = held
      frames[#frames + 1] = now
      table.sort(frames)
    end
    local kf = {}
    -- StepIn on the key itself: without it Resolve blends one word's colour slowly into the next
    for i, f in ipairs(frames) do kf[f] = {i - 1, Value = styled_text(at[f]), Flags = {StepIn = true}} end
    spl:SetKeyFrames(kf, true)
    prune(spl, kf)
    check_keys("word colours", spl, kf)
  end)
  if not ok then warns.colours = "word colours: " .. tostring(err) end
end

-- A box's padding as Extend values. The look counts padding in line heights (0.8 of Size, as measured in Resolve);
-- Extend is in units of Size, on top of a box that is already one line high and sticks out ~0.155 at each side.
local function box_extend(box)
  return (tonumber(box.pad_x) or 0.25) * 0.8 - 0.155, (tonumber(box.pad_y) or 0.15) * 0.8
end

-- Background box (Text+ shading element 4): behind the whole line, or behind each word.
local function set_box(t, st, warns)
  local box = (st.advanced or {}).box or {}
  if not box.on then return false end
  local br, bg, bb = rgb(box.color or "#000000")
  set(t, "Enabled4", 1, warns)
  set(t, "ElementShape4", 2, warns)
  set(t, "Level4", box.per_word and 2 or 1, warns)
  set(t, "Red4", br, warns); set(t, "Green4", bg, warns); set(t, "Blue4", bb, warns)
  set(t, "Alpha4", 1.0, warns)
  set(t, "Opacity4", tonumber(box.opacity) or 0.6, warns)
  local ex, ey = box_extend(box)
  set(t, "ExtendHorizontal4", ex, warns)
  set(t, "ExtendVertical4", ey, warns)
  set(t, "Round4", tonumber(box.round) or 0.3, warns)
  return true
end

-- Resolve only looks for fonts in the system folder (/usr/share/fonts on Linux); a caption in any other font comes
-- out empty. Load the look's font from where CapForge found it.
local FONT_OK = {}
local function ensure_font(st, warns)
  local font = st.font or {}
  local family, style = font.family or "Montserrat", font.style or "Black"
  if FONT_OK[family .. "/" .. style] then return end
  pcall(function()
    local fm = (fusion or fu or resolve:Fusion()).FontManager
    local function known() local f = fm:GetFontList()[family]; return f and f[style] end
    if not known() and st.font_file then fm:AddFont(st.font_file) end
    if known() then
      FONT_OK[family .. "/" .. style] = true
    else
      warns.font = "Resolve can't find the font " .. family .. " " .. style .. ", so captions in it may be invisible"
    end
  end)
end

-- Plates: hard copies of the letters (Text+ shading elements 5, 6) and of the box (7, 8), drawn behind them.
-- Resolve only creates an element's controls once it's switched on, and drops values sent before that. Reading
-- one back outside the comp lock makes it create them, so this runs before comp:Lock().
local PLATE, BOX_PLATE = 5, 7
local function arm_plates(t, S, st)
  local box = (st.advanced or {}).box or {}
  local want = {}
  for i in ipairs(S.plates or {}) do want[PLATE + i - 1] = true end
  if box.on then for i in ipairs(S.box_plates or {}) do want[BOX_PLATE + i - 1] = true end end
  if next(want) and box.on then want[4] = true end
  for n = 4, 8 do
    if want[n] then
      pcall(function() t:SetInput("Enabled" .. n, 1); t:GetInput("Red" .. n) end)
    elseif n > 4 then  -- left on by an earlier look, when a clip is restyled in place
      pcall(function() if t:GetInput("Enabled" .. n) == 1 then t:SetInput("Enabled" .. n, 0) end end)
    end
  end
end

local function set_plate(comp, t, n, P, warns)
  local r, g, b = rgb(P.color)
  set(t, "Red" .. n, r, warns); set(t, "Green" .. n, g, warns); set(t, "Blue" .. n, b, warns)
  set(t, "Alpha" .. n, 1.0, warns)
  set(t, "Opacity" .. n, 1.0, warns)
  set(t, "Softness" .. n, 0, warns)
  if P.keys then point_keys(comp, t, "Offset" .. n, P.keys, warns)
  else set(t, "Offset" .. n, {P.offset[1], P.offset[2]}, warns) end
end

local function set_plates(comp, t, S, st, warns)
  local box, size = (st.advanced or {}).box or {}, tonumber((st.font or {}).size) or 0.08
  for i, P in ipairs(S.plates or {}) do
    local n = PLATE + i - 1
    set(t, "ElementShape" .. n, 0, warns)
    set_plate(comp, t, n, P, warns)
  end
  if not box.on then return end
  for i, P in ipairs(S.box_plates or {}) do
    local n = BOX_PLATE + i - 1
    set(t, "ElementShape" .. n, 2, warns)
    set(t, "Level" .. n, box.per_word and 2 or 1, warns)
    local ex, ey = box_extend(box)
    set(t, "ExtendHorizontal" .. n, ex, warns)
    set(t, "ExtendVertical" .. n, ey, warns)
    set(t, "Round" .. n, tonumber(box.round) or 0.3, warns)
    -- a box moves by fractions of the frame width, letters by fractions of Size x width
    local off = {color = P.color, offset = {P.offset[1] * size, P.offset[2] * size}}
    if P.keys then
      off.keys = {}
      for j, k in ipairs(P.keys) do off.keys[j] = {k[1], {k[2][1] * size, k[2][2] * size}} end
    end
    set_plate(comp, t, n, off, warns)
  end
end

-- Line wrap (Resolve 20+ Text+ layout inputs); harmless where they don't exist.
local function set_wrap(t, st)
  local w = tonumber((st.advanced or {}).wrap) or 0
  pcall(function()
    if w > 0 then
      t:SetInput("LayoutType", 1); t:SetInput("Wrap", 1); t:SetInput("LayoutWidth", w)
    else
      t:SetInput("Wrap", 0)
    end
  end)
end

-- Raw Fusion inputs from Style → Advanced → Fusion overrides: {{"Template"|"Follower"|"Glow"|..., input, value}}
local function apply_overrides(comp, st, tools, warns)
  for _, o in ipairs((st.advanced or {}).overrides or {}) do
    local t = tools[o[1]] or comp:FindTool(TOOL_PREFIX .. tostring(o[1]))
    if not t then
      warns["override " .. tostring(o[1])] = "this caption has no " .. tostring(o[1]) .. " (is that effect on?)"
    else
      local v = o[3]
      if type(v) == "table" then v = {v[1], v[2]} end
      local ok, err = pcall(function() t:SetInput(o[2], v) end)
      if not ok then warns["override " .. tostring(o[1]) .. "." .. tostring(o[2])] = tostring(err) end
    end
  end
end

-- One Text+ layer of a caption recipe (see capforge/motion.py).
local function setup_layer(comp, t, text, L, st, warns, drift)
  for _, inp in ipairs({"StyledText", "Start", "End", "Blend", "Center"}) do
    pcall(function() t:ConnectInput(inp, nil) end)
  end
  local font, fx = st.font or {}, st.effects or {}
  set(t, "StyledText", text, warns)
  set(t, "Font", font.family or "Montserrat", warns)
  set(t, "Style", font.style or "Black", warns)
  -- plain values only: Tracking is a mirror of the per-letter spacing, never key or disconnect it
  set(t, "Size", tonumber(font.size) or 0.08, warns)
  set(t, "CharacterSpacingClone", tonumber(font.tracking) or 1.0, warns)
  set(t, "LineSpacingClone", tonumber(font.line_spacing) or 1.0, warns)
  local r, g, b = rgb(L.color or font.color)
  set(t, "Red1", r, warns); set(t, "Green1", g, warns); set(t, "Blue1", b, warns)
  set(t, "Opacity1", tonumber(L.fill) or 1.0, warns)
  local cx, cy = center_of(st)
  if L.shift then
    local pts = {}
    for i, k in ipairs(L.shift) do pts[i] = {k[1], {cx + k[2][1], cy + k[2][2]}} end
    point_keys(comp, t, "Center", pts, warns)
  else
    set(t, "Center", {cx, cy}, warns)
  end
  set_wrap(t, st)
  keyed(comp, t, "Start", L.start or 0, "linear", warns)
  keyed(comp, t, "End", L["end"] or 1, "linear", warns)
  local op = tonumber(st.opacity) or 1.0
  if L.blend then
    local ks = {}
    for i, k in ipairs(L.blend) do ks[i] = {k[1], k[2] * op} end
    number_keys(comp, t, "Blend", ks, "smooth", warns)
  else
    set(t, "Blend", (tonumber(L.alpha) or 1.0) * op, warns)
  end

  -- outline + shadow only on the layer(s) that show every letter, so stacked layers don't double them
  local fx_on = fx.enabled ~= false
  local stroke = L.decor and (tonumber(font.stroke) or 0) or 0
  set(t, "Enabled2", stroke > 0 and 1 or 0, warns)
  if stroke > 0 then
    set(t, "ElementShape2", 1, warns)
    set(t, "Thickness2", stroke * 0.1, warns)
    local sr, sg, sb = rgb(font.stroke_color or "#000000")
    set(t, "Red2", sr, warns); set(t, "Green2", sg, warns); set(t, "Blue2", sb, warns)
    set(t, "Alpha2", 1.0, warns)
    set(t, "Softness2", (tonumber((st.advanced or {}).stroke_softness) or 0) * 10, warns)
  end
  local sh = fx.shadow or {}
  if L.decor and fx_on and (tonumber(sh.strength) or 0) > 0 then
    local ang = math.rad(tonumber(sh.angle) or 45)
    local d = (tonumber(sh.distance) or 0.2) * 0.02
    local hr, hg, hb = rgb((st.advanced or {}).shadow_color or "#000000")
    set(t, "Red3", hr, warns); set(t, "Green3", hg, warns); set(t, "Blue3", hb, warns)
    set(t, "Enabled3", 1, warns)
    set(t, "Opacity3", tonumber(sh.strength), warns)
    set(t, "SoftnessX3", (tonumber(sh.blur) or 0.5) * 10, warns)
    set(t, "SoftnessY3", (tonumber(sh.blur) or 0.5) * 10, warns)
    set(t, "Offset3", {math.cos(ang) * d, -math.sin(ang) * d}, warns)
  else
    set(t, "Enabled3", 0, warns)
  end
  if L.bar then  -- underline: a word-level border fill squashed into a bar under the letters
    local br, bg, bb = rgb(L.color)
    set(t, "Enabled4", 1, warns)
    set(t, "ElementShape4", 2, warns)
    set(t, "Level4", 2, warns)
    set(t, "Red4", br, warns); set(t, "Green4", bg, warns); set(t, "Blue4", bb, warns)
    set(t, "Opacity4", 1.0, warns)
    set(t, "ExtendHorizontal4", 0.02, warns)
    set(t, "ExtendVertical4", -0.35 * (tonumber(font.size) or 0.08), warns)
    set(t, "Offset4", {0, -0.55 * (tonumber(font.size) or 0.08)}, warns)
    set(t, "Round4", 0.5, warns)
  elseif not (L.decor and set_box(t, st, warns)) then
    set(t, "Enabled4", 0, warns)
  end
  local mb = tonumber(st.motion_blur) or 0
  set(t, "MotionBlur", mb > 0 and 1 or 0, warns)
  if mb > 0 then
    set(t, "Quality", 4, warns)
    set(t, "ShutterAngle", 180 * math.min(mb, 2), warns)
  end

  if L.scramble then
    local ok, err = pcall(function()
      t:AddModifier("StyledText", "TextScramble")
      local sc = t.StyledText:GetConnectedOutput():GetTool()
      set(sc, "InputText", text, warns)
      set(sc, "DonTChangeSpaces", 1, warns)
      if L.scramble.chars then set(sc, "SubstituteChars", L.scramble.chars, warns) end
      number_keys(comp, sc, "Randomness", L.scramble.keys, "linear", warns)
    end)
    if not ok then warns.scramble = tostring(err) end
  elseif L.fol and (next(L.fol.num or {}) or next(L.fol.pt or {})) then
    local ok, err = pcall(function()
      t:AddModifier("StyledText", "StyledTextFollower")
      local fol = t.StyledText:GetConnectedOutput():GetTool()
      set(fol, "Order", tonumber(L.fol.order) or 0, warns)
      set(fol, "DelayType", 1, warns)
      set(fol, "Delay", tonumber(L.fol.delay) or 0, warns)
      -- the Follower drives every letter's transform: pin the ones we don't animate to "normal"
      for ch, v in pairs({CharacterSpacing = 1.0, CharacterSizeX = 1.0, CharacterSizeY = 1.0}) do
        if not (L.fol.num or {})[ch] then set(fol, ch, v, warns) end
      end
      for ch, ks in pairs(L.fol.num or {}) do number_keys(comp, fol, ch, ks, L.fol.ease or "smooth", warns) end
      for ch, ks in pairs(L.fol.pt or {}) do point_keys(comp, fol, ch, ks, warns) end
    end)
    if not ok then warns.follower = tostring(err) end
  end
end

-- Modifiers CapForge puts on a caption. A re-place removes them all, so restyling a clip in place never
-- piles up old Followers / splines (which would make every caption heavier for Resolve to load).
local OUR_MODIFIERS = {StyledTextFollower = true, StyledTextCLS = true, TextScramble = true, BezierSpline = true,
                       PolyPath = true, XYPath = true}

local function remove_ours(comp)
  for _, t in ipairs(list(comp:GetToolList(false))) do  -- remove what a previous run added
    local a = t:GetAttrs()
    local name = a.TOOLS_Name or ""
    if name:sub(1, #TOOL_PREFIX) == TOOL_PREFIX or OUR_MODIFIERS[a.TOOLS_RegID or ""] then
      pcall(function() t:Delete() end)
    end
  end
end

-- effects chain: text -> Tilt -> Shake -> Blur -> Glow -> Grow -> Fade -> Stop-motion (returns the last tool).
-- Glow comes before Grow so the glow scales with the letters instead of staying the same size around them.
local function effects_chain(comp, prev, R, st, warns)
  local fx = st.effects or {}
  local fx_on = fx.enabled ~= false
  local x = 1
  local function add(id, name)
    x = x + 1
    local t = comp:AddTool(id, x, 1)
    t:SetAttrs({TOOLS_Name = TOOL_PREFIX .. name})
    t:ConnectInput("Input", prev)
    prev = t
    return t
  end
  if (tonumber(R.tilt) or 0) ~= 0 then
    local tl = add("Transform", "Tilt")
    local cx, cy = center_of(st)
    set(tl, "Pivot", {cx, cy}, warns)
    set(tl, "Angle", tonumber(R.tilt), warns)
  end
  local shake = fx.shake or {}
  if fx_on and (tonumber(shake.motion) or 0) > 0 then
    local xf = add("Transform", "Shake")
    xf:AddModifier("Center", "Shake")
    local sk = xf.Center:GetConnectedOutput():GetTool()
    local amp = 0.012 * tonumber(shake.motion)
    set(sk, "LockXY", 0, warns)
    set(sk, "XMinimum", 0.5 - amp, warns); set(sk, "XMaximum", 0.5 + amp, warns)
    set(sk, "YMinimum", 0.5 - amp, warns); set(sk, "YMaximum", 0.5 + amp, warns)
    set(sk, "Smoothness", math.max(0.5, 25 * (1 - (tonumber(shake.speed) or 0.5))), warns)
  end
  local blur = (fx_on and tonumber(fx.blur)) or 0
  if blur > 0 or R.blur then
    local bt = add("Blur", "Blur")
    if R.blur then
      local ks = {}
      for i, k in ipairs(R.blur) do ks[i] = {k[1], k[2] + blur * 3} end
      number_keys(comp, bt, "XBlurSize", ks, "snappy", warns)
    else
      set(bt, "XBlurSize", blur * 3, warns)
    end
  end
  local glow = fx.glow or {}
  if fx_on and (tonumber(glow.strength) or 0) > 0 then
    local gl = add("SoftGlow", "Glow")
    set(gl, "Gain", tonumber(glow.strength) * 3, warns)
    set(gl, "XGlowSize", 2 + (tonumber(glow.radius) or 0.5) * 30, warns)
    set(gl, "Threshold", tonumber((st.advanced or {}).glow_threshold) or 0.0, warns)
  end
  if R.drift and R.drift.size then
    local gr = add("Transform", "Grow")
    local cx, cy = center_of(st)
    set(gr, "Pivot", {cx, cy}, warns)
    number_keys(comp, gr, "Size", R.drift.size, R.drift.ease or "linear", warns)
  end
  if R.fade then  -- the line fade-out: Gain on all four channels (the text is premultiplied, so this fades it)
    local fd = add("BrightnessContrast", "Fade")
    for _, ch in ipairs({"Red", "Green", "Blue", "Alpha"}) do set(fd, ch, 1, warns) end
    number_keys(comp, fd, "Gain", R.fade, "smooth", warns)
  end
  local stop = math.floor(tonumber(fx.stop_motion) or 1)
  if fx_on and stop > 1 then
    local ts = add("TimeStretcher", "StopMotion")
    set(ts, "InterpolateBetweenFrames", 0, warns)
    local oks, errs = pcall(function()
      ts.SourceTime:SetExpression(string.format("math.floor(time/%d)*%d", stop, stop))
    end)
    if not oks then warns["stop motion"] = tostring(errs) end
  end
  return prev
end

-- Layered build (old): a stack of Text+ layers merged together.
local function build_layers(comp, tp, cap, st, warns)
  local R = cap.recipe or {text = cap.text, layers = {{name = "Text", decor = true}}}
  local prev
  for i, L in ipairs(R.layers) do
    local t = tp
    if i > 1 then
      t = comp:AddTool("TextPlus", 0, i + 1)
      t:SetAttrs({TOOLS_Name = TOOL_PREFIX .. (L.name or ("Layer" .. i))})
    end
    setup_layer(comp, t, R.text or cap.text, L, st, warns, R.drift)
    if prev then
      local m = comp:AddTool("Merge", 1, i + 1)
      m:SetAttrs({TOOLS_Name = TOOL_PREFIX .. "Merge" .. i})
      m:ConnectInput("Background", prev)
      m:ConnectInput("Foreground", t)
      prev = m
    else
      prev = t
    end
  end
  local fol
  pcall(function() fol = tp.StyledText:GetConnectedOutput():GetTool() end)
  return effects_chain(comp, prev, R, st, warns), fol
end

-- Single build (default): ONE Text+; a Follower times every word, Character Level Styling colours them.
-- See spec() in capforge/motion.py for what each field means.
local function build_single(comp, tp, S, st, warns)
  local text = S.text
  local L = {decor = true, fill = 1.0}
  setup_layer(comp, tp, text, L, st, warns, nil)  -- font, colours, outline, shadow, box, position, wrap
  set_plates(comp, tp, S, st, warns)
  set(tp, "Start", 0, warns); set(tp, "End", 1, warns)
  tp:AddModifier("StyledText", "StyledTextFollower")
  local fol = tp.StyledText:GetConnectedOutput():GetTool()
  if not fol then error("Resolve didn't add the Follower to the caption's Text+") end

  if (S.colors and #S.colors > 0) or S.color_keys then
    local okc, errc = pcall(function()
      fol:AddModifier("Text", "StyledTextCLS")
      local cls = fol.Text:GetConnectedOutput():GetTool()
      set(cls, "Text", text, warns)
      cls_keys(comp, cls, S.color_keys or {{0, S.colors}}, warns)
    end)
    if not okc then warns.colours = "word colours: " .. tostring(errc) end
  end

  -- when each letter starts
  if S.delays then
    set(fol, "DelayType", 0, warns)
    set(fol, "Delay", 0, warns)
    if S.switch then  -- only animated when it has to change; a plain value can't pick up stray keys
      step_keys(comp, fol, "Order", {{0, 6}, {S.switch, 0}}, warns)
    else
      set(fol, "Order", 6, warns)
    end
    step_keys(comp, fol, "DelayByCharacterPosition", S.delays, warns)
  else
    set(fol, "DelayType", 1, warns)
    if S.switch then
      step_keys(comp, fol, "Order", {{0, S.order or 0}, {S.switch, 0}}, warns)
      step_keys(comp, fol, "Delay", {{0, S.delay or 0}, {S.switch, 0}}, warns)
    else
      set(fol, "Order", S.order or 0, warns)
      set(fol, "Delay", S.delay or 0, warns)
    end
  end

  -- what every letter does (Follower values only apply when animated, so pin the rest to "normal")
  local F = S.fol or {}
  local num, pt = F.num or {}, F.pt or {}
  for ch, v in pairs({CharacterSpacing = 1.0, CharacterSizeX = 1.0, CharacterSizeY = 1.0}) do
    if not num[ch] then set(fol, ch, v, warns) end
  end
  local function copy(ks) local o = {} for i, k in ipairs(ks) do o[i] = {k[1], k[2]} end return o end
  for ch, ks in pairs(num) do number_keys(comp, fol, ch, copy(ks), F.ease or "smooth", warns) end
  if num.Opacity1 then  -- outline, shadow and a per-word box appear with their letters
    local font, fx = st.font or {}, st.effects or {}
    local box = (st.advanced or {}).box or {}
    if (tonumber(font.stroke) or 0) > 0 then number_keys(comp, fol, "Opacity2", copy(num.Opacity1), F.ease, warns) end
    if fx.enabled ~= false and (tonumber((fx.shadow or {}).strength) or 0) > 0 then
      number_keys(comp, fol, "Opacity3", copy(num.Opacity1), F.ease, warns)
    end
    if box.on and box.per_word then number_keys(comp, fol, "Opacity4", copy(num.Opacity1), F.ease, warns) end
    for i in ipairs(S.plates or {}) do
      number_keys(comp, fol, "Opacity" .. (PLATE + i - 1), copy(num.Opacity1), F.ease, warns)
    end
    if box.on and box.per_word then
      for i in ipairs(S.box_plates or {}) do
        number_keys(comp, fol, "Opacity" .. (BOX_PLATE + i - 1), copy(num.Opacity1), F.ease, warns)
      end
    end
  end
  for ch, ks in pairs(pt) do point_keys(comp, fol, ch, copy(ks), warns) end
  return effects_chain(comp, tp, S, st, warns), fol
end

local function style_comp(comp, cap, st, fps, dur, warns)
  local tp = first_tool(comp, "TextPlus", "Template")
  local mo = first_tool(comp, "MediaOut", "MediaOut1")
  if not tp or not mo then
    warns.template = "The caption template has no Text+/MediaOut. Use the built-in Text+ title."
    return
  end
  ensure_font(st, warns)
  arm_plates(tp, cap.spec or {}, st)
  comp:Lock()
  comp:StartUndo("CapForge caption")
  KEYCHECK = {}
  local ok, err = pcall(function()
    remove_ours(comp)
    local last, fol
    if cap.spec then
      last, fol = build_single(comp, tp, cap.spec, st, warns)
    else
      last, fol = build_layers(comp, tp, cap, st, warns)
    end
    mo:ConnectInput("Input", last)
    apply_overrides(comp, st, {Template = tp, Follower = fol}, warns)
  end)
  comp:EndUndo(true)
  comp:Unlock()
  if #KEYCHECK > 0 and not warns["stray keys"] then
    warns["stray keys"] = "“" .. tostring(cap.text):sub(1, 30) .. "” (comp time " .. comp_now(comp) .. "): " ..
                          table.concat(KEYCHECK, "; ")
  end
  KEYCHECK = nil
  if not ok then warns.style = tostring(err) end
end

local function warn_list(warns)
  local out = {}
  for k, v in pairs(warns) do out[#out + 1] = k .. ": " .. v end
  table.sort(out)
  return out
end

-- Run one handler; never raises. Returns its result table, or {error = ...}.
local function call_handler(name, data)
  if not HANDLERS[name] then return {error = "Unknown CapForge action: " .. tostring(name)} end
  CF.data = data
  local ok, res = pcall(HANDLERS[name])
  if not ok then return {error = tostring(res)} end
  if type(res) ~= "table" then return {error = "The " .. name .. " script returned nothing."} end
  return res
end

local function run_menu(name)
  deliver(call_handler(name, CF.data))
end
