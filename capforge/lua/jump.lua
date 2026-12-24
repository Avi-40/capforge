-- Move the playhead to a frame (used through "CapForge 0 - Connect" when you click a time in the list).
HANDLERS.jump = function()
  local p, err = get_project(); if not p then return report({error = err}) end
  local tl; tl, err = get_timeline(p); if not tl then return report({error = err}) end
  local frame = tonumber((CF.data or {}).frame)
  if not frame then return report({error = "No frame to jump to."}) end
  local ok = tl:SetCurrentTimecode(frames_to_tc(frame, fps_of(tl, p)))
  return report({action = "jump", ok = ok and true or false})
end
