"""What the API accepts and returns. The OpenAPI contract is built from this."""

from typing import Literal

from pydantic import BaseModel, Field

Language = Literal["en", "de", "tr", "el", "ar", "ja", "auto"]
Helper = Literal["local", "server", "cloud"]
ExportFormat = Literal["docx", "txt", "md", "pdf"]
Status = Literal["queued", "running", "done", "failed", "cancelled"]
Point = tuple[float, float]


class PageInfo(BaseModel):
    number: int
    aspect: float = Field(description="Width divided by height")
    angle: float = Field(description="Degrees the page was turned to stand upright")
    status: Status
    error: str | None
    engine: str | None
    seconds: float | None


class Document(BaseModel):
    id: str
    name: str
    language: Language
    accurate: bool = Field(description="Read by the larger, slower model")
    prepare: bool = Field(description="Show progress until every page is read")
    reader: Helper = Field(description="Who reads the pages")
    created: float
    pages: list[PageInfo]


class Word(BaseModel):
    """Offsets count Unicode code points in the line's text."""

    start: int
    end: int
    polygon: list[Point] = Field(description="Corners as fractions of the page")
    doubt: int = Field(
        default=0,
        ge=0,
        le=3,
        description="How likely a misreading is: 0 not marked, 3 most likely",
    )


class Doubt(BaseModel):
    """A word that may have been misread."""

    page: int
    line: int
    word: int = Field(description="Position in the line's words")
    text: str


class Confirm(BaseModel):
    word: int = Field(ge=0, description="Position in the line's words")
    text: str = Field(description="The word, to notice conflicts")


Color = Literal["yellow", "orange", "red", "pink", "green", "blue", "purple"]


class Highlight(BaseModel):
    id: int
    start: int
    end: int
    color: Color
    note: str
    source: Literal["scan", "user"] = Field(description="Found on the scan, or added")


class HighlightInText(Highlight):
    page: int
    line: int
    text: str = Field(description="The whole line")


class Line(BaseModel):
    id: int
    text: str
    original: str
    polygon: list[Point]
    direction: Literal["ltr", "rtl", "vertical"]
    confidence: float | None
    edited: bool
    role: Literal["text", "page_number"]
    joins_next: bool = Field(description="Ends with a hyphen that splits a word")
    highlights: list[Highlight]
    keeps_hyphen: bool = Field(description="That hyphen is also part of the word")
    words: list[Word]


Kind = Literal[
    "title",
    "heading",
    "text",
    "caption",
    "footnote",
    "aside",
    "header",
    "footer",
    "number",
    "figure",
    "table",
]


class Part(BaseModel):
    """A piece of a line's text, counted in code points."""

    line: int
    start: int
    end: int


class TableCell(BaseModel):
    column: int
    span: int = Field(description="How many columns the cell covers")
    parts: list[Part]


class Table(BaseModel):
    columns: int
    heads: int = Field(description="How many rows at the top are headings")
    rows: list[list[TableCell]] = Field(description="Empty cells are left out")


class Section(BaseModel):
    block: int | None = Field(description="Tells the sections of a page apart")
    kind: Kind
    paragraphs: list[list[int]] = Field(description="Line ids, in reading order")
    table: Table | None


class SectionChange(BaseModel):
    kind: Kind


class Page(PageInfo):
    lines: list[Line]
    sections: list[Section] = Field(description="In reading order")


class LineText(BaseModel):
    text: str = Field(max_length=10_000)
    expected: str = Field(description="The text being replaced, to notice conflicts")


class Search(BaseModel):
    query: str = Field(min_length=1, max_length=500)


class Rest(BaseModel):
    """Where a match goes on in the next line, from its start."""

    line: int
    end: int
    text: str = Field(description="The whole line")


class Match(BaseModel):
    line: int
    page: int
    start: int
    end: int
    exact: bool = Field(description="False if it needs a closer look")
    edited: bool = Field(description="The user has already corrected this line")
    text: str = Field(description="The whole line")
    rest: Rest | None = None


