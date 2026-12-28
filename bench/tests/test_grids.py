from ocrbench import grids


def test_neighbours_that_got_lost_lower_the_score():
    pieces = [
        ["Year", [0.1, 0.1, 0.2, 0.12]],
        ["1", [0.3, 0.1, 0.4, 0.12]],
        ["1900", [0.1, 0.2, 0.2, 0.22]],
        ["2", [0.3, 0.2, 0.4, 0.22]],
    ]
    true = grids.true_pairs(pieces, (0, 0, 1, 1))
    assert true == {
        ("right", "year", "1"),
        ("right", "1900", "2"),
        ("below", "year", "1900"),
        ("below", "1", "2"),
    }
    lines = {i: {"text": text} for i, (text, _) in enumerate(pieces)}

    def cell(line, column):
        part = {"line": line, "start": 0, "end": 9}
        return {"column": column, "span": 1, "parts": [part]}

    table = {"rows": [[cell(0, 0), cell(1, 1)], [cell(2, 0), cell(3, 1)]]}
    assert grids.score(grids.found_pairs(table, lines), true) == (1, 1)
    table["rows"][1][1]["column"] = 2
    right, found = grids.score(grids.found_pairs(table, lines), true)
    assert right == 1 and found == 0.75
