"""Step 1: extract text from the 4 PDFs, remove contents pages, and cut it into page-tagged chunks.

- UR Error Codes Directory: one chunk per error code (e.g. C157A2), so meaning, cause and fix stay together.
- Other manuals, CHUNK_MODE = "section" (default): one chunk per numbered section (e.g. "5.4.6. Replacement of
  Teach Pendant Cable"), across page breaks. Long sections are split at line breaks into pieces of at most
  SECTION_MAX characters (SECTION_OVERLAP overlap); each piece starts with "[Section: ...]" so it keeps its context.
  Repeated page headers/footers are removed first.
- CHUNK_MODE = "fixed": fixed-size chunks (CHUNK_SIZE characters, CHUNK_OVERLAP overlap) inside each page.

Run:  python src/extract.py
Output: data/processed/chunks.jsonl  (one JSON object per line: id, doc, page, text)
"""
import json
import re
import time

import pymupdf

import config

HEADING = re.compile(r"^\d+\.\d+\.\s+(C\d+)\b")   # e.g. "1.76. C157 Collision detected by joint"
SUBCODE = re.compile(r"^(C\d+A\d+)\b")             # e.g. "C157A2 Detected by the Elbow joint."
BOILERPLATE = re.compile(
    r"(Copyright ©.*?reserved\.|Error Codes Directory|All Robots|"
    r"If you unable to resolve the issue, log in to http://myUR\.universal-robots\.com and create a new case\.)"
)


def page_lines(page):
    return [l.strip() for l in page.get_text().splitlines() if l.strip()]


def is_contents_page(lines):
    """A contents page is mostly pairs of 'numbered heading' + 'page number'."""
    if len(lines) < 8:
        return False
    pairs = sum(
        1 for a, b in zip(lines, lines[1:])
        if re.match(r"^\d+(\.\d+)*\.?\s+\S", a) and re.fullmatch(r"\d{1,3}", b)
    )
    return pairs >= 4 and (2 * pairs) / len(lines) > 0.5


def clean(text):
    return " ".join(BOILERPLATE.sub(" ", text).split())


