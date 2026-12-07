"""Bounded local extraction. Run as a separate process for untrusted files."""
import json
import os
import re
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

MAX_TEXT = 100_000
DOCX_XML_LIMIT = 3_000_000
PDF_PAGE_LIMIT = 30
OCR_PAGE_LIMIT = 12


def pdf_text(path):
    import pypdfium2 as pdfium

    chunks, scanned = [], 0
    with pdfium.PdfDocument(path) as pdf:
        warning = "Only the first 30 pages were extracted." if len(pdf) > PDF_PAGE_LIMIT else ""
        for index in range(min(len(pdf), PDF_PAGE_LIMIT)):
            with closing(pdf[index]) as page:
                with closing(page.get_textpage()) as layer:
                    text = layer.get_text_range()
                if len(text.strip()) < 25 and scanned < OCR_PAGE_LIMIT:
                    scanned += 1
                    width, height = page.get_size()
                    scale = min(2.5, 2000 / max(width, height, 1))
                    with closing(page.render(scale=scale)) as bitmap:
                        image = Path(path).with_suffix(".png")
                        bitmap.to_pil().save(image)
                    try:
                        scanned_text = subprocess.run(
                            ["tesseract", str(image), "stdout", "-l", os.getenv("RECRUITMENT_OCR_LANG", "eng")],
                            check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8,
                        ).stdout.decode("utf-8", errors="replace")
                        text = scanned_text if scanned_text.strip() else text
                    except (OSError, subprocess.SubprocessError):
                        warning = "Some scanned pages require manual review. Check the OCR installation and language."
                elif len(text.strip()) < 25:
                    warning = "The scan exceeded the page limit. Review remaining pages manually."
                chunks.append(text[:MAX_TEXT])
                if sum(len(chunk) for chunk in chunks) >= MAX_TEXT:
                    warning = "Extracted text reached the indexing limit."
                    break
    return "\n".join(chunks)[:MAX_TEXT], warning


def document_text(path):
    from defusedxml.ElementTree import fromstring

    with ZipFile(path) as archive:
        item = archive.getinfo("word/document.xml")
        if item.file_size > DOCX_XML_LIMIT:
            raise ValueError("Document XML exceeds its limit")
        xml = archive.read(item)
    root = fromstring(xml)
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    return "\n".join("".join(node.text or "" for node in paragraph.iter(ns + "t"))
                      for paragraph in root.iter(ns + "p"))[:MAX_TEXT], ""


def extract(path):
    suffix = Path(path).suffix
    if suffix == ".pdf":
        text, warning = pdf_text(path)
    elif suffix == ".docx":
        text, warning = document_text(path)
    elif suffix == ".doc":
        result = subprocess.run(["antiword", path], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=10, check=True)
        text, warning = result.stdout.decode("utf-8", errors="replace")[:MAX_TEXT], ""
    else:
        raise ValueError("Unsupported resume type")
    return text.replace("\x00", ""), warning


def suggestions(text):
    fields = {}
    email = re.search(r"\b[\w.%+\-]+@[\w.\-]+\.[a-zA-Z]{2,}\b", text)
    phone = re.search(r"(?m)^\s*(?:phone|mobile|tel(?:ephone)?)\s*[:\-]\s*([+\d() .\-]{7,30})", text, re.I)
    if email:
        fields["email"] = email.group().lower()
    if phone:
        fields["phone"] = phone.group(1).strip()
    labels = {
        "name": "name", "skills": "(?:technical )?skills", "education": "(?:education|qualification)",
        "experience": "(?:total )?experience", "current_company": "(?:current )?(?:company|employer)",
        "designation": "(?:current )?(?:designation|job title)",
    }
    for field, label in labels.items():
        match = re.search(r"(?im)^[ \t]*" + label + r"[ \t]*[:\-][ \t]*([^\r\n]{1,160})", text)
        if match:
            fields[field] = match.group(1).strip()
    if "skills" in fields:
        fields["skills"] = [value.strip() for value in re.split(r"[,;|]", fields["skills"]) if value.strip()][:60]
    if "experience" in fields:
        match = re.match(r"\d+(?:\.\d+)?", fields["experience"])
        if match and float(match.group()) <= 80:
            fields["experience"] = float(match.group())
        else:
            fields.pop("experience")
    return fields


if __name__ == "__main__":
    try:
        extracted, note = extract(sys.argv[1])
        result = {"text": extracted, "warning": note, "suggestions": suggestions(extracted)}
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        result = {"text": "", "warning": "The resume could not be extracted. Review the original and enter details manually.",
                  "suggestions": {}}
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result))