class PlaceRest(BaseModel):
    line: int
    end: int
    found: str


class Place(BaseModel):
    line: int
    start: int
    end: int
    found: str = Field(description="The text at this place, to notice conflicts")
    rest: PlaceRest | None = None


class Replace(BaseModel):
    replacement: str = Field(max_length=500)
    places: list[Place] = Field(min_length=1, max_length=20_000)
    later: str | None = Field(
        default=None, description="Also replace this on pages that are read later"
    )


class Changed(BaseModel):
    change: int | None
    lines: int


class Step(BaseModel):
    label: str | None = Field(description="What was undone or redone, if anything")
    page: int | None = Field(default=None, description="Where the first change is")
    line: int | None = None


class Version(BaseModel):
    before: str
    after: str
    source: str
    label: str
    created: float
    undone: bool


class Anchor(BaseModel):
    """The text a comment is about."""

    line: int
    start: int
    end: int
    found: str = Field(min_length=1, description="The selected text")


class NewHighlight(BaseModel):
    anchor: Anchor
    color: Color
    note: str = Field(default="", max_length=5000)


class HighlightChange(BaseModel):
    color: Color | None = None
    note: str | None = Field(default=None, max_length=5000)


class HighlightAdded(BaseModel):
    id: int
    page: "Page"


class Ask(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    page: int = Field(description="The page the user is looking at")
    anchor: Anchor | None = None
    auto_apply: bool = False
    helper: Helper = "local"


class Proposal(BaseModel):
    replacement: str | None = Field(description="Null if this only shows matches")
    later: str | None = Field(
        default=None, description="Can also be replaced on pages that are read later"
    )
    matches: list[Match]


class Message(BaseModel):
    id: int
    role: Literal["user", "assistant"]
    text: str
    state: Literal[
        "none", "thinking", "found", "open", "applied", "rejected", "failed"
    ]
    line_id: int | None
    start: int | None
    end: int | None
    quote: str | None
    proposal: Proposal | None
    created: float


class Chosen(BaseModel):
    matches: list[int] = Field(min_length=1, description="Positions in the proposal")
    later: bool = False


class DocumentChange(BaseModel):
    prepare: bool


class ReadAgain(BaseModel):
    reader: Literal["fast", "accurate", "server", "cloud"] | None = Field(
        default=None, description="Who reads this page. None: as the whole document"
    )


class AssistantState(BaseModel):
    always_on: bool = Field(description="Can stay loaded without slowing things down")
    ready: bool


class ServerSettings(BaseModel):
    url: str
    model: str
    has_key: bool
    ready: bool


class Settings(BaseModel):
    """Helpers outside this computer. Keys are never returned."""

    server: ServerSettings
    cloud: ServerSettings


class ServerChange(BaseModel):
    url: str = Field(max_length=300)
    model: str = Field(default="", max_length=200)
    key: str | None = Field(default=None, description="Null keeps the saved key")


class TestResult(BaseModel):
    ok: bool
    message: str
    models: list[str] = []


class Backup(BaseModel):
    """A copy of all texts, corrections and notes, without the scans."""

    name: str
    created: float
    documents: int


class QueueState(BaseModel):
    paused: bool
    reason: str | None = Field(
        default=None, description="Why reading has paused by itself, if it has"
    )
    gentle: bool | None = Field(
        default=None, description="Rests after each page. Null leaves it as it is"
    )


class Viewed(BaseModel):
    document: str
    number: int


class Event(BaseModel):
    """One message on the event stream."""

    type: Literal["page", "document", "queue", "message", "writing", "doubts", "highlights"]
    document: str | None = None
    number: int | None = None
    status: Status | None = None
    seconds: float | None = None
    angle: float | None = Field(default=None, description="Set once a page is read")
    aspect: float | None = Field(default=None, description="Set once a page is read")
    message: int | None = None
    text: str | None = Field(default=None, description="The answer written so far")
