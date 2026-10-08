"""
PDF processing service for DocuMind.
Handles extraction of text and metadata from PDF files.
"""

import logging
from typing import List, Tuple

import pdfplumber

logger = logging.getLogger(__name__)


class PDFProcessingError(Exception):
    """Exception raised when PDF processing fails."""

    pass


async def extract_pages(file_path: str) -> List[Tuple[int, str]]:
    """
    Extract per-page text from a PDF file.

    Args:
        file_path: Path to the PDF file.

    Returns:
        List of (page_number, text) tuples for pages with extractable text.
        Page numbers are 1-based.

    Raises:
        PDFProcessingError: If the PDF is corrupted, encrypted, has no pages,
            or contains no extractable text (e.g. scanned images without OCR).
    """
    try:
        pages: List[Tuple[int, str]] = []
        with pdfplumber.open(file_path) as pdf:
            if not pdf.pages:
                raise PDFProcessingError(
                    "PDF has no pages - file may be corrupted or empty."
                )
            logger.info(
                "Processing PDF with %s pages: %s", len(pdf.pages), file_path
            )
            for page_num, page in enumerate(pdf.pages, 1):
                try:
                    text = page.extract_text() or ""
                except Exception as e:
                    # Encrypted/unreadable page - skip but keep going
                    logger.warning(
                        "Skipping unreadable page %s (%s): %s",
                        page_num,
                        file_path,
                        str(e)[:200],
                    )
                    continue
                if text.strip():
                    pages.append((page_num, text))
                else:
                    logger.warning(
                        "No extractable text on page %s (%s)",
                        page_num,
                        file_path,
                    )
    except PDFProcessingError:
        raise
    except Exception as e:
        # pdfplumber/pypdf raise various errors for corrupted or
        # password-protected files - normalize to an application error.
        logger.error("PDF parsing failed for %s: %s", file_path, str(e)[:300])
        raise PDFProcessingError(
            f"Failed to parse PDF - file may be corrupted or password-protected: {str(e)[:200]}"
        ) from e

    if not pages:
        raise PDFProcessingError(
            "No extractable text found in PDF - document may contain only "
            "scanned images (OCR required) or be empty."
        )
    return pages


async def extract_text(file_path: str) -> Tuple[str, int]:
    """
    Extract text content from a PDF file.

    Args:
        file_path: Path to the PDF file

    Returns:
        Tuple containing (extracted_text, pages_count).
        Page markers ("--- Page N ---") are embedded so chunking
        preserves page association even for plain-text consumers.

    Raises:
        PDFProcessingError: If PDF extraction fails or no usable text exists.
            Never returns empty text silently.
    """
    pages = await extract_pages(file_path)
    total_pages = pages[-1][0] if pages else 0
    parts = [f"--- Page {num} ---\n{text}" for num, text in pages]
    full_text = "\n".join(parts)
    if not full_text.strip():
        raise PDFProcessingError(
            "No extractable text found in PDF - refusing to create an empty document."
        )
    logger.info(
        "Successfully extracted %s characters from %s pages (%s)",
        len(full_text),
        total_pages,
        file_path,
    )
    return full_text, total_pages
