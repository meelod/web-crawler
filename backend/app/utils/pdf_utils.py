from __future__ import annotations

import pymupdf


def extract_text_from_pdf(pdf_bytes: bytes, max_pages: int = 5) -> str:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    pages = min(len(doc), max_pages)
    texts = []
    for i in range(pages):
        texts.append(doc[i].get_text())
    doc.close()
    return "\n\n".join(texts)
