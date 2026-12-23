from __future__ import annotations

from packages.chunking.base import Chunk, Piece, body_pieces, make_chunk
from packages.core.text import count_tokens, split_sentences, words
from packages.normalization.model import NormalizedDocument


# --------------------------------------------------------------------------- 1. fixed token
class FixedTokenChunker:
    """Baseline: N-word windows with overlap, blind to structure and page breaks."""

    name = "fixed"
    version = "1"

    def __init__(self, max_tokens: int = 220, overlap: int = 40):
        self.size = max(20, int(max_tokens / 1.3))
        self.overlap = min(int(overlap / 1.3), self.size // 2)

    def chunk(self, doc: NormalizedDocument) -> list[Chunk]:
        stream: list[tuple[str, Piece]] = []
        for p in body_pieces(doc):
            for w in words(p.text):
                stream.append((w, p))
        chunks: list[Chunk] = []
        step = self.size - self.overlap
        for i, start in enumerate(range(0, max(len(stream) - self.overlap, 1), step)):
            window = stream[start : start + self.size]
            if not window:
                break
            pieces = list({id(p): p for _, p in window}.values())
            chunks.append(
                make_chunk(
                    doc,
                    pieces,
                    chunker=self.name,
                    version=self.version,
                    ord_=i,
                    text=" ".join(w for w, _ in window),
                )
            )
        return chunks


# --------------------------------------------------------------------------- 2. recursive
class RecursiveChunker:
    """section -> paragraph -> sentence packing, bounded by page."""

    name = "recursive"
    version = "1"

    def __init__(self, max_tokens: int = 220):
        self.max = max_tokens

    def chunk(self, doc: NormalizedDocument) -> list[Chunk]:
        chunks: list[Chunk] = []
        buf: list[Piece] = []

        def flush():
            if buf:
                chunks.append(
                    make_chunk(doc, list(buf), chunker=self.name, version=self.version, ord_=len(chunks))
                )
                buf.clear()

        for p in body_pieces(doc):
            if buf and (p.el.section_path != buf[-1].el.section_path or p.page_no != buf[-1].page_no):
                flush()
            if count_tokens(p.text) > self.max:
                flush()
                for part in _split_sentences(p, self.max):
                    buf.append(part)
                    flush()
                continue
            if buf and count_tokens("\n".join(x.text for x in [*buf, p])) > self.max:
                flush()
            buf.append(p)
        flush()
        return chunks


def _split_sentences(p: Piece, max_tokens: int) -> list[Piece]:
    out: list[Piece] = []
    cur: list[str] = []
    offset = 0
    start = 0
    for s in split_sentences(p.text) or [p.text]:
        if cur and count_tokens(" ".join([*cur, s])) > max_tokens:
            text = " ".join(cur)
            out.append(
                Piece(el=p.el, page_no=p.page_no, text=text, char_start=start, char_end=start + len(text))
            )
            start = offset
            cur = []
        cur.append(s)
        offset += len(s) + 1
    if cur:
        text = " ".join(cur)
        out.append(Piece(el=p.el, page_no=p.page_no, text=text, char_start=start, char_end=start + len(text)))
    return out


# --------------------------------------------------------------------------- 3. structure-aware
class StructureAwareChunker:
    """Respects headings, lists, tables, figures and captions; adds a context header.

    * a heading starts a new chunk and is kept as its first line,
    * tables are standalone chunks (large tables split by row groups, header repeated),
    * figures are standalone chunks: caption + description/chart data + nearby text,
    * chunks never cross a page boundary (page-level citations stay exact),
    * a page that holds only headings (a cover or title page: "Strategic Plan 2016-2018 / Rick
      Scott, Governor") becomes one chunk of its headings instead of disappearing.
    """

    name = "structure"
    version = "3"

    def __init__(self, max_tokens: int = 220, context_header: bool = True):
        self.max = max_tokens
        self.ctx = context_header

    def chunk(self, doc: NormalizedDocument) -> list[Chunk]:
        chunks: list[Chunk] = []
        buf: list[Piece] = []
        pieces = body_pieces(doc)
        headings_only: dict[int, list[Piece]] = {}  # page -> headings that started no chunk

        def flush():
            if buf and any(p.el.type != "heading" for p in buf):
                chunks.append(
                    make_chunk(
                        doc,
                        list(buf),
                        chunker=self.name,
                        version=self.version,
                        ord_=len(chunks),
                        context_header=self.ctx,
                    )
                )
            elif buf:
                for p in buf:
                    if p not in headings_only.setdefault(p.page_no, []):
                        headings_only[p.page_no].append(p)
            buf.clear()

        for idx, p in enumerate(pieces):
            t = p.el.type
            if t == "caption" and p.el.payload.get("caption_of"):
                continue  # emitted together with its table/figure
            if t in ("table", "figure"):
                flush()
                for group in self._visual_pieces(p, pieces, idx):
                    chunks.append(
                        make_chunk(
                            doc,
                            group,
                            chunker=self.name,
                            version=self.version,
                            ord_=len(chunks),
                            context_header=self.ctx,
                            text="\n".join(g.text for g in group),
                        )
                    )
                continue
            if t == "heading" or (buf and p.page_no != buf[-1].page_no):
                flush()
            if count_tokens(p.text) > self.max:
                heading = [b for b in buf if b.el.type == "heading"]
                flush()
                for part in _split_sentences(p, self.max):
                    chunks.append(
                        make_chunk(
                            doc,
                            [*heading, part],
                            chunker=self.name,
                            version=self.version,
                            ord_=len(chunks),
                            context_header=self.ctx,
                        )
                    )
                continue
            if buf and count_tokens("\n".join(x.text for x in [*buf, p])) > self.max:
                keep = [b for b in buf if b.el.type == "heading"]
                flush()
                buf.extend(keep)
            buf.append(p)
        flush()
        covered = {pg for ch in chunks for pg in ch.locator.get("pages", [])}
        for page_no in sorted(set(headings_only) - covered):
            group = headings_only[page_no]
            if count_tokens("\n".join(p.text for p in group)) <= self.max:
                chunks.append(
                    make_chunk(
                        doc,
                        group,
                        chunker=self.name,
                        version=self.version,
                        ord_=len(chunks),
                        context_header=self.ctx,
                    )
                )
        return chunks

    def _visual_pieces(self, p: Piece, pieces: list[Piece], idx: int) -> list[list[Piece]]:
        el = p.el
        if el.type == "figure":
            # Figures carry little text; bind the nearest paragraph on the same page as context.
            near = [
                q
                for q in pieces[max(0, idx - 2) : idx + 3]
                if q is not p and q.page_no == p.page_no and q.el.type in ("paragraph", "list_item")
            ][:2]
            text = p.text or el.payload.get("caption") or "Figure"
            ctx = "\n".join(q.text for q in near)
            return [[Piece(el=el, page_no=p.page_no, text=f"{text}\n{ctx}".strip())]]
        headers = el.payload.get("headers", [])
        rows = el.payload.get("rows", [])
        title = el.payload.get("caption") or _lead_in(p, pieces, idx)
        if count_tokens(p.text) <= self.max * 1.5 or len(rows) < 4:
            if title and not el.payload.get("caption"):
                return [[Piece(el=el, page_no=p.page_no, text=f"{title}\n{p.text}")]]
            return [[p]]
        from packages.normalization.model import table_to_markdown

        groups, size = [], max(2, len(rows) // max(1, round(count_tokens(p.text) / self.max)))
        for start in range(0, len(rows), size):
            part = rows[start : start + size]
            text = table_to_markdown(headers, part, title)
            groups.append(
                [Piece(el=el, page_no=p.page_no, text=text, extra={"row_range": [start, start + len(part)]})]
            )
        return groups


def _lead_in(p: Piece, pieces: list[Piece], idx: int, gap: float = 0.12, max_chars: int = 300) -> str:
    """Text printed just above a table without a "Table N:" caption: in financial filings this is
    where the statement name and the column years are ("Consolidated Statements of Cash Flows /
    Year Ended December 31, 2022 ..."), while the detected table starts at its first data row.
    Without it, a table chunk does not say which statement or year it is."""
    if not p.el.bbox:
        return ""
    top = p.el.bbox[1]
    near: list[str] = []
    for q in reversed(pieces[max(0, idx - 8) : idx]):
        if q.page_no != p.page_no or not q.el.bbox or q.el.type in ("table", "figure"):
            break
        # the last header line often overlaps the detected table top slightly; column labels sit
        # side by side, so a small negative gap is allowed
        if not -0.05 <= top - q.el.bbox[3] <= gap:
            break
        near.insert(0, q.text.strip())
        top = min(top, q.el.bbox[1])
    return " ".join(" ".join(near).split())[-max_chars:]


# --------------------------------------------------------------------------- 4. parent-child
class ParentChildChunker:
    """Small child chunks for precise retrieval, larger parent (section) for generation context."""

    name = "parent_child"
    version = "2"

    def __init__(self, max_tokens: int = 220):
        self.parent = StructureAwareChunker(max_tokens=max_tokens * 3)
        self.child_max = max(60, max_tokens // 2)

    def chunk(self, doc: NormalizedDocument) -> list[Chunk]:
        out: list[Chunk] = []
        by_id = {el.element_id: (page.page_no, el) for page, el in doc.iter_elements()}
        for parent in self.parent.chunk(doc):
            parent = parent.model_copy(update={"kind": "parent", "ord": len(out)})
            out.append(parent)
            if (
                parent.locator.get("element_type") in ("table", "figure")
                or parent.token_count <= self.child_max
            ):
                child = make_chunk(
                    doc,
                    [
                        Piece(
                            el=by_id[parent.element_ids[-1]][1],
                            page_no=parent.locator["page"],
                            text=parent.text,
                        )
                    ],
                    chunker=self.name,
                    version=self.version,
                    ord_=len(out),
                    kind="child",
                    parent_id=parent.id,
                    context_header=True,
                )
                child.locator.update(
                    {
                        k: v
                        for k, v in parent.locator.items()
                        if k in ("table_id", "figure_id", "bbox", "element_type", "row_range")
                    }
                )
                out.append(child)
                continue
            pieces = [
                Piece(el=by_id[eid][1], page_no=by_id[eid][0], text=by_id[eid][1].text or "")
                for eid in parent.element_ids
                if eid in by_id and by_id[eid][1].type != "heading"
            ]
            for group in _pack(pieces, self.child_max):
                out.append(
                    make_chunk(
                        doc,
                        group,
                        chunker=self.name,
                        version=self.version,
                        ord_=len(out),
                        kind="child",
                        parent_id=parent.id,
                        context_header=True,
                    )
                )
        return out


def _pack(pieces: list[Piece], max_tokens: int) -> list[list[Piece]]:
    groups: list[list[Piece]] = []
    cur: list[Piece] = []
    for p in pieces:
        parts = _split_sentences(p, max_tokens) if count_tokens(p.text) > max_tokens else [p]
        for part in parts:
            if cur and count_tokens("\n".join(x.text for x in [*cur, part])) > max_tokens:
                groups.append(cur)
                cur = []
            cur.append(part)
    if cur:
        groups.append(cur)
    return groups


def get_chunker(name: str, max_tokens: int = 220, overlap: int = 40):
    return {
        "fixed": lambda: FixedTokenChunker(max_tokens, overlap),
        "recursive": lambda: RecursiveChunker(max_tokens),
        "structure": lambda: StructureAwareChunker(max_tokens),
        "parent_child": lambda: ParentChildChunker(max_tokens),
    }[name]()
