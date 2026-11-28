"""Document intake for officer-uploaded cases: PDF / text file -> EvidenceDocument.

What it does, deterministically (no AI):
* reads the text layer of a PDF (pypdf) or a .txt / .md file; scanned pages without a text layer are
  reported, because OCR is not supported;
* normalises money ("HK$1.2m" stays readable, "HK$" becomes "HKD ") so the tools and the graph see amounts;
* guesses the document type from keywords (the officer can change it afterwards);
* makes every meaningful line a citable evidence span (DOC<n>_S<k>), labelled with its page;
* pulls "Label: HKD amount" lines into structured fields, and the first date into the issue date.
"""

from __future__ import annotations

import io
import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from src.schemas import DocumentType, EvidenceDocument, EvidenceSpan

MAX_SPANS_PER_DOC = 400
MAX_SPAN_CHARS = 600
TEXT_EXT = {".txt", ".md"}
UPLOAD_EXT = {".pdf"} | TEXT_EXT

# keyword -> weight, per document type; the highest total wins
TYPE_KEYWORDS: Dict[DocumentType, Dict[str, int]] = {
    DocumentType.TAX_ASSESSMENT: {"inland revenue": 4, "salaries tax": 4, "notice of assessment": 4, "assessable income": 3,
                                  "year of assessment": 3, "ir56b": 3, "tax payable": 2},
    DocumentType.PAYSLIP: {"payslip": 5, "pay slip": 5, "salary slip": 5, "net pay": 3, "gross pay": 3, "mpf": 2,
                           "basic salary": 2, "year-to-date": 2, "pay period": 2},
    DocumentType.BANK_STATEMENT: {"statement of account": 5, "bank statement": 5, "opening balance": 3,
                                  "closing balance": 3, "account no": 2, "account number": 2, "deposit": 1,
                                  "withdrawal": 1, "chats": 1, "transfer": 1},
    DocumentType.EMPLOYMENT_CONTRACT: {"employment contract": 5, "contract of employment": 5, "offer of employment": 5,
                                       "letter of employment": 5, "employment letter": 4, "commencement date": 2,
                                       "probation": 2, "employer": 1, "position": 1},
    DocumentType.PROVISIONAL_ASP: {"provisional agreement for sale": 6, "provisional agreement": 5, "initial deposit": 2},
    DocumentType.PROPERTY_ASSIGNMENT: {"assignment": 4, "memorandum of": 2, "purchaser": 2, "vendor": 2,
                                       "consideration": 2, "completion date": 2, "land registry": 2, "flat": 1, "floor": 1},
    DocumentType.MORTGAGE_STATEMENT: {"mortgage statement": 6, "mortgage loan": 4, "outstanding principal": 4,
                                      "loan account": 3, "redemption": 2, "instalment": 2},
    DocumentType.SHARE_PURCHASE_AGREEMENT: {"share purchase agreement": 6, "sale shares": 4, "sale and purchase of shares": 5,
                                            "purchaser": 1, "vendor": 1, "consideration": 1},
    DocumentType.BROKERAGE_STATEMENT: {"brokerage": 4, "securities account": 4, "portfolio": 2, "holding": 2,
                                       "dividend": 2, "market value": 2, "custody": 2},
    DocumentType.NARRATIVE_DECLARATION: {"source of wealth": 5, "declaration": 3, "i declare": 4, "i hereby": 2,
                                         "i have worked": 2, "my wealth": 3},
}

