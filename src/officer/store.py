"""Officer cases: client files a compliance officer uploads, stored on disk (git-ignored).

    data/cases/officer/<CASE_ID>/
        packet.json        ClientPacket (split "officer") built from the uploads
        claims.json        the claims to verify (extracted from the declaration, then reviewed by the officer)
        meta.json          created time, original file name of each document, notes
        files/             the original uploaded files, unchanged
        screenings/*.json  every screening run on the case (state + findings), newest last

There is no answer key for these cases: they are real work, not benchmark items, so nothing is scored.
"""

from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.schemas import AtomicClaim, ClientPacket, GoldCaseRecord, SourceType
from src.officer.intake import IntakeError, UPLOAD_EXT, build_document

ROOT = Path(__file__).resolve().parents[2]
OFFICER_DIR = ROOT / "data" / "cases" / "officer"
SPLIT = "officer"
ID_RE = re.compile(r"^CASE_\d{6}_[0-9A-F]{4}$")
MAX_FILE_BYTES = 20 * 1024 * 1024


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _write(p: Path, data: Any) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    tmp.replace(p)


def case_ids() -> List[str]:
    if not OFFICER_DIR.exists():
        return []
    return sorted((p.name for p in OFFICER_DIR.iterdir() if ID_RE.match(p.name) and (p / "packet.json").exists()),
                  reverse=True)


def is_officer_case(cid: str) -> bool:
    return bool(ID_RE.match(cid or "")) and (OFFICER_DIR / cid / "packet.json").exists()


def case_path(cid: str) -> Path:
    if not is_officer_case(cid):
        raise KeyError(f"Unknown case '{cid}'")
    return OFFICER_DIR / cid


def safe_name(name: str) -> str:
    base = Path(str(name or "")).name
    base = re.sub(r"[^A-Za-z0-9._ ()-]", "_", base).strip(" .") or "document"
    return base[:120]


def client_label(name: str) -> str:
    """The client's name as the documents print it. The agent and the knowledge graph recognise the client in
    payslips, statements and agreements by this name, so real cases keep it instead of a masked id."""
    return re.sub(r"\s+", " ", name or "").strip()[:80] or "CLIENT"


def mask_name(name: str) -> str:
    """Display name for the client, e.g. 'Chan Tai Man' -> 'CHAN_T_M' (the project's masked-name convention)."""
    parts = [p for p in re.split(r"[\s_]+", (name or "").strip()) if p]
    if not parts:
        return "CLIENT"
    if len(parts) == 1:
        return re.sub(r"[^A-Za-z0-9]", "", parts[0]).upper() or "CLIENT"
    return "_".join([re.sub(r"[^A-Za-z0-9]", "", parts[0]).upper()] + [p[0].upper() for p in parts[1:]])


# ----------------------------------------------------------------------------- load
def load(cid: str) -> Tuple[ClientPacket, GoldCaseRecord]:
    d = case_path(cid)
    packet = ClientPacket.from_dict(_read(d / "packet.json"))
    claims = [AtomicClaim.from_dict(c) for c in _read(d / "claims.json")] if (d / "claims.json").exists() else []
    # No answer key: the claims are wrapped so the rest of the app can read them; statuses are placeholders
    # and nothing scores against them (see is_officer_case checks in the server).
    gold = GoldCaseRecord.from_dict({
        "case_id": cid, "split": SPLIT, "scenario_tag": packet.scenario_tag,
        "case_notes": "Officer case: no answer key.",
        "gold_claims": [{"claim_id": c.claim_id, "case_id": cid, "gold_claim": asdict(c), "gold_status": "unresolved"}
                        for c in claims]})
    return packet, gold


def meta(cid: str) -> Dict[str, Any]:
    p = case_path(cid) / "meta.json"
    return _read(p) if p.exists() else {}


def summary(cid: str) -> Dict[str, Any]:
    m = meta(cid)
    runs = list_screenings(cid, full=False)
    return {"officer": True, "created": m.get("created"), "updated": m.get("updated"),
            "screenings": len(runs), "last_screening": runs[-1] if runs else None}


