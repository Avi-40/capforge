-- Test runner: luajit runner.lua <generated-script.lua> [scenario]
-- Builds a fake Resolve/Fusion, runs the script in a sandbox like free Resolve's
-- (no io/require/dofile/os.execute) and prints the script's result line + a state summary.

local scenario = arg[2] or "default"
-- the comp's current time (where Fusion drops its stray key); "playhead30": a reused clip with the playhead
-- 30 frames in, and like the Resolve API, comp.CurrentTime can't be read
STRAY_AT = (scenario == "playhead30" or scenario == "nodelete") and 30 or 0

-- ---------------------------------------------------------------- fake Fusion
local Tool = {}
local Input = {}
local tool_n = 0

local function new_input(tool, name)
  return setmetatable({__tool = tool, __name = name}, Input)
end
Input.__index = {
  GetConnectedOutput = function(self)
    local src = rawget(self.__tool, "__conn")[self.__name]
    if not src then return nil end
    return {GetTool = function() return src end}
  end,
  SetExpression = function(self, expr) rawget(self.__tool, "__expr")[self.__name] = expr; return true end,
}
Input.__newindex = function(self, frame, value)
  local spl = rawget(self.__tool, "__conn")[self.__name]
  assert(spl and (spl.ID == "BezierSpline" or spl.ID == "PolyPath"), "no spline on " .. self.__name)
  assert(type(frame) == "number", "frame must be a number")
  rawget(spl, "__keys")[frame] = value
end

local methods = {}
function methods:SetInput(name, value)
  assert(type(value) == "number" or type(value) == "string" or type(value) == "table", "bad SetInput " .. name)
  rawget(self, "__vals")[name] = value
  return true
end
function methods:ConnectInput(name, src)
  if src == nil then rawget(self, "__conn")[name] = nil else
    assert(getmetatable(src) == Tool, "ConnectInput needs a tool")
    rawget(self, "__conn")[name] = src
  end
  return true
end
function methods:AddModifier(inp, id)
  local m = Tool.new(rawget(self, "__comp"), id)
  rawget(self, "__conn")[inp] = m
  return true
end
function methods:SetKeyFrames(kf, replace)
  local keys = rawget(self, "__keys")
  for f, v in pairs(kf) do assert(type(f) == "number" and v[1] ~= nil, "bad key"); keys[f] = v end
  return true
end
function methods:GetInput(name) return rawget(self, "__vals")[name] end
function methods:GetKeyFrames()
  local o = {}
  for f, v in pairs(rawget(self, "__keys")) do o[f] = v[1] end
  return o
end
function methods:DeleteKeyFrames(a, b)
  if scenario == "nodelete" then return false end  -- a Resolve where deleting keys doesn't work
  local keys = rawget(self, "__keys")
  for f in pairs(keys) do if f >= a and f <= (b or a) then keys[f] = nil end end
  return true
end
function methods:SetAttrs(a) if a.TOOLS_Name then rawset(self, "__name", a.TOOLS_Name) end end
function methods:GetAttrs() return {TOOLS_Name = rawget(self, "__name"), TOOLS_RegID = rawget(self, "ID")} end
function methods:Delete()
  local tools = rawget(self, "__comp").tools
  for i, t in ipairs(tools) do if t == self then table.remove(tools, i) break end end
end

Tool.__index = function(self, k)
  if methods[k] then return methods[k] end
  if k == "Output" then return {__out = self} end
  return new_input(self, k)
end
Tool.__newindex = function(self, k, v)
  if type(v) == "table" and getmetatable(v) == Tool then
    if rawget(v, "ID") == "BezierSpline" then  -- Resolve keys the old value at the current time
      local old = rawget(self, "__vals")[k]
      rawget(v, "__keys")[STRAY_AT] = {type(old) == "number" and old or 0.0}
    end
    rawget(self, "__conn")[k] = v
  elseif type(v) == "table" and v.__out then rawget(self, "__conn")[k] = v.__out
  else rawget(self, "__vals")[k] = v end
end
function Tool.new(comp, id, name)
  tool_n = tool_n + 1
  local t = {ID = id, __comp = comp, __name = name or (id .. tool_n), __vals = {}, __conn = {}, __expr = {},
             __keys = {}}
  return setmetatable(t, Tool)
end

local Comp = {}
Comp.__index = Comp
function Comp.new()
  local c = setmetatable({tools = {}, locked = 0}, Comp)
  c.tools[1] = Tool.new(c, "TextPlus", "Template")
  c.tools[2] = Tool.new(c, "MediaOut", "MediaOut1")
  return c
