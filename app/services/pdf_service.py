"""
PDF processing service for DocuMind.
Handles extraction of text and metadata from PDF files.
"""

import pdfplumber
from typing import Tuple
import logging

logger = logging.getLogger(__name__)

# In-memory storage for extracted documents (Phase 2 temporary)
# In Phase 2+, this will be replaced with database/vector store
DOCUMENTS_STORE = {}


class PDFProcessingError(Exception):
    """Exception raised when PDF processing fails."""

    pass


async def extract_text(file_path: str) -> Tuple[str, int]:
    """
    Extract text content from a PDF file.

    Args:
        file_path: Path to the PDF file

    Returns:
        Tuple containing (extracted_text, pages_count)

    Raises:
        PDFProcessingError: If PDF extraction fails
    """
    try:
        extracted_text = []
        pages_count = 0

        with pdfplumber.open(file_path) as pdf:
            pages_count = len(pdf.pages)
            logger.info(f"Processing PDF with {pages_count} pages: {file_path}")

            # Extract text from each page
            for page_num, page in enumerate(pdf.pages, 1):
                try:
                    text = page.extract_text()
                    if text:
                        extracted_text.append(f"--- Page {page_num} ---\n{text}")
                    else:
                        logger.warning(f"No text extracted from page {page_num}")
                except Exception as e:
                    logger.error(
                        f"Error extracting text from page {page_num}: {str(e)}"
                    )
                    # Continue with next page instead of failing entirely
                    continue

        full_text = "\n".join(extracted_text)
        logger.info(
            f"Successfully extracted {len(full_text)} characters from PDF"
        )
        return full_text, pages_count

    except pdfplumber.PDFException as e:
        logger.error(f"PDF parsing error: {str(e)}")
        raise PDFProcessingError(f"Failed to parse PDF: {str(e)}") from e
    except Exception as e:
        logger.error(f"Unexpected error during PDF processing: {str(e)}")
        raise PDFProcessingError(f"Unexpected error: {str(e)}") from e


async def store_document(
    filename: str, extracted_text: str, pages_count: int
) -> str:
    """
    Store extracted document in memory.
    Returns a document ID for future retrieval.

    Note: Phase 2 uses in-memory storage. Phase 3 will use database.

    Args:
        filename: Original filename
        extracted_text: Extracted text content
        pages_count: Number of pages

    Returns:
        Document ID for retrieval
    """
    # Generate simple ID (in production, use UUID)
    doc_id = f"{filename.split('.')[0]}_{len(DOCUMENTS_STORE)}"

    # Store document metadata
    DOCUMENTS_STORE[doc_id] = {
        "filename": filename,
        "text": extracted_text,
        "pages": pages_count,
        "text_length": len(extracted_text),
    }

    logger.info(f"Document stored with ID: {doc_id}")
    return doc_id


async def retrieve_document(doc_id: str) -> dict | None:
    """
    Retrieve a stored document by ID.

    Args:
        doc_id: Document ID

    Returns:
        Document data or None if not found
    """
    return DOCUMENTS_STORE.get(doc_id)


def get_all_documents() -> dict:
    """
    Get all stored documents (for debugging/admin).

    Returns:
        Dictionary of all stored documents
    """
    return DOCUMENTS_STORE
