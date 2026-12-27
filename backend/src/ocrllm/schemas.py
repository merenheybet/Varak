"""What the API accepts and returns. The OpenAPI contract is built from this."""

from typing import Literal

from pydantic import BaseModel, Field

Language = Literal["en", "de", "tr", "el", "ar", "ja"]
Status = Literal["queued", "running", "done", "failed", "cancelled"]
Point = tuple[float, float]


class PageInfo(BaseModel):
    number: int
    aspect: float = Field(description="Width divided by height")
    status: Status
    error: str | None
    engine: str | None
    seconds: float | None


class Document(BaseModel):
    id: str
    name: str
    language: Language
    handwritten: bool
    created: float
    pages: list[PageInfo]


class Word(BaseModel):
    """Offsets count Unicode code points in the line's text."""

    start: int
    end: int
    polygon: list[Point] = Field(description="Corners as fractions of the page")


class Line(BaseModel):
    id: int
    text: str
    original: str
    polygon: list[Point]
    direction: Literal["ltr", "rtl", "vertical"]
    confidence: float | None
    edited: bool
    joins_next: bool = Field(description="Ends with a hyphen that splits a word")
    words: list[Word]


class Page(PageInfo):
    lines: list[Line]
    paragraphs: list[list[int]] = Field(description="Line ids, in reading order")


class LineText(BaseModel):
    text: str = Field(max_length=10_000)
    expected: str = Field(description="The text being replaced, to notice conflicts")


class Search(BaseModel):
    query: str = Field(min_length=1, max_length=500)


class Match(BaseModel):
    line: int
    page: int
    start: int
    end: int
    exact: bool = Field(description="False if it needs a closer look")
    edited: bool = Field(description="The user has already corrected this line")
    text: str = Field(description="The whole line")


class Place(BaseModel):
    line: int
    start: int
    end: int
    found: str = Field(description="The text at this place, to notice conflicts")


class Replace(BaseModel):
    replacement: str = Field(max_length=500)
    places: list[Place] = Field(min_length=1, max_length=20_000)


class Changed(BaseModel):
    change: int | None
    lines: int


class Step(BaseModel):
    label: str | None = Field(description="What was undone or redone, if anything")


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


class Ask(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    page: int = Field(description="The page the user is looking at")
    anchor: Anchor | None = None
    auto_apply: bool = False


class Proposal(BaseModel):
    replacement: str | None = Field(description="Null if this only shows matches")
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


class QueueState(BaseModel):
    paused: bool


class Viewed(BaseModel):
    document: str
    number: int


class Event(BaseModel):
    """One message on the event stream."""

    type: Literal["page", "document", "queue", "message"]
    document: str | None = None
    number: int | None = None
    status: Status | None = None
