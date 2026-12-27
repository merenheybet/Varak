from ocrllm.ocr.nemotron import parse_blocks


def test_parse_blocks_keeps_order_type_and_line_breaks():
    raw = (
        "</s><s><x_0.1><y_0.05>Title<x_0.9><y_0.1><class_Title>"
        "<x_0.1><y_0.2>one\ntwo<x_0.9><y_0.4><class_Text></s>"
    )
    assert parse_blocks(raw) == [
        ([0.1, 0.05, 0.9, 0.1], "Title", "Title"),
        ([0.1, 0.2, 0.9, 0.4], "Text", "one\ntwo"),
    ]
