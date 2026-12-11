# 请求字段和参照关系

- `venue` 读取 city, seats，关联 无外部记录。示例请求 `{"ref": "hall-river", "city": "嘉禾", "seats": 420}`。
- `dictionary` 读取 surface, transposition, venue_key，关联 venues。示例请求 `{"ref": "alto-cn", "surface": "中音谱", "transposition": 0, "venue_key": "hall-river", "venues": "hall-river"}`。
- `rehearsal` 读取 day, section, request，关联 dictionaries。示例请求 `{"ref": "r-20261210", "day": "2026-12-10", "section": "alto", "request": "中音谱", "dictionaries": "alto-cn"}`。
- `request` 读取 performer, rehearsal_key, urgency，关联 rehearsals。示例请求 `{"ref": "take-001", "performer": "林笛", "rehearsal_key": "r-20261210", "urgency": 7, "rehearsals": "r-20261210"}`。
- `dispatch` 读取 request_key, locker, delivered，关联 requests。示例请求 `{"ref": "dispatch-001", "request_key": "take-001", "locker": "B-17", "delivered": true, "requests": "take-001"}`。
- `accompaniment` 读取 rehearsal_key, kind, a4_hz, fixed_tuning，关联 rehearsals。示例请求 `{"ref": "acc-piano", "rehearsal_key": "r-20261210", "kind": "piano", "a4_hz": 440, "fixed_tuning": true, "rehearsals": "r-20261210"}`。定音改不了的伴奏琴 A4 允许 400–480 赫兹。
- `tuning-sign` 读取 hall, rehearsal, stand, reference_note, date，输出 `sounding_note`、`tuning_hz`、`accompaniment`。参考音可写 `A4`、`440Hz` 或 `0.440kHz`，三者同义。示例请求 `{"hall": "hall-river", "rehearsal": "r-20261210", "stand": "S1", "reference_note": "0.440kHz", "date": "2026-12-10"}`。
- `inspect-tuning-sign` 读取 rehearsal, stand（可选 reference_note），示例请求 `{"rehearsal": "r-20261210", "stand": "S1"}`。`list-tuning-sign` 按 stand 分页列出本场各谱架的签。
