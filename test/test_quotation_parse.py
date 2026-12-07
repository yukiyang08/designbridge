from designbridge.pricing.quotation import _parse_json_array


def test_salvages_broken_boxes_2d():
    # Gemini 實際回過的壞 JSON：boxes_2d 少一個 ]
    text = '''[
  {"name_zh": "鋼琴", "category": "other", "box_2d": [491, 74, 969, 308], "boxes_2d": [491, 74, 969, 308]},
  {"name_zh": "琴凳", "category": "chair", "box_2d": [698, 221, 915, 324], "boxes_2d": [[698, 221, 915, 324],
   "appearance_en": "dark wood piano bench"},
  {"name_zh": "邊桌", "category": "table", "box_2d": [640, 298, 773, 353], "boxes_2d": [[1, 2, 3, 4]]}
]'''
    items = _parse_json_array(text)
    assert [i["name_zh"] for i in items] == ["鋼琴", "琴凳", "邊桌"]
    assert items[1]["box_2d"] == [698, 221, 915, 324] and "boxes_2d" not in items[1]
    assert items[2]["boxes_2d"] == [[1, 2, 3, 4]]


def test_valid_json_unchanged():
    assert _parse_json_array('```json\n[{"name_zh": "床", "category": "bed"}]\n```') == [{"name_zh": "床", "category": "bed"}]
