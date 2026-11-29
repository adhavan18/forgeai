"""loading a document folder: pdf / md / txt / docx / csv -> documents -> heading-aware chunks."""
from __future__ import annotations

import csv
import hashlib
import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Any

from .textutil import slug

HEADING = re.compile(
    r"^(?:#{1,4}\s+.+|(?:section|chapter|article|part|annex|appendix)\s+[\w.]+.*|\d+(?:\.\d+){0,3}\.?\s+[A-Z][^.!?]{2,90}|[A-Z][A-Z0-9 &/,()'-]{3,70})$",
    re.I,
)


@dataclass
class Document:
    name: str
    kind: str                         # pdf | text | csv | docx
    text: str
    sections: list[tuple[str, str]] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    rows: list[dict[str, str]] = field(default_factory=list)
    sha: str = ""

    @property
    def words(self) -> int:
        return len(self.text.split())


@dataclass
class Chunk:
    id: str
    doc: str
    section: str
    text: str

    def header_text(self) -> str:
        # the doc + section header is indexed with the body, cheap trick that helps retrieval a lot
        return f"[{self.doc} > {self.section}]\n{self.text}"


def _read_pdf(p: Path) -> str:
    from pypdf import PdfReader
    pages = []
    for page in PdfReader(str(p)).pages:
        t = page.extract_text() or ""
        pages.append(t)
    text = "\n".join(pages)
    text = re.sub(r"-\n(\w)", r"\1", text)          # de-hyphenate line breaks
    return text


def _read_docx(p: Path) -> str:
    with zipfile.ZipFile(p) as z:
        xml = z.read("word/document.xml").decode("utf8", "ignore")
    xml = re.sub(r"</w:p>", "\n", xml)
    return re.sub(r"<[^>]+>", "", xml)


def _is_heading(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 100 or len(s.split()) > 14:
        return False
    if s.endswith((".", ",", ";", ":")) and not re.match(r"^\d+(\.\d+)*\.?\s", s):
        return False
    return bool(HEADING.match(s))


def split_sections(text: str, default: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, list[str]]] = [(default, [])]
    for line in text.splitlines():
        if _is_heading(line):
            sections.append((line.strip().lstrip("#").strip(), []))
        else:
            sections[-1][1].append(line)
    out = []
    for title, lines in sections:
        body = re.sub(r"[ \t]+", " ", "\n".join(lines)).strip()
        if body:
            out.append((title, body))
        elif out:      # empty heading -> fold title into the next section by keeping parent title
            continue
    return out or [(default, text.strip())]


def load_folder(folder: Path) -> list[Document]:
    docs = []
    for p in sorted(Path(folder).rglob("*")):
        if not p.is_file() or p.name.startswith("."):
            continue
        ext = p.suffix.lower()
        raw = p.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()[:12]
        if ext == ".pdf":
            text, kind = _read_pdf(p), "pdf"
        elif ext in (".md", ".txt"):
            text, kind = raw.decode("utf8", "ignore"), "text"
        elif ext == ".docx":
            text, kind = _read_docx(p), "docx"
        elif ext in (".html", ".htm"):
            t = re.sub(r"(?is)<(script|style).*?</\1>", "", raw.decode("utf8", "ignore"))
            t = re.sub(r"(?i)</(p|div|h[1-6]|li|tr|br)\s*>|<br\s*/?>", "\n", t)
            t = re.sub(r"(?i)<h[1-6][^>]*>", "\n", t)
            import html as _html
            text, kind = _html.unescape(re.sub(r"<[^>]+>", "", t)), "text"
        elif ext == ".csv":
            text_raw = raw.decode("utf-8-sig", "ignore")
            try:
                dialect = csv.Sniffer().sniff(text_raw[:4000], delimiters=",;\t|")
            except csv.Error:
                dialect = csv.excel
            rows = [{(k or "").strip(): (v or "").strip() for k, v in r.items()}
                    for r in csv.DictReader(io.StringIO(text_raw), dialect=dialect)]
            cols = list(rows[0].keys()) if rows else []
            text = "\n".join("; ".join(f"{k}: {v}" for k, v in r.items()) for r in rows)
            docs.append(Document(p.name, "csv", text, [], cols, rows, sha))
            continue
        elif ext in (".xlsx", ".xlsm"):
            # every sheet becomes its own table, named file#sheet, so csv_lookup can query it
            try:
                import openpyxl
                wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
            except Exception as e:
                print(f"[docs] skipping {p.name}: {e}")
                continue
            for ws in wb.worksheets:
                vals = [[("" if v is None else str(v)).strip() for v in row] for row in ws.iter_rows(values_only=True)]
                vals = [r for r in vals if any(r)]
                if len(vals) < 2:
                    continue
                cols = [c or f"col{i + 1}" for i, c in enumerate(vals[0])]
                rows = [dict(zip(cols, r)) for r in vals[1:]]
                text = "\n".join("; ".join(f"{k}: {v}" for k, v in r.items()) for r in rows)
                docs.append(Document(f"{p.name}#{ws.title}", "csv", text, [], cols, rows, sha))
            continue
        else:
            continue
        docs.append(Document(p.name, kind, text, split_sections(text, p.stem), sha=sha))
    return docs


def chunk_documents(docs: list[Document], chunk_size: int = 220, overlap: int = 40) -> list[Chunk]:
    chunks: list[Chunk] = []
    for d in docs:
        base = slug(Path(d.name).stem, 30)
        i = 0
        if d.kind == "csv":
            chunks.append(Chunk(f"{base}#schema", d.name, "schema",
                                f"Table {d.name} with {len(d.rows)} rows. Columns: {', '.join(d.columns)}."))
            group = 1 if len(d.rows) <= 400 else 5
            for j in range(0, len(d.rows), group):
                body = "\n".join("; ".join(f"{k}: {v}" for k, v in r.items()) for r in d.rows[j:j + group])
                chunks.append(Chunk(f"{base}#r{j:04d}", d.name, "row", body))
            continue
        for title, body in d.sections:
            words = body.split()
            step = max(1, chunk_size - overlap)
            for s in range(0, max(1, len(words)), step):
                piece = " ".join(words[s:s + chunk_size])
                if len(piece.split()) < 12 and s > 0:
                    continue
                chunks.append(Chunk(f"{base}#{i:03d}", d.name, title, piece))
                i += 1
                if s + chunk_size >= len(words):
                    break
    return chunks


def inventory(docs: list[Document]) -> dict[str, Any]:
    """deterministic facts about the corpus. feeds intake (what's in here?) and the retrieval
    heuristics (how big are sections?)."""
    sec_words = [len(b.split()) for d in docs for _, b in d.sections]
    return {
        "documents": [
            {"name": d.name, "kind": d.kind, "words": d.words, "sha": d.sha,
             "headings": [t for t, _ in d.sections][:40],
             **({"columns": d.columns, "rows": len(d.rows),
                 "sample_rows": d.rows[:3]} if d.kind == "csv" else {})}
            for d in docs
        ],
        "total_words": sum(d.words for d in docs),
        "median_section_words": int(median(sec_words)) if sec_words else 0,
        "has_tabular": any(d.kind == "csv" for d in docs),
    }
