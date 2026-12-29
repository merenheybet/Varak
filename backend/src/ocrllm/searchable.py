"""Adds the corrected text to the scans as an invisible layer, so that a PDF viewer can
search and copy it."""

import io
import math
import re
import struct
from collections.abc import Callable, Iterable
from pathlib import Path

from pypdf import (
    ObjectDeletionFlag,
    PageObject,
    PdfReader,
    PdfWriter,
    Transformation,
)
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
    TextStringObject,
)

from ocrllm.ocr.images import load_page
from ocrllm.ocr.scripts import script_of
from ocrllm.ocr.straight import turn

# All letters are equally wide. Each word is stretched to its place on the scan.
_LETTER = 500
_PICTURE_DPI = 200


def _box_font() -> bytes:
    """A TrueType font with two glyphs: nothing, for spaces, and a plain box.

    The text is invisible, but Apple's PDF viewer needs the font all the same. Without
    one it finds no text, and without shapes it takes every word for a line.
    """
    up, down = 800, -200
    head = struct.pack(
        ">4I2H2Q4h2H3h", 0x10000, 0x10000, 0, 0x5F0F3CF5, 0, 1000, 0, 0,
        0, down, _LETTER, up, 0, 8, 2, 0, 0,
    )  # fmt: skip
    # One outline of four points, all on the curve, as steps from point to point.
    box = struct.pack(">5h2H", 1, 0, 0, _LETTER, 700, 3, 0) + bytes([1] * 4)
    box += struct.pack(">8h", 0, 0, _LETTER, 0, 0, 700, 0, -700)
    tables = {
        b"cmap": struct.pack(">2H2HI", 0, 1, 1, 0, 12)
        + struct.pack(">3H", 6, 12, 0)
        + struct.pack(">3H", 0, 1, 0),
        b"glyf": box,
        b"head": head,
        b"hhea": struct.pack(
            ">I3hH11hH", 0x10000, up, down, 0, _LETTER, *[0] * 3, 1, *[0] * 7, 2
        ),
        b"hmtx": struct.pack(">HhHh", _LETTER, 0, _LETTER, 0),
        b"loca": struct.pack(">3H", 0, 0, len(box) // 2),
        b"maxp": struct.pack(">I14H", 0x10000, 2, 4, 1, 0, 0, 2, *[0] * 8),
    }

    def checksum(data: bytes) -> int:
        padded = data + b"\0" * (-len(data) % 4)
        return sum(struct.unpack(f">{len(padded) // 4}I", padded)) & 0xFFFFFFFF

    start = 12 + 16 * len(tables)
    entries, body = b"", b""
    for name, data in tables.items():
        place = start + len(body)
        entries += name + struct.pack(">3I", checksum(data), place, len(data))
        body += data + b"\0" * (-len(data) % 4)
    return struct.pack(">I4H", 0x10000, len(tables), 64, 2, 48) + entries + body


class Letters:
    """An invisible font that only knows which letter each code stands for."""

    def __init__(self, writer: PdfWriter):
        self._writer = writer
        # Code 0 stands for a missing letter in every font.
        self._codes: dict[str, int] = {}
        self.font = writer._add_object(DictionaryObject())

    def code(self, char: str) -> int:
        return self._codes.setdefault(char, len(self._codes) + 1)

    def _stream(self, data: bytes, **more: int):
        stream = DecodedStreamObject()
        stream.set_data(data)
        stream = stream.flate_encode()
        for name, value in more.items():
            stream[NameObject(f"/{name}")] = NumberObject(value)
        return self._writer._add_object(stream)

    def finish(self) -> None:
        """Describes the font, once all letters are known."""
        file = _box_font()
        name = NameObject("/OCRLLM+Boxes")
        detail = _entries(
            Type=NameObject("/FontDescriptor"),
            FontName=name,
            Flags=NumberObject(5),
            FontBBox=_numbers(0, -200, _LETTER, 800),
            ItalicAngle=NumberObject(0),
            Ascent=NumberObject(800),
            Descent=NumberObject(-200),
            CapHeight=NumberObject(800),
            StemV=NumberObject(80),
            FontFile2=self._stream(file, Length1=len(file)),
        )
        system = _entries(
            Registry=TextStringObject("Adobe"),
            Ordering=TextStringObject("Identity"),
            Supplement=NumberObject(0),
        )
        glyphs = b"\0\0" + b"".join(
            struct.pack(">H", not char.isspace()) for char in self._codes
        )
        shapes = _entries(
            Type=NameObject("/Font"),
            Subtype=NameObject("/CIDFontType2"),
            BaseFont=name,
            CIDSystemInfo=system,
            FontDescriptor=self._writer._add_object(detail),
            DW=NumberObject(_LETTER),
            CIDToGIDMap=self._stream(glyphs),
        )
        self.font.get_object().update(
            _entries(
                Type=NameObject("/Font"),
                Subtype=NameObject("/Type0"),
                BaseFont=name,
                Encoding=NameObject("/Identity-H"),
                DescendantFonts=ArrayObject([self._writer._add_object(shapes)]),
                ToUnicode=self._stream(_meanings(self._codes).encode()),
            )
        )


def _entries(**values) -> DictionaryObject:
    return DictionaryObject({NameObject(f"/{k}"): v for k, v in values.items()})


def _numbers(*values: float) -> ArrayObject:
    return ArrayObject([FloatObject(value) for value in values])


def _meanings(codes: dict[str, int]) -> str:
    rows = [
        f"<{code:04x}> <{char.encode('utf-16-be').hex()}>" for char, code in codes.items()
    ]
    blocks = [rows[i : i + 100] for i in range(0, len(rows), 100)]
    body = "\n".join(
        f"{len(block)} beginbfchar\n" + "\n".join(block) + "\nendbfchar"
        for block in blocks
    )
    return (
        "/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
        "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
        "1 begincodespacerange\n<0000> <ffff>\nendcodespacerange\n"
        f"{body}\nendcmap\nCMapName currentdict /CMap defineresource pop\nend\nend"
    )


def _runs(line: dict) -> list[tuple[str, list]]:
    """Pieces of text with their corners, from left to right on the page."""
    if line["direction"] == "vertical" or script_of(line["text"]) == "japanese":
        return [("".join(line["text"].split()), line["polygon"])]
    runs = [
        (line["text"][word["start"] : word["end"]], word["polygon"])
        for word in line["words"]
    ]
    if line["direction"] == "rtl":
        # PDF viewers expect letters in the order in which they stand on the page, and
        # turn right-to-left words around themselves.
        return [(_seen(text), polygon) for text, polygon in reversed(runs)]
    return runs


def _seen(word: str) -> str:
    """The letters of a word from left to right, in a right-to-left line."""
    # Numbers and Latin words run from left to right there too.
    parts = re.findall(r"[0-9A-Za-z\u0660-\u0669\u00c0-\u024f]+|.", word)
    mirrored = str.maketrans("()[]{}«»<>", ")(][}{»«><")
    return "".join(
        part if len(part) > 1 or part.isalnum() else part.translate(mirrored)
        for part in reversed(parts)
    )


def _layer(lines: list[dict], letters: Letters, width: float, height: float) -> str:
    """Drawing commands for the text of one page."""
    commands = ["q", "BT", "3 Tr"]

    def show(text: str, room: float, size: float) -> None:
        """Writes text so that it fills the room, and moves on by as much."""
        stretch = 100 * room / (len(text) * size * _LETTER / 1000)
        codes = "".join(f"{letters.code(char):04x}" for char in text)
        commands.append(f"{stretch:.2f} Tz <{codes}> Tj")

    for line in lines:
        top_left, top_right, bottom_right, bottom_left = [
            (x * width, (1 - y) * height) for x, y in line["polygon"]
        ]
        if line["direction"] == "vertical":
            # The line runs down, as if the page had been turned.
            start, end, side = top_left, bottom_left, top_right
        else:
            start, end, side = bottom_left, bottom_right, top_left
        length, size = math.dist(start, end), math.dist(start, side)
        if length < 0.5 or size < 0.5:
            continue
        along = ((end[0] - start[0]) / length, (end[1] - start[1]) / length)
        up = (-along[1], along[0])
        # Letters stand a little above the lower edge of the box.
        x, y = (start[i] + 0.2 * size * up[i] for i in (0, 1))
        commands.append(
            f"/OCR {size:.2f} Tf {along[0]:.4f} {along[1]:.4f}"
            f" {up[0]:.4f} {up[1]:.4f} {x:.2f} {y:.2f} Tm"
        )

        def place(corner: list[float]) -> float:
            """How far along the line a corner is."""
            point = corner[0] * width, (1 - corner[1]) * height
            return sum((point[i] - start[i]) * along[i] for i in (0, 1))

        # One run for the whole line, or viewers take each word for a line.
        now, least = 0.0, 0.1 * size
        for index, (text, polygon) in enumerate(_runs(line)):
            if not text:
                continue
            if line["direction"] == "vertical":
                begin, stop = 0.0, length
            else:
                begin, stop = place(polygon[3]), place(polygon[2])
            if index:
                gap = max(begin - now, least)
                show(" ", gap, size)
                now += gap
            elif begin > least:
                commands.append(f"{begin:.2f} 0 Td")
                now = begin
            room = max(stop - now, least * len(text))
            show(text, room, size)
            now += room
    return "\n".join([*commands, "ET", "Q"])


def _state_of(page: PageObject) -> str:
    """Whether the page has "no" text, an old "hidden" layer, or "visible" text."""
    if not (page.extract_text() or "").strip():
        return "no"
    contents = page.get_contents()
    # An empty check of contents would not do, as pypdf's streams count as empty.
    data = b"" if contents is None else contents.get_data()
    hidden = re.search(rb"(?<![\d.])3\s+Tr\b", data)
    return "hidden" if hidden else "visible"


def _upright(writer: PdfWriter, page: PageObject, angle: float) -> PageObject:
    """The page as the app shows it. The scan itself stays as it is."""
    box = page.cropbox
    if not angle and not page.rotation and not box.left and not box.bottom:
        return page
    page.transfer_rotation_to_content()
    box = page.cropbox
    wide, high = float(box.width), float(box.height)
    if round(angle / 90) % 2:
        now = high, wide
    else:
        now = wide, high
    rest = math.radians(angle - 90 * round(angle / 90))
    width = now[0] * abs(math.cos(rest)) + now[1] * abs(math.sin(rest))
    height = now[0] * abs(math.sin(rest)) + now[1] * abs(math.cos(rest))
    result = writer.add_blank_page(width, height)
    middle = float(box.left) + wide / 2, float(box.bottom) + high / 2
    move = (
        Transformation()
        .translate(-middle[0], -middle[1])
        .rotate(angle)
        .translate(width / 2, height / 2)
    )
    result.merge_transformed_page(page, move)
    return result


def _picture(file: Path, number: int, angle: float) -> PageObject:
    data = io.BytesIO()
    image = turn(load_page(file, number), angle)
    image.save(data, "PDF", resolution=_PICTURE_DPI, quality=85)
    return PdfReader(data).pages[0]


_COLOURS = {
    "yellow": (1.0, 0.92, 0.35),
    "orange": (1.0, 0.75, 0.4),
    "red": (1.0, 0.5, 0.45),
    "pink": (1.0, 0.6, 0.8),
    "green": (0.6, 0.9, 0.4),
    "blue": (0.5, 0.8, 1.0),
    "purple": (0.78, 0.65, 0.95),
}


def _add_highlights(writer: PdfWriter, page: PageObject, lines: list[dict]) -> None:
    """Adds the user's highlights. Those of the scan can be seen on it already."""
    width, height = float(page.mediabox.width), float(page.mediabox.height)
    marks = page.get("/Annots")
    marks = ArrayObject(marks.get_object()) if marks else ArrayObject()
    for line in lines:
        for item in line.get("highlights", ()):
            boxes = [
                word["polygon"]
                for word in line["words"]
                if word["start"] < item["end"] and item["start"] < word["end"]
            ]
            if item["source"] != "user" or not boxes:
                continue
            xs = [x * width for box in boxes for x, _ in box]
            ys = [(1 - y) * height for box in boxes for _, y in box]
            left, right, low, high = min(xs), max(xs), min(ys), max(ys)
            mark = _entries(
                Type=NameObject("/Annot"),
                Subtype=NameObject("/Highlight"),
                Rect=_numbers(left, low, right, high),
                # Viewers expect the upper corners first, whatever the standard says.
                QuadPoints=_numbers(left, high, right, high, left, low, right, low),
                C=_numbers(*_COLOURS[item["color"]]),
                F=NumberObject(4),
                Contents=TextStringObject(item["note"]),
            )
            marks.append(writer._add_object(mark))
    if marks:
        page[NameObject("/Annots")] = marks


def searchable(
    file: Path, pages: Iterable[dict], lines_of: Callable, marks: bool = True
) -> bytes:
    """pages need number and angle. lines_of(number) gives the lines, or nothing.

    Pages that already show real text are searchable, so they stay as they are.
    """
    writer = PdfWriter()
    letters = Letters(writer)
    is_pdf = file.suffix.lower() == ".pdf"
    source = PdfReader(file) if is_pdf else None
    for info in pages:
        number, angle = info["number"], info["angle"]
        found = source.pages[number - 1] if source else _picture(file, number, angle)
        state = _state_of(found) if source else "no"
        lines = lines_of(number)
        page = writer.add_page(found)
        if not lines:
            continue
        if state == "visible":
            if marks and not angle:
                _add_highlights(writer, page, lines)
            continue
        if state == "hidden":
            # The layer of another program would be found as well, with its mistakes.
            writer.remove_objects_from_page(page, ObjectDeletionFlag.TEXT)
        shown = _upright(writer, page, angle if source else 0)
        if shown is not page:
            del writer.pages[len(writer.pages) - 2]
        width, height = float(shown.mediabox.width), float(shown.mediabox.height)
        commands = _layer(lines, letters, width, height)
        content = DecodedStreamObject()
        content.set_data(commands.encode())
        layer = PageObject.create_blank_page(writer, width, height)
        layer[NameObject("/Contents")] = writer._add_object(content)
        layer[NameObject("/Resources")] = _entries(Font=_entries(OCR=letters.font))
        shown.merge_page(layer)
        shown.compress_content_streams()
        if marks:
            _add_highlights(writer, shown, lines)
    letters.finish()
    data = io.BytesIO()
    writer.write(data)
    return data.getvalue()