# ----------------------------------------------------------------------------- create / edit
def _save_packet(cid: str, packet: ClientPacket, m: Dict[str, Any]) -> None:
    d = OFFICER_DIR / cid
    m["updated"] = time.strftime("%Y-%m-%d %H:%M")
    _write(d / "packet.json", packet.to_dict())
    _write(d / "meta.json", m)


def declaration_text(raw: str) -> str:
    """A declaration document's text as one paragraph, without its all-caps heading lines."""
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    while lines and len(lines[0]) < 80 and not re.search(r"[a-z]", lines[0]):
        lines.pop(0)
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def _use_as_declaration(packet: ClientPacket, m: Dict[str, Any], doc, warnings: List[str], source: str) -> None:
    """The client's declaration is what gets verified, never evidence: it feeds the declaration text only."""
    text = declaration_text(doc.raw_text)
    if packet.declaration_narrative.strip() and packet.declaration_narrative.strip() != text:
        warnings.append(f"{source}: looks like the client's declaration; it replaced the declaration text "
                        "(check it under Client declaration).")
    packet.declaration_narrative = text
    m["declaration_from"] = source


def _add_files(cid: str, packet: ClientPacket, m: Dict[str, Any], uploads: List[Dict[str, Any]]) -> List[str]:
    import base64
    warnings: List[str] = []
    files_dir = OFFICER_DIR / cid / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    used = {int(re.match(r"DOC(\d+)_", d.evidence_id).group(1)) for d in packet.documents if re.match(r"DOC(\d+)_", d.evidence_id)}
    for u in uploads:
        name = safe_name(u.get("name", ""))
        if Path(name).suffix.lower() not in UPLOAD_EXT:
            warnings.append(f"{name}: skipped (only PDF, .txt and .md are accepted)")
            continue
        try:
            data = base64.b64decode(u.get("data_b64") or "", validate=False)
        except Exception:
            warnings.append(f"{name}: skipped (the upload was damaged)")
            continue
        if len(data) > MAX_FILE_BYTES:
            warnings.append(f"{name}: skipped (larger than {MAX_FILE_BYTES // (1024 * 1024)} MB)")
            continue
        n = max(used, default=0) + 1
        try:
            doc, w = build_document(n, name, data, u.get("doc_type") or None)
        except IntakeError as exc:
            warnings.append(str(exc))
            continue
        warnings += w
        if doc.doc_type.value == "narrative_declaration":
            stored = f"DECLARATION__{name}"
            (files_dir / stored).write_bytes(data)
            m["declaration_file"] = {"name": name, "stored": stored, "bytes": len(data)}
            _use_as_declaration(packet, m, doc, warnings, name)
            continue
        used.add(n)
        stored = f"{doc.evidence_id}__{name}"
        (files_dir / stored).write_bytes(data)
        m.setdefault("files", {})[doc.evidence_id] = {"name": name, "stored": stored, "bytes": len(data)}
        packet.documents.append(doc)
    return warnings


def create(client_name: str, declaration: str, uploads: List[Dict[str, Any]], reference: str = "", demo_source: str = "") -> Tuple[str, List[str]]:
    if not uploads and not declaration.strip():
        raise ValueError("Add the client's declaration or at least one document.")
    cid = f"CASE_{time.strftime('%y%m%d')}_{uuid.uuid4().hex[:4].upper()}"
    masked = client_label(client_name)
    packet = ClientPacket(case_id=cid, split=SPLIT, scenario_tag=(reference or "uploaded client file").strip()[:120],
                          client_id=f"CLIENT_{cid[5:]}", client_name_masked=masked,
                          declaration_narrative=declaration.strip(), documents=[])
    m: Dict[str, Any] = {"created": time.strftime("%Y-%m-%d %H:%M"), "client_name": client_name.strip(),
                         "reference": reference.strip(), "files": {}}
    if demo_source:
        m["demo_source"] = demo_source
    (OFFICER_DIR / cid).mkdir(parents=True, exist_ok=False)
    try:
        warnings = _add_files(cid, packet, m, uploads)
        if not packet.documents and not packet.declaration_narrative:
            raise ValueError("None of the files could be read. " + " ".join(warnings))
        _save_packet(cid, packet, m)
        _write(OFFICER_DIR / cid / "claims.json", [])
    except Exception:
        shutil.rmtree(OFFICER_DIR / cid, ignore_errors=True)
        raise
    return cid, warnings