SECTION = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){1,3})\.?\s+([A-Z][A-Za-z0-9 ,/()&'\-]{2,70})$")


def chunk_fixed(doc_name, page_no, text, section=""):
    """Fixed-size chunks. With SECTION_TITLES the section path is put in front of every chunk
    ("contextual chunk header"), so words like 'Backdrive' or 'Software Safety Modes' are searchable."""
    out, step = [], config.CHUNK_SIZE - config.CHUNK_OVERLAP
    prefix = f"[Section: {section}] " if (section and config.SECTION_TITLES) else ""
    for start in range(0, max(len(text), 1), step):
        piece = text[start:start + config.CHUNK_SIZE]
        if len(piece) > 50:
            out.append({"doc": doc_name, "page": page_no, "pages": [page_no], "section": section,
                        "text": prefix + piece})
        if start + config.CHUNK_SIZE >= len(text):
            break
    return out


def section_path(path):
    """Keep the two deepest levels, e.g. '6.2. Software Updates > 6.2.1. Update Procedure'."""
    return " > ".join(path[k] for k in sorted(path)[-2:])


def chunk_error_codes(pdf, doc_name):
    """Walk all lines in order; start a new chunk at every error-code heading or sub-code."""
    chunks, cur, parent = [], None, ""

    def close():
        if cur and cur["kind"] == "head" and len(cur["lines"]) == 1:
            return                                   # title only (its sub-codes carry the content): skip
        if cur and len(clean(" ".join(cur["lines"]))) > 20:
            text = clean(" ".join(cur["lines"]))
            if cur["kind"] == "sub" and parent:
                text = f"{parent} | {text}"        # keep the parent title, e.g. "C157 Collision detected by joint"
            chunks.append({"doc": doc_name, "page": cur["pages"][0],
                           "pages": sorted(set(cur["pages"])), "code": cur["code"], "text": text})

    for page_no, page in enumerate(pdf, start=1):
        lines = page_lines(page)
        if is_contents_page(lines):
            continue
        for line in lines:
            h, s = HEADING.match(line), SUBCODE.match(line)
            if h or s:
                close()
                if h:
                    parent = line.split(" ", 1)[1]      # drop the "1.76." number
                cur = {"kind": "sub" if s else "head", "code": (s or h).group(1),
                       "pages": [page_no], "lines": [line if s else parent]}
            elif cur:
                cur["lines"].append(line)
                if page_no not in cur["pages"]:
                    cur["pages"].append(page_no)
    close()
    return chunks


def find_boilerplate(pdf):
    """Short lines that repeat on many pages (running headers/footers like 'UR5e 53 User Manual')."""
    from collections import Counter
    count, n = Counter(), 0
    for page in pdf:
        n += 1
        for l in set(page_lines(page)):
            key = re.sub(r"\d+", "#", l)
            if len(l) < 60:
                count[key] += 1
    return {k for k, v in count.items() if v >= max(5, 0.2 * n)}


def chunk_sections(pdf, doc_name):
    """One chunk per section, across pages. Returns chunks with 'pages' = the pages its text really comes from."""
    boiler = find_boilerplate(pdf)
    sections, cur, path, skipped = [], {"section": "", "lines": []}, {}, 0
    for page_no, page in enumerate(pdf, start=1):
        lines = page_lines(page)
        if is_contents_page(lines):
            skipped += 1
            continue
        lines = [l for l in lines if re.sub(r"\d+", "#", l) not in boiler and not re.fullmatch(r"\d{1,3}", l)]
        for line, nxt in zip(lines, lines[1:] + [""]):
            m = SECTION.match(line)
            if m and not re.fullmatch(r"\d{1,3}", nxt):
                sections.append(cur)
                level = m.group(1).count(".") + 1
                path = {k: v for k, v in path.items() if k < level}
                path[level] = line
                cur = {"section": section_path(path), "lines": []}
            cur["lines"].append((page_no, line))
    sections.append(cur)

    # merge very short sections (bare headings) into the next one
    merged, carry = [], []
    for sec in sections:
        lines = carry + sec["lines"]
        if sum(len(l) for _, l in lines) < config.SECTION_MIN:
            carry = lines
            continue
        merged.append({"section": sec["section"], "lines": lines})
        carry = []
    if carry and merged:
        merged[-1]["lines"] += carry

    chunks = []
    for sec in merged:
        prefix = f"[Section: {sec['section']}] " if sec["section"] else ""
        piece, size, i = [], 0, 0
        lines = sec["lines"]
        while i < len(lines):
            pg, l = lines[i]
            if piece and size + len(l) > config.SECTION_MAX:
                chunks.append(make_piece(doc_name, sec["section"], prefix, piece))
                back, ov = [], 0                     # overlap: repeat the last lines (up to SECTION_OVERLAP chars)
                for item in reversed(piece):
                    if ov + len(item[1]) > config.SECTION_OVERLAP:
                        break
                    back.insert(0, item)
                    ov += len(item[1])
                piece, size = back, ov
            piece.append((pg, l))
            size += len(l) + 1
            i += 1
        if piece:
            chunks.append(make_piece(doc_name, sec["section"], prefix, piece))
    return [c for c in chunks if len(c["text"]) > 60], skipped


def make_piece(doc_name, section, prefix, piece):
    text = clean(" ".join(l for _, l in piece))
    pages = sorted({pg for pg, _ in piece})
    return {"doc": doc_name, "page": pages[0], "pages": pages, "section": section, "text": prefix + text}


def table_rows_text(rows):
    """Turn table rows into lines a search engine and a small LLM can read:
    'Parameter: Supply current (single pin) | Min: - | Typ: 1000 | Max: 2000** | Unit: mA'.
    Merged header cells (empty) take the name of the cell to their left; rows with only the first cell filled
    are group titles ('Analog Input in current mode') and are put in front of the following rows."""
    cell = lambda c: " ".join((c or "").split())
    rows = [[cell(c) for c in r] for r in rows]
    header, last = [], ""
    for h in rows[0]:
        last = h or last
        header.append(h if h else last)
    lines, group = [], ""
    for r in rows[1:]:
        filled = [c for c in r if c]
        if not filled:
            continue
        if len(filled) == 1 and r[0]:
            group = r[0]
            continue
        parts = [f"{header[i] or 'col' + str(i + 1)}: {c}" for i, c in enumerate(r) if c and i < len(header)]
        lines.append((f"{group} - " if group else "") + " | ".join(parts))
    return " ; ".join(r for r in [" | ".join(h for h in header if h)] if r), lines


def chunk_tables(page, doc_name, page_no):
    """Every real table on the page (>= 2 rows, >= 2 columns, >= 4 filled cells) as extra chunk(s)."""
    out = []
    for t in page.find_tables().tables:
        rows = t.extract()
        if len(rows) < 2 or max(len(r) for r in rows) < 2 or sum(1 for r in rows for c in r if c and c.strip()) < 4:
            continue
        columns, lines = table_rows_text(rows)
        if not lines:
            continue
        head = f"[Table, p. {page_no}] Columns: {columns}. "
        piece = head
        for line in lines:                          # keep chunks under CHUNK_SIZE, repeat the header in each
            if len(piece) + len(line) > config.CHUNK_SIZE and piece != head:
                out.append({"doc": doc_name, "page": page_no, "pages": [page_no], "table": True, "text": piece.strip()})
                piece = head
            piece += line + "\n"
        out.append({"doc": doc_name, "page": page_no, "pages": [page_no], "table": True, "text": piece.strip()})
    return out


def main():
    t0, chunks, pages, skipped = time.time(), [], 0, 0
    for file_name, doc_name in config.DOCS.items():
        pdf = pymupdf.open(config.RAW_DIR / file_name)
        pages += len(pdf)
        if file_name == config.ERROR_CODE_FILE:
            chunks += chunk_error_codes(pdf, doc_name)
            continue
        if config.CHUNK_MODE == "section":
            new, sk = chunk_sections(pdf, doc_name)
            chunks += new
            skipped += sk
            continue
        path = {}                                    # heading level -> heading text, e.g. {2: "6.2. Software Updates"}
        for page_no, page in enumerate(pdf, start=1):
            lines = page_lines(page)
            if is_contents_page(lines):
                skipped += 1
                continue
            if not config.SECTION_TITLES:            # original fixed mode: whole page, 800-char pieces
                chunks += chunk_fixed(doc_name, page_no, clean(" ".join(lines)))
                continue
            # split the page into segments at section headings; each segment keeps its section path
            segments, current = [], []
            for line, nxt in zip(lines, lines[1:] + [""]):
                m = SECTION.match(line)
                if m and not re.fullmatch(r"\d{1,3}", nxt):
                    if current:
                        segments.append((section_path(path), current))
                    level = m.group(1).count(".") + 1
                    path = {k: v for k, v in path.items() if k < level}
                    path[level] = line
                    current = [line]
                else:
                    current.append(line)
            if current:
                segments.append((section_path(path), current))
            for section, seg in segments:
                chunks += chunk_fixed(doc_name, page_no, clean(" ".join(seg)), section)
    if config.TABLES:                                 # tables of the 3 manuals as extra chunks (not error codes)
        n_before = len(chunks)
        for file_name, doc_name in config.DOCS.items():
            if file_name == config.ERROR_CODE_FILE:
                continue
            with pymupdf.open(config.RAW_DIR / file_name) as pdf:
                for page_no, page in enumerate(pdf, start=1):
                    if not is_contents_page(page_lines(page)):
                        chunks += chunk_tables(page, doc_name, page_no)
        print(f"tables: {len(chunks) - n_before} table chunks")
    for i, c in enumerate(chunks):
        c["id"] = i
    config.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    with open(config.PROCESSED_DIR / "chunks.jsonl", "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    other = [c for c in chunks if "code" not in c and not c.get("table")]
    avg = sum(len(c["text"]) for c in other) / max(len(other), 1)
    multi = sum(1 for c in other if len(c["pages"]) > 1)
    print(f"mode={config.CHUNK_MODE}  pages={pages}  contents pages skipped={skipped}  chunks={len(chunks)} "
          f"(manual chunks {len(other)}, avg {avg:.0f} chars, {multi} span 2+ pages)  time={time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
