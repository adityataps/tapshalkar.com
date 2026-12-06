import asyncio
import io

import httpx
from pypdf import PdfReader

# Stable GH Pages alias from the adityataps/resume repo — always deployed
# regardless of the default profile's output_name (see prepare_pages.py).
RESUME_URL = "https://adityataps.github.io/resume/resume.pdf"


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


async def fetch_resume() -> str:
    """Fetch the resume PDF from GitHub Pages and extract its text.

    Returns empty string if unavailable.
    """
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            resp = await client.get(RESUME_URL)
            resp.raise_for_status()
        text = await asyncio.to_thread(_extract_pdf_text, resp.content)
        text = text.strip()
        if text:
            print(f"Loaded resume from {RESUME_URL} ({len(text)} chars)")
        else:
            print(f"{RESUME_URL} returned no extractable text — skipping")
        return text
    except Exception as e:
        print(f"Failed to load resume from {RESUME_URL}: {e}")
        return ""
