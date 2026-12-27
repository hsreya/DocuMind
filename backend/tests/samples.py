"""Builds the sample files used by the tests. Everything is generated, nothing is copied."""

import io
from pathlib import Path

import docx
import pymupdf
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

POLICY = [
    (
        "1 Purpose",
        "This policy sets the rules for protecting company data. It applies to all staff.",
    ),
    ("2 Passwords", "Passwords must have at least 14 characters. They expire after 180 days."),
    ("3 Incidents", "Report every incident within 24 hours. Contact the security desk first."),
    ("4 Retention", "Audit logs are kept for 400 days. Backups are kept for 35 days."),
]
TABLE = [
    ["System", "Owner", "Recovery"],
    ["Billing", "Finance", "4 hours"],
    ["Wiki", "IT", "3 days"],
]


def _draw_table(page: pymupdf.Page, rows: list[list[str]], top: float) -> None:
    width, height, left = 140, 22, 72
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            box = pymupdf.Rect(
                left + c * width, top + r * height, left + (c + 1) * width, top + (r + 1) * height
            )
            page.draw_rect(box, color=(0, 0, 0), width=0.7)
            page.insert_text((box.x0 + 5, box.y0 + 15), cell, fontsize=10)


def policy_pdf(path: Path) -> Path:
    """Four pages, each with a running header, a heading, a paragraph and a page number."""
    pdf = pymupdf.open()
    for number, (heading, body) in enumerate(POLICY, start=1):
        page = pdf.new_page()
        page.insert_text((72, 40), "ACME Security Policy", fontsize=9)
        page.insert_text((72, 110), heading, fontsize=18, fontname="hebo")
        page.insert_textbox((72, 130, 520, 260), body, fontsize=11)
        if number == 4:
            _draw_table(page, TABLE, 300)
        page.insert_text((280, 810), f"Page {number} of {len(POLICY)}", fontsize=9)
    pdf.set_metadata({"title": "Security Policy", "author": "ACME Security"})
    pdf.save(path)
    return path


def text_image(text: str) -> bytes:
    pdf = pymupdf.open()
    page = pdf.new_page(width=500, height=300)
    page.insert_textbox((30, 60, 470, 280), text, fontsize=22)
    return page.get_pixmap(dpi=200).tobytes("png")


def scanned_pdf(path: Path, with_text_page: bool = False) -> Path:
    pdf = pymupdf.open()
    if with_text_page:
        pdf.new_page().insert_text((72, 100), "This first page has a real text layer in it.")
    page = pdf.new_page(width=500, height=300)
    page.insert_image(page.rect, stream=text_image("The warranty lasts eleven months."))
    pdf.save(path)
    return path


def encrypted_pdf(path: Path) -> Path:
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 100), "Secret")
    pdf.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="pw")
    return path


def _wrap(tag: str, *children):
    element = OxmlElement(tag)
    for child in children:
        element.append(child)
    return element


def contract_docx(path: Path) -> Path:
    document = docx.Document()
    document.core_properties.title = "Service Agreement"
    document.core_properties.author = "Legal Team"
    document.add_heading("Services", level=1)
    document.add_paragraph("The provider supplies hosting.")
    document.add_heading("Support", level=2)
    document.add_paragraph("Phone support", style="List Bullet")
    document.add_paragraph("Email support", style="List Bullet")
    document.add_heading("Fees", level=1)
    table = document.add_table(rows=3, cols=3)
    for r, row in enumerate([["Item", "Q1", "Q2"], ["Hosting", "100", "120"], ["Total", "", ""]]):
        for c, value in enumerate(row):
            table.cell(r, c).text = value
    merged = table.cell(2, 1).merge(table.cell(2, 2))
    merged.text = "220"

    # A tracked insertion and deletion, which python-docx leaves out of `paragraph.text`.
    paragraph = document.add_paragraph("Payment is due in ")
    inserted = document.add_paragraph("45 days")
    run = inserted.runs[0]._r
    paragraph._p.append(_wrap("w:ins", run))
    inserted._p.getparent().remove(inserted._p)
    deleted_text = OxmlElement("w:delText")
    deleted_text.text = "30 days"
    paragraph._p.append(_wrap("w:del", _wrap("w:r", deleted_text)))

    # A content control around a whole paragraph, which python-docx skips completely.
    controlled = document.add_paragraph("Governing law: Ireland.")._p
    parent = controlled.getparent()
    position = parent.index(controlled)
    parent.insert(position, _wrap("w:sdt", _wrap("w:sdtContent", controlled)))
    document.save(path)
    return path


def add_footnote_reference(path: Path) -> Path:
    document = docx.Document()
    paragraph = document.add_paragraph("Text with a note")
    reference = OxmlElement("w:footnoteReference")
    reference.set(qn("w:id"), "2")
    paragraph.add_run()._r.append(reference)
    document.save(path)
    return path


MARKDOWN = """---
title: Deployment Guide
author: Platform Team
---

# Deployment

Intro paragraph that spans
two lines.

## Steps

1. Build the image
2. Push it

```python
# not a heading
print("hi")
```

| Region | Limit |
| --- | --- |
| EU | 10 |
| US | 20 |

Rollback
--------

Run the previous tag.
"""


def docx_with_extra_entry(name: str, content: bytes) -> bytes:
    import zipfile

    buffer = io.BytesIO()
    docx.Document().save(buffer)
    with zipfile.ZipFile(buffer, "a", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, content)
    return buffer.getvalue()


def docx_without_properties(path: Path) -> Path:
    from docx.opc.constants import RELATIONSHIP_TYPE

    document = docx.Document()
    document.add_paragraph("Only text.")
    rels = document.part.package.rels
    for key in [k for k, rel in rels.items() if rel.reltype == RELATIONSHIP_TYPE.CORE_PROPERTIES]:
        del rels[key]
    document.save(path)
    return path
