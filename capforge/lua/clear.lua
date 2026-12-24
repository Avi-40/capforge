-- CapForge 3 - Remove Captions: deletes everything on the "CapForge Captions" track.
HANDLERS.clear = function()
  local p, err = get_project(); if not p then return report({error = err}) end
  local tl; tl, err = get_timeline(p); if not tl then return report({error = err}) end
  local track = find_track(tl)
  local n = 0
  if track > 0 then
    local items = list(tl:GetItemListInTrack("video", track))
    n = #items
    if n > 0 then tl:DeleteClips(items, false) end
  end
  return report({action = "clear", deleted = n, timeline_id = tl:GetUniqueId()})
end