end
function Comp:GetToolList(sel, id)
  local out = {}
  for _, t in ipairs(self.tools) do if id == nil or t.ID == id then out[#out + 1] = t end end
  return out
end
function Comp:FindTool(n) for _, t in ipairs(self.tools) do if rawget(t, "__name") == n then return t end end end
function Comp:AddTool(id, x, y) local t = Tool.new(self, id); self.tools[#self.tools + 1] = t; return t end
function Comp:BezierSpline() return Tool.new(self, "BezierSpline") end
function Comp:PolyPath() return Tool.new(self, "PolyPath") end
function Comp:Lock() self.locked = self.locked + 1 end
function Comp:Unlock() self.locked = self.locked - 1 end
function Comp:StartUndo() end
function Comp:EndUndo() end
function Comp:SetData(k, v) self.data = self.data or {}; self.data[k] = v; return true end
function Comp:GetData(k) return (self.data or {})[k] end

-- ---------------------------------------------------------------- fake Resolve
local Item = {}
Item.__index = Item
function Item.new(start, dur, name) return setmetatable({start = start, dur = dur, name = name, comp = Comp.new()}, Item) end
function Item:GetStart() return self.start end
function Item:GetEnd() return self.start + self.dur end
function Item:GetDuration() return self.dur end
function Item:GetName() return self.name end
function Item:SetName(n) self.name = n; return true end
function Item:GetFusionCompByIndex(i) if self.comps then return self.comps[i] end return self.comp end
function Item:GetFusionCompCount() if self.comps then return #self.comps end return self.comp and 1 or 0 end
function Item:AddFusionComp()
  local c = setmetatable({tools = {}, locked = 0}, Comp)
  local mi = Tool.new(c, "MediaIn", "MediaIn1")
  local mo = Tool.new(c, "MediaOut", "MediaOut1")
  c.tools = {mi, mo}
  rawget(mo, "__conn").Input = mi
  self.comps = self.comps or {}
  self.comps[#self.comps + 1] = c
  return c
end
function Item:GetLeftOffset() return self.left or 0 end
function Item:GetProperties() local o = {} for k, v in pairs(self.props or {}) do o[k] = v end return o end
function Item:GetProperty(k) return (self.props or {})[k] end
function Item:SetProperties(t)
  for k, v in pairs(t) do assert(type(v) == "number" or type(v) == "boolean", "bad property " .. k) end
  self.props = self.props or {}
  local max = {CropLeft = 3413.33, CropRight = 3413.33, CropTop = 1920, CropBottom = 1920}
  for k, v in pairs(t) do self.props[k] = (max[k] and v > max[k]) and max[k] or v end
  PROPSETS = (PROPSETS or 0) + 1
  return true
end
function Item:GetMediaPoolItem() return self.mpi end
function Item:GetSourceStartTime() return self.src_time or 177 + 12.5 end  -- includes the start TC, like Resolve

local function clip(name, typ, path, fps)
  return {fps = fps or 60, GetName = function() return name end, GetUniqueId = function() return "mpi-" .. name end,
          GetClipProperty = function(_, key)
            local all = {Type = typ, ["File Path"] = path or "", FPS = tostring(fps or 60),
                         ["Start TC"] = "00:02:57:00", Resolution = "1920x1080"}
            if key then return all[key] end
            return all
          end,
          ExportFrame = function(_, offset, opts)
            EXPORTS = EXPORTS or {}
            EXPORTS[#EXPORTS + 1] = {kind = "source", offset = offset, path = opts.filePath}
            return {success = true, width = 1600, height = 900}
          end}
end

local tracks = {video = {{name = "Video 1", items = {}}}, audio = {{name = "Audio 1", items = {}}}}
local a = Item.new(86400, 2000, "S01.mov"); a.mpi = clip("S01.mov", "Video + Audio", "/tmp/S01.mov")
tracks.audio[1].items[1] = a
if scenario == "compound" or scenario == "unreadable" then
  -- a compound clip on Audio 2, from 2 s after In for 10 s, showing its inner timeline from 1 s in
  local v = Item.new(86400, 2000, "voice.wav"); v.mpi = clip("voice.wav", "Audio", "/tmp/voice.wav")
  local late = Item.new(87100, 300, "late.wav"); late.mpi = clip("late.wav", "Audio", "/tmp/late.wav")
  local inner = {}
  function inner:GetSettings() return {timelineFrameRate = "60"} end
  function inner:GetStartFrame() return 86400 end
  function inner:GetTrackCount() return 1 end
  function inner:GetItemListInTrack() return {v, late} end
  function inner:GetIsTrackEnabled() return true end
  local c = Item.new(86640, 600, "Compound Clip 1"); c.src_time = 1440 + 1  -- inner timeline starts at 01:00:00:00
  c.mpi = clip("Compound Clip 1", "Compound")
  if scenario == "compound" then c.mpi.GetTimeline = function() return inner end end
  tracks.audio[2] = {name = "Audio 2", items = {c}}
end
local has_template = scenario ~= "no_template" and scenario ~= "import_fails"
if scenario == "grab" then
  local cap = Item.new(86500, 60, "WHATEVER CAR NOLAN")
  local tp = cap.comp:FindTool("Template")
  for k, v in pairs({Font = "Poppins", Style = "SemiBold", Size = 0.064, CharacterSpacingClone = 0.95,
                     Red1 = 1, Green1 = 0.9, Blue1 = 0.8, Center = {0.5, 0.62}, Enabled2 = 0, Enabled3 = 1,
                     Opacity3 = 0.5, SoftnessX3 = 6, Offset3 = {0, -0.004}}) do rawget(tp, "__vals")[k] = v end
  local key = cap.comp:AddTool("TextPlus"); key:SetAttrs({TOOLS_Name = "CF_Key2"})
  for k, v in pairs({Red1 = 0, Green1 = 1, Blue1 = 0.2}) do rawget(key, "__vals")[k] = v end
  local gl = cap.comp:AddTool("SoftGlow"); gl:SetAttrs({TOOLS_Name = "CF_Glow"})
  rawget(gl, "__vals").Gain = 1.5; rawget(gl, "__vals").XGlowSize = 14
  tracks.video[2] = {name = "CapForge Captions", items = {cap}}
end
if scenario == "edits" then
  -- three placed captions: #0 retyped in the Inspector, #1 trimmed, #2 deleted; plus a clip CapForge didn't make
  local function cap(start, dur, idx, text)
    local it = Item.new(start, dur, text)
    if idx then it.comp:SetData("CapForge.index", idx) end
    local tp = it.comp:FindTool("Template")
    rawget(tp, "__vals").StyledText = text
    return it
  end
  tracks.video[2] = {name = "CapForge Captions", items = {
    cap(86520, 42, 0, "DEKHO BHAI ABHI"), cap(86565, 30, 1, "KITNE SAHI"), cap(86700, 20, nil, "Custom Title")}}
end
if scenario == "placed" or scenario == "inspect" then
  -- captions placed earlier: one where the first caption goes (reused), one that no longer fits (deleted)
  local function old(start, dur, idx)
    local it = Item.new(start, dur, "old")
    it.comp:SetData("CapForge.index", idx)
    it.reused_marker = true
    return it
  end
  tracks.video[2] = {name = "CapForge Captions", items = {old(86520, 42, 0), old(86900, 30, 5)}}
end
if scenario:match("^layout") then
  local g = Item.new(86500, 300, "stream.mkv"); g.mpi = clip("stream.mkv", "Video + Audio", "/tmp/stream.mkv")
  g.comp, g.left = nil, 1200
  local g2 = Item.new(86800, 200, "stream.mkv"); g2.mpi = g.mpi; g2.comp, g2.left = nil, 2000
  tracks.video[1].items = {g, g2}
  local capi = Item.new(86500, 60, "CAPTION"); capi.comp:SetData("CapForge.index", 0)
  tracks.video[2] = {name = "CapForge Captions", items = {capi}}
  if scenario == "layout_grab" then  -- a layout built by hand: zoomed background + a cropped copy above
    g.props = {ZoomX = 3.5, ZoomY = 3.5, Pan = 0, Tilt = 0, CropLeft = 0, CropRight = 0, CropTop = 0, CropBottom = 0}
    local bc = g:AddFusionComp()
    local bt = bc:AddTool("Blur"); bt:SetAttrs({TOOLS_Name = "CF_LayoutBlur"}); rawget(bt, "__vals").XBlurSize = 30
    local cam = Item.new(86500, 300, "stream.mkv"); cam.mpi = g.mpi; cam.comp = nil
    cam.props = {ZoomX = 3.6, ZoomY = 3.6, Pan = -540, Tilt = 700, CropLeft = 1382.4, CropRight = 0, CropTop = 0,
                 CropBottom = 756}
    tracks.video[3] = {name = "Layout · Camera", items = {cam}}
  end
end
local no_marks = scenario == "no_marks"

local TL = {}
function TL:GetName() return "Day 4 Short" end
function TL:GetUniqueId() return "tl-1234-abcd" end
function TL:GetSettings()
  return {timelineFrameRate = "60", timelineResolutionWidth = "1080", timelineResolutionHeight = "1920",
          timelineInputResMismatchBehavior = "scaleToCrop"}
end
function TL:SetTrackEnable(t, i, on) tracks[t][i].off = not on; TRACK_TOGGLES = (TRACK_TOGGLES or 0) + 1; return true end
function TL:GetIsTrackEnabled(t, i) return not (tracks[t][i] or {}).off end
function TL:ExportFrame(offset, opts)
  EXPORTS = EXPORTS or {}
  local hidden = {}
  for i, tr in ipairs(tracks.video) do if tr.off then hidden[#hidden + 1] = i end end
  EXPORTS[#EXPORTS + 1] = {kind = "timeline", offset = offset, path = opts.filePath, hidden = hidden}
  return {success = true, width = 900, height = 1600}
end
function TL:DeleteTrack(t, i) table.remove(tracks[t], i); return true end
function TL:MoveItems(items, pos)
  local dest = tracks.video[pos.trackIndex]
  for _, tr in ipairs(tracks.video) do
    local keep = {}
    for _, it in ipairs(tr.items) do
      local mv = false
      for _, m in ipairs(items) do if m == it then mv = true end end
      if not mv then keep[#keep + 1] = it end
    end
    tr.items = keep
  end
  for _, it in ipairs(items) do dest.items[#dest.items + 1] = it end
  return true
end
function TL:GetStartFrame() return 86400 end
function TL:GetEndFrame() return 88400 end
function TL:GetMarkInOut() if no_marks then return {} end return {video = {["in"] = 120, out = 1680}} end
function TL:GetTrackCount(t) return #tracks[t] end
function TL:GetTrackName(t, i) return tracks[t][i].name end
function TL:SetTrackName(t, i, n) tracks[t][i].name = n; return true end
function TL:AddTrack(t) tracks[t][#tracks[t] + 1] = {name = t .. " " .. (#tracks[t] + 1), items = {}}; return true end
function TL:GetItemListInTrack(t, i) local o = {} for k, v in ipairs(tracks[t][i].items) do o[k] = v end return o end
function TL:GetCurrentTimecode() return "01:00:01:50" end  -- 110 frames after the start (60 fps)
function TL:GetStartTimecode() return "01:00:00:00" end
function TL:SetTrackLock() return true end
function TL:SetCurrentTimecode(tc) print("PLAYHEAD", tc); return true end
function TL:DeleteClips(items)
  for _, tr in ipairs(tracks.video) do
    local keep = {}
    for _, it in ipairs(tr.items) do
      local del = false
      for _, d in ipairs(items) do if d == it then del = true end end
      if not del then keep[#keep + 1] = it end
    end
    tr.items = keep
  end
  return true
end

local render = {}
local P = {}
function P:GetName() return "Streams" end
function P:GetCurrentTimeline() return TL end
function P:GetSetting() return "60" end
function P:GetRenderFormats() return {Wave = "wav", QuickTime = "mov"} end
function P:GetRenderCodecs(ext) if ext == "wav" then return {["Linear PCM"] = "LinearPCM"} end return {DNxHR = "DNxHR"} end
function P:SetCurrentRenderMode() return true end
function P:SetCurrentRenderFormatAndCodec(f, c) render.format, render.codec = f, c; return true end
function P:SetRenderSettings(s) render.settings = s; return true end
function P:AddRenderJob() return "job-1" end
function P:StartRendering(ids) render.started = ids[1]; return true end
function P:DeleteRenderJob() return true end
function P:GetRenderJobList() return {{JobId = "old", OutputFilename = "capforge_1.wav"}} end
local MP, imported, current = {}, false, "the user's bin"
-- titles already in the media pool, per scenario; CapForge's own bin appears after ImportFolderFromFile
local titles = {default = {clip("Text+", "Fusion Title")}, slow_template = {clip("Text+", "Fusion Title", nil, 24)},
                other_title = {clip("My Text Look", "Fusion Title")}}
function MP:GetRootFolder()
  local found = has_template and {unpack(titles[scenario] or titles.default)} or {}
  if imported then found[#found + 1] = clip("CapForge Caption", "Titre Fusion", nil, 120) end  -- a French Resolve
  local sub = {GetClipList = function() return found end, GetSubFolderList = function() return {} end}
  return {GetClipList = function() return {clip("S01.mov", "Video + Audio")} end,
          GetSubFolderList = function() return {sub} end}
end
function MP:GetCurrentFolder() return current end
function MP:SetCurrentFolder(f) current = f; return true end
function MP:ImportFolderFromFile(path)
  print("IMPORT", path, type(current))
  if scenario == "import_fails" then return false end
  imported = true
  return true
end
function MP:AppendToTimeline(infos)
  local out = {}
  for _, i in ipairs(infos) do
    -- like Resolve 21.2: whole title frames, turned into timeline frames (60 fps here). "inclusive": endFrame counts
    local n = i.endFrame - i.startFrame + (scenario == "inclusive" and 1 or 0)
    local dur = i.mediaType and n or math.floor(n * 60 / i.mediaPoolItem.fps + 1e-6)
    local it = Item.new(i.recordFrame, dur, i.mediaPoolItem:GetName())
    if i.mediaType then it.media_type, it.comp, it.mpi, it.left = i.mediaType, nil, i.mediaPoolItem, i.startFrame end
    local tr = tracks.video[i.trackIndex]
    tr.items[#tr.items + 1] = it
    out[#out + 1] = it
  end
  return out
end
function P:GetMediaPool() return MP end

local R = {SCALE_USE_PROJECT = 0, SCALE_CROP = 1, SCALE_FIT = 2, SCALE_FILL = 3, SCALE_STRETCH = 4}
if scenario:find("old_api") then R.SCALE_FIT = nil end
function R:GetProjectManager() return {GetCurrentProject = function() return P end} end
function R:GetVersionString() return "21.2.0 (fake)" end

-- ---------------------------------------------------------------- run sandboxed
local f = assert(io.open(arg[1], "r"))
local src = f:read("*a"); f:close()
local fn = assert(loadstring(src, "=CapForge test.lua"))
-- Fusion's file object (the only file access free Resolve's sandbox leaves): ReadLine keeps the line break
-- like Resolve: it knows only the system fonts until AddFont is given a file
local FONTS = {Montserrat = {Black = "/f/m.ttf"}, Bangers = {Regular = "/f/b.ttf"},
               Inter = {Bold = "/f/i.ttf"}}
local FU = {FontManager = {
  GetFontList = function() return FONTS end,
  AddFont = function(_, file)  -- "ComicNeue-BoldItalic.ttf" is Comic Neue, Bold Italic
    local family, style = file:match("([^/]-)%-([^/%-]+)%.%a+$")
    if not family then return false end
    local words = function(w) return (w:gsub("(%l)(%u)", "%1 %2")) end
    FONTS[words(family)] = {[words(style)] = file}
    return true
  end,
}}
function FU:OpenFile(path, mode)
  local h = io.open(path, mode == 2 and "w" or "r")
  if not h then return nil end
  return {ReadLine = function() local l = h:read("*L"); return l end,
          WriteLine = function(_, text) h:write(text, "\n") end,
          Close = function() h:close() end}
end
local function exists(p) local h = io.open(p, "r"); if h then h:close(); return true end; return false end
local function wait(sec) if scenario == "live" then os.execute("sleep " .. sec) end end
local env = {resolve = R, fusion = FU, fu = FU, bmd = {wait = wait, fileexists = exists},
             print = print, pairs = pairs, ipairs = ipairs, type = type, tostring = tostring, tonumber = tonumber,
             error = error, pcall = pcall, math = math, string = string, table = table, next = next,
             select = select, unpack = unpack, setmetatable = setmetatable, getmetatable = getmetatable,
             loadstring = loadstring, setfenv = setfenv, getfenv = getfenv, os = {getenv = os.getenv, time = os.time, date = os.date}}
setfenv(fn, env)
local ok, err = pcall(fn)
print("RESULT", ok, err)

print("BIN", current)

-- state summary: one JSON line per placed caption
local function enc(v)
  local t = type(v)
  if t == "table" then
    if getmetatable(v) == Tool then return enc(rawget(v, "__name")) end
    local n, isarr = 0, true
    for k in pairs(v) do n = n + 1; if type(k) ~= "number" then isarr = false end end
    local parts = {}
    if isarr and n > 0 then
      for i = 1, n do parts[i] = enc(v[i]) end
      return "[" .. table.concat(parts, ",") .. "]"
    end
    local keys = {}
    for k in pairs(v) do keys[#keys + 1] = tostring(k) end
    table.sort(keys)
    for _, k in ipairs(keys) do
      local val = v[k]; if val == nil then val = v[tonumber(k)] end
      parts[#parts + 1] = string.format("%q", k) .. ":" .. enc(val)
    end
    return "{" .. table.concat(parts, ",") .. "}"
  elseif t == "string" then return string.format("%q", v):gsub("\\\n", "\\n")
  elseif t == "number" or t == "boolean" then return tostring(v)
  end
  return "null"
end

local function nkeys(spl) local n = 0 for _ in pairs(rawget(spl, "__keys")) do n = n + 1 end return n end

for ti, tr in ipairs(tracks.video) do
  print("TRACK", ti, tr.name, #tr.items)
  for _, it in ipairs(tr.items) do
    local c = it.comp or (it.comps and it.comps[1]) or {tools = {}, locked = 0}
    local tools = {}
    for _, t in ipairs(c.tools) do
      local d = {id = rawget(t, "ID"), vals = rawget(t, "__vals"), expr = rawget(t, "__expr"), conn = {}, keys = {}}
      for inp, src in pairs(rawget(t, "__conn")) do
        d.conn[inp] = rawget(src, "__name")
        local sid = rawget(src, "ID")
        if sid == "BezierSpline" or sid == "PolyPath" then
          d.keys[inp] = nkeys(src)
          if sid == "BezierSpline" then
            d.kf = d.kf or {}
            local ks = {}
            for f, v in pairs(rawget(src, "__keys")) do
              if type(v[1]) == "number" then ks[#ks + 1] = {f, v[1], v.LH or false, v.RH or false} end
            end
            table.sort(ks, function(x, y) return x[1] < y[1] end)
            d.kf[inp] = ks
          end
        end
        if sid == "StyledTextFollower" or sid == "TextScramble" then
          local m = {id = sid, vals = rawget(src, "__vals"), keys = {}, at0 = {}, steps = {}}
          for mi, ms in pairs(rawget(src, "__conn")) do
            m.keys[mi] = nkeys(ms)
            if rawget(ms, "ID") == "BezierSpline" then
              m.kf = m.kf or {}
              local ks = {}
              for f, v in pairs(rawget(ms, "__keys")) do
                if type(v[1]) == "number" then ks[#ks + 1] = {f, v[1], v.LH or false, v.RH or false} end
              end
              table.sort(ks, function(x, y) return x[1] < y[1] end)
              m.kf[mi] = ks
            end
            local k0 = rawget(ms, "__keys")[0]
            if k0 and type(k0[1]) == "number" then m.at0[mi] = k0[1] end
            if mi == "Order" or mi == "Delay" or mi == "DelayByCharacterPosition" then
              local st = {}
              for f, v in pairs(rawget(ms, "__keys")) do
                st[#st + 1] = {f, v[1], v.Flags and v.Flags.StepIn or false}
              end
              table.sort(st, function(x, y) return x[1] < y[1] end)
              m.steps[mi] = st
            end
            if rawget(ms, "ID") == "StyledTextCLS" then
              local spl = rawget(ms, "__conn").CharacterLevelStyling
              local ck = {}
              for f, v in pairs(spl and rawget(spl, "__keys") or {}) do
                if v.Value then ck[#ck + 1] = {f, v[1], v.Value.__ctor, v.Value.Array} end
              end
              table.sort(ck, function(x, y) return x[1] < y[1] end)
              m.cls = {text = rawget(ms, "__vals").Text, keys = ck}
            end
          end
          d.modifier = m
        end
      end
      tools[rawget(t, "__name")] = d
    end
    print("ITEM", it.start, it.dur, enc({reused = it.reused_marker or false, tools = tools, props = it.props or {},
      media_type = it.media_type or 0, left = it.left or 0, order = (function()
      local o = {} for i, t in ipairs(c.tools) do o[i] = rawget(t, "__name") end return o end)(), locked = c.locked}))
  end
end
for _, e in ipairs(EXPORTS or {}) do print("EXPORT", enc(e)) end
if TRACK_TOGGLES then print("TOGGLES", TRACK_TOGGLES) end
