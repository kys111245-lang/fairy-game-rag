from __future__ import annotations

from pypdf import PdfReader


def pdf_to_documents(file_name: str, file_bytes: bytes, item_id: str) -> list[dict]:
    import io
    reader = PdfReader(io.BytesIO(file_bytes))
    docs = []
    for page_number, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            docs.append({"title": file_name, "url": f"{file_name} p.{page_number}", "text": text,
                         "doc_id": f"{file_name}:p{page_number}", "page_id": f"{file_name}:p{page_number}",
                         "source_type": "PDF", "item_id": str(item_id)})
    return docs