def add_documents(cid: str, uploads: List[Dict[str, Any]]) -> List[str]:
    packet, _ = load(cid)
    m = meta(cid)
    before = (len(packet.documents), packet.declaration_narrative)
    warnings = _add_files(cid, packet, m, uploads)
    if (len(packet.documents), packet.declaration_narrative) == before and warnings:
        raise ValueError(" ".join(warnings))
    _save_packet(cid, packet, m)
    return warnings


def remove_document(cid: str, evidence_id: str) -> None:
    packet, _ = load(cid)
    m = meta(cid)
    packet.documents = [d for d in packet.documents if d.evidence_id != evidence_id]
    info = m.get("files", {}).pop(evidence_id, None)
    if info:
        (case_path(cid) / "files" / info["stored"]).unlink(missing_ok=True)
    _save_packet(cid, packet, m)


def set_doc_type(cid: str, evidence_id: str, doc_type: str) -> None:
    from src.schemas import DocumentType
    from src.officer.intake import DOC_TYPE_LABEL
    packet, _ = load(cid)
    m = meta(cid)
    if doc_type == "narrative_declaration":  # move it out of the evidence and into the declaration
        doc = next((d for d in packet.documents if d.evidence_id == evidence_id), None)
        if doc:
            packet.documents.remove(doc)
            info = m.get("files", {}).pop(evidence_id, None)
            if info:
                m["declaration_file"] = info
            _use_as_declaration(packet, m, doc, [], info["name"] if info else evidence_id)
        _save_packet(cid, packet, m)
        return
    for d in packet.documents:
        if d.evidence_id == evidence_id:
            d.doc_type = DocumentType(doc_type)
            d.title = DOC_TYPE_LABEL.get(doc_type, doc_type) + " · " + d.title.split(" · ", 1)[-1]
    _save_packet(cid, packet, m)


def update_details(cid: str, client_name: Optional[str], declaration: Optional[str], reference: Optional[str]) -> None:
    packet, _ = load(cid)
    m = meta(cid)
    if client_name is not None and client_name.strip():
        m["client_name"] = client_name.strip()
        packet.client_name_masked = client_label(client_name)
    if declaration is not None:
        packet.declaration_narrative = declaration.strip()
    if reference is not None:
        m["reference"] = reference.strip()
        packet.scenario_tag = reference.strip()[:120] or "uploaded client file"
    _save_packet(cid, packet, m)


def save_claims(cid: str, raw: List[Dict[str, Any]]) -> List[AtomicClaim]:
    packet, _ = load(cid)
    claims: List[AtomicClaim] = []
    for i, c in enumerate(raw, 1):
        event = str(c.get("asserted_event") or "").strip()
        if not event:
            continue
        try:
            st = SourceType(str(c.get("source_type") or "employment"))
        except ValueError as exc:
            raise ValueError(f"Unknown claim type '{c.get('source_type')}'") from exc
        amt = c.get("amount")
        try:
            amt = float(str(amt).replace(",", "")) if amt not in (None, "") else None
        except ValueError as exc:
            raise ValueError(f"Amount '{amt}' is not a number") from exc
        ents = [str(e).strip() for e in (c.get("persons_entities") or []) if str(e).strip()]
        if packet.client_name_masked not in ents:
            ents.insert(0, packet.client_name_masked)
        claims.append(AtomicClaim(claim_id=f"{cid}_C{len(claims) + 1}", case_id=cid, source_type=st,
                                  persons_entities=ents, time_period=str(c.get("time_period") or "").strip(),
                                  currency=str(c.get("currency") or "HKD").upper(), amount=amt, asserted_event=event))
    _write(case_path(cid) / "claims.json", [asdict(c) for c in claims])
    m = meta(cid)
    _save_packet(cid, packet, m)
    return claims