DOC_TYPE_LABEL = {
    "narrative_declaration": "Client declaration", "payslip": "Payslip", "tax_assessment": "Tax assessment (IRD)",
    "bank_statement": "Bank statement", "employment_contract": "Employment contract / letter",
    "property_assignment": "Property assignment", "provisional_asp": "Provisional sale agreement",
    "mortgage_statement": "Mortgage statement", "share_purchase_agreement": "Share purchase agreement",
    "brokerage_statement": "Brokerage statement", "other_document": "Other document",
}

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
DATE_PATTERNS = [
    (re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b"), lambda m: (int(m[3]), int(m[2]), int(m[1]))),
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), lambda m: (int(m[1]), int(m[2]), int(m[3]))),
    (re.compile(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\.?\s+(\d{4})\b"), lambda m: (int(m[3]), MONTHS.get(m[2][:3].lower(), 0), int(m[1]))),
    (re.compile(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2}),\s*(\d{4})\b"), lambda m: (int(m[3]), MONTHS.get(m[1][:3].lower(), 0), int(m[2]))),
]
AMOUNT = re.compile(r"HKD\s*([\d,]+(?:\.\d+)?)\s*(million|m\b)?", re.I)


class IntakeError(ValueError):
    pass


def read_text(name: str, data: bytes) -> Tuple[List[Tuple[int, str]], List[str]]:
    """Return ([(page, text)], warnings)."""
    ext = ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""
    warnings: List[str] = []
    if ext in TEXT_EXT:
        return [(1, data.decode("utf-8", errors="replace"))], warnings
    if ext != ".pdf":
        raise IntakeError(f"{name}: only PDF, .txt and .md files are accepted")
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover
        raise IntakeError("Reading PDFs needs the pypdf package: run  pip install pypdf") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:
                raise IntakeError(f"{name}: the PDF is password-protected") from exc
        pages = [(i, page.extract_text() or "") for i, page in enumerate(reader.pages, 1)]
    except IntakeError:
        raise
    except Exception as exc:
        raise IntakeError(f"{name}: could not read the PDF ({type(exc).__name__})") from exc
    empty = [i for i, t in pages if not t.strip()]
    if empty and len(empty) == len(pages):
        raise IntakeError(f"{name}: no text layer (a scanned image?). OCR is not supported; ask for a text PDF or type the key lines into a .txt file")
    if empty:
        warnings.append(f"{name}: page(s) {', '.join(map(str, empty))} have no text layer (scanned) and were skipped")
    return pages, warnings


def normalise(text: str) -> str:
    text = text.replace(" ", " ").replace(" ", " ")
    text = re.sub(r"HK\s?\$\s?", "HKD ", text)
    text = re.sub(r"\bHKD(?=\d)", "HKD ", text)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def guess_type(name: str, text: str) -> DocumentType:
    low = (name + "\n" + text[:6000]).lower()
    scores = {t: sum(w for k, w in kw.items() if k in low) for t, kw in TYPE_KEYWORDS.items()}
    best = max(scores, key=lambda t: scores[t])
    return best if scores[best] >= 3 else DocumentType.OTHER


def first_date(text: str) -> Optional[str]:
    for rx, parts in DATE_PATTERNS:
        for m in rx.finditer(text[:4000]):
            try:
                y, mo, d = parts(m)
                return date(y, mo, d).isoformat()
            except (ValueError, TypeError):
                continue
    return None


def _amount(m: re.Match) -> float:
    v = float(m.group(1).replace(",", ""))
    return v * 1_000_000 if m.group(2) else v


def structured_fields(text: str, limit: int = 25) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        label, value = line.split(":", 1)
        m = AMOUNT.search(value)
        label = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:48]
        if not m or not label or len(label) < 3:
            continue
        key = f"{label}_hkd"
        if key not in out:
            out[key] = _amount(m)
        if len(out) >= limit:
            break
    return out


def build_document(n: int, name: str, data: bytes, doc_type: Optional[str] = None) -> Tuple[EvidenceDocument, List[str]]:
    pages, warnings = read_text(name, data)
    raw_parts: List[str] = []
    spans: List[EvidenceSpan] = []
    pos = 0
    for page_no, page_text in pages:
        body = normalise(page_text)
        if not body:
            continue
        if raw_parts:
            raw_parts.append("\n")
            pos += 1
        page_start = pos
        raw_parts.append(body)
        offset = 0
        for line in body.split("\n"):
            start = page_start + offset
            offset += len(line) + 1
            if len(re.findall(r"\w", line)) < 4 or len(spans) >= MAX_SPANS_PER_DOC:
                continue
            text = line[:MAX_SPAN_CHARS]
            spans.append(EvidenceSpan(span_id=f"DOC{n}_S{len(spans) + 1}", evidence_id="", start_char=start,
                                      end_char=start + len(text), text=text,
                                      section_label=f"page {page_no}" if len(pages) > 1 else None))
        pos += len(body)
    raw = "".join(raw_parts)
    if not raw.strip():
        raise IntakeError(f"{name}: no readable text")
    dtype = DocumentType(doc_type) if doc_type else guess_type(name, raw)
    slug = re.sub(r"[^A-Z0-9]+", "_", dtype.value.upper()).strip("_")[:24]
    eid = f"DOC{n}_{slug}"
    for s in spans:
        s.evidence_id = eid
    first_line = next((ln for ln in raw.split("\n") if len(ln) > 3), name)
    title = f"{DOC_TYPE_LABEL.get(dtype.value, dtype.value)} · {first_line[:80]}"
    if len(spans) >= MAX_SPANS_PER_DOC:
        warnings.append(f"{name}: long document; only the first {MAX_SPANS_PER_DOC} lines are citable")
    doc = EvidenceDocument(evidence_id=eid, doc_type=dtype, title=title, raw_text=raw, issue_date=first_date(raw),
                           spans=spans, structured_fields=structured_fields(raw))
    return doc, warnings
