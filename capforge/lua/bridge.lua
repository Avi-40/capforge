-- CapForge 0 - Connect: run this once per Resolve session. It keeps running (no window) so the CapForge app
-- can talk to Resolve directly: no more clicking a script for every step.
--
-- Free Resolve's script sandbox has no io/os.rename/sockets, but Fusion's own file object still works:
-- fu:OpenFile(path, 1) + ReadLine() reads (max 65535 bytes per line), fu:OpenFile(path, 2) + WriteLine()
-- writes. (Same mailbox idea as AutoSubs, MIT, github.com/tmoroney/auto-subs.)
--   request.json   written by CapForge (atomically): "<id> <json {action, data, t}>", split over lines
--   response.json  written here: "<id> <json result>"
--   owner.txt      the running loop's token; starting Connect again takes over and the old loop exits
local F = fusion or fu
local DIR = CF.bridge_dir
local REQ, RES, OWNER, STATUS = DIR .. "/request.json", DIR .. "/response.json", DIR .. "/owner.txt",
                                DIR .. "/status.json"

local function read_text(path)
  local f = F:OpenFile(path, 1)  -- 1 = read (FILE_MODE_READ is nil in the sandbox)
  if not f then return nil end
  local parts = {}
  local line = f:ReadLine()
  while line do
    parts[#parts + 1] = (line:gsub("\r?\n$", ""))
    line = f:ReadLine()
  end
  pcall(function() f:Close() end)
  return table.concat(parts)
end

local function write_text(path, text)
  local f = F:OpenFile(path, 2)  -- 2 = write
  if not f then error("can't write " .. path) end
  f:WriteLine(text)
  pcall(function() f:Close() end)
end

local function start()
  if not F or type(F.OpenFile) ~= "function" then
    return deliver({error = "This Resolve has no Fusion file access, so Connect can't work here. "
                          .. "Keep using the numbered CapForge scripts."})
  end
  if not (bmd and bmd.wait) then
    return deliver({error = "This Resolve has no bmd.wait, so Connect can't run. Keep using the numbered scripts."})
  end
  local token = tostring(os.time()) .. "-" .. tostring({}):gsub("[^%w]", ""):sub(-8)
  local ok, err = pcall(function()
    write_text(OWNER, token)
    if read_text(OWNER) ~= token then error("reading it back gave something else") end
    write_text(STATUS, json({state = "running", token = token, started = os.time(), version = CF.version,
                             build = CF.build}))
  end)
  if not ok then
    return deliver({error = "Connect couldn't use its folder " .. DIR .. ": " .. tostring(err)})
  end

  local last_id, ticks, quit = nil, 0, false
  while not quit do
    ticks = ticks + 1
    if CF.max_ticks and ticks > CF.max_ticks then break end
    -- someone ran Connect again: that loop owns the bridge now
    if ticks % 10 == 0 then
      local okr, o = pcall(read_text, OWNER)
      if okr and o and o ~= "" and o ~= token then break end
    end
    if bmd.fileexists(REQ) then
      local okr, raw = pcall(read_text, REQ)
      local id, body
      if okr and raw then id, body = raw:match("^(%S+) (.*)$") end
      if id and id ~= last_id then
        local okj, req = pcall(json_decode, body)
        if okj and type(req) == "table" then
          last_id = id
          -- a request left over from an earlier session is never run
          if (tonumber(req.t) or 0) >= os.time() - 60 then
            local res
            if req.action == "ping" then
              res = {action = "ping", token = token, build = CF.build}
            elseif req.action == "stop" then
              res, quit = {action = "stop"}, true
            else
              res = call_handler(req.action, req.data)
            end
            local okw, errw = pcall(write_text, RES, id .. " " .. json(res))
            if not okw then print("[CapForge] couldn't write the reply: " .. tostring(errw)) end
          end
        end
      end
    end
    bmd.wait(0.15)
  end
  pcall(function()
    if read_text(OWNER) == token then
      write_text(STATUS, json({state = "stopped", token = token, stopped = os.time()}))
    end
  end)
end

start()