# ----------------------------------------------------------------------------- public profile (officer-entered records)
PUBLIC_KINDS = ("court_case", "bankruptcy", "enforcement_action", "news_article")
PUBLIC_SEVERITY = ("high", "medium", "low")


def public_records(cid: str) -> List[Dict[str, Any]]:
    """The officer's public-profile findings (court, enforcement, news) for a real case."""
    p = case_path(cid) / "public_profile.json"
    return _read(p) if p.exists() else []


def save_public_records(cid: str, records: List[Dict[str, Any]]) -> None:
    _write(case_path(cid) / "public_profile.json", records)


def add_public_record(cid: str, rec: Dict[str, Any]) -> Dict[str, Any]:
    kind = str(rec.get("kind") or "court_case")
    if kind not in PUBLIC_KINDS:
        raise ValueError(f"kind must be one of: {', '.join(PUBLIC_KINDS)}")
    severity = str(rec.get("severity") or "medium")
    if severity not in PUBLIC_SEVERITY:
        raise ValueError(f"severity must be one of: {', '.join(PUBLIC_SEVERITY)}")
    title = str(rec.get("title") or "").strip()
    if not title:
        raise ValueError("Add a title for the record.")
    records = public_records(cid)
    rid = f"PUB-OFF-{len(records) + 1}"
    packet, _ = load(cid)
    record = {
        "record_id": rid, "kind": kind,
        "subject_id": str(rec.get("subject_id") or packet.client_id),
        "subject_type": str(rec.get("subject_type") or "client"),
        "subject_name": str(rec.get("subject_name") or packet.client_name_masked),
        "title": title, "date": str(rec.get("date") or "").strip() or None,
        "source": str(rec.get("source") or "").strip() or "Public record (officer entry)",
        "summary": str(rec.get("summary") or "").strip(),
        "disposition": str(rec.get("disposition") or "").strip() or None,
        "severity": severity, "url": str(rec.get("url") or "").strip() or None,
    }
    records.append(record)
    save_public_records(cid, records)
    return record


def remove_public_record(cid: str, record_id: str) -> None:
    save_public_records(cid, [r for r in public_records(cid) if r.get("record_id") != record_id])


def delete(cid: str) -> None:
    shutil.rmtree(case_path(cid))


def original_file(cid: str, evidence_id: str) -> Tuple[Path, str]:
    m = meta(cid)
    info = m.get("declaration_file") if evidence_id == "DECLARATION" else m.get("files", {}).get(evidence_id)
    if not info:
        raise KeyError("No original file for this document")
    return case_path(cid) / "files" / info["stored"], info["name"]


# ----------------------------------------------------------------------------- screenings
def save_screening(cid: str, result: Dict[str, Any]) -> str:
    sid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    _write(case_path(cid) / "screenings" / f"{sid}.json", {**result, "screening_id": sid,
                                                           "saved": time.strftime("%Y-%m-%d %H:%M")})
    return sid


def list_screenings(cid: str, full: bool = True) -> List[Dict[str, Any]]:
    d = OFFICER_DIR / cid / "screenings"
    if not d.exists():
        return []
    out = []
    for p in sorted(d.glob("*.json")):
        try:
            r = _read(p)
        except (OSError, json.JSONDecodeError):
            continue
        if full:
            out.append(r)
        else:
            f = (r.get("state") or {}).get("findings") or []
            out.append({"screening_id": r.get("screening_id"), "saved": r.get("saved"), "source": r.get("source"),
                        "model": r.get("model"),
                        "counts": {s: sum(1 for x in f if x.get("status") == s) for s in ("supported", "unresolved", "potential_red_flag")}})
    return out


def all_screenings() -> List[Dict[str, Any]]:
    return [r for cid in case_ids() for r in list_screenings(cid)]
