"""
Query and RAG pipeline routes for DocuMind.
Handles semantic search and AI-powered question answering.

Phase 9: Requires authentication, queries scoped to authenticated user.
Phase 10: Implements caching for faster response times.
"""

from fastapi import APIRouter, HTTPException, status, Depends
import logging
from typing import Optional
from sqlalchemy.orm import Session

from app.models.schemas import QueryRequest, QueryResponse, ErrorResponse
from app.models.database import Document, User
from app.services.rag_service import answer_question
from app.services import gemini_service
from app.services.chat_db_service import create_chat
from app.services.document_db_service import get_document_by_id
from app.services.streaming_service import (
    stream_query_response,
    stream_with_sse_format,
    stream_metadata_context,
    estimate_tokens_in_context,
)
from app.core.database import get_db
from app.core.auth_dependencies import get_current_user, get_current_user_optional
from fastapi.responses import StreamingResponse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/query", tags=["query"])


@router.post(
    "/ask",
    response_model=QueryResponse,
    status_code=status.HTTP_200_OK,
    responses={
        400: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
async def ask_question(
    request: QueryRequest,
    db: Session = Depends(get_db),
    user = Depends(get_current_user_optional),
) -> QueryResponse:
    """
    Ask a question using the grounded RAG pipeline (retrieve → relevance
    gate → Gemini answer generation).

    Args:
        request: QueryRequest with question, doc_id, top_k
        db: Database session
        user: Optional authenticated user

    Returns:
        QueryResponse with answer and sources
    """
    import time
    start_time = time.time()
    
    try:
        logger.info(f"[QUERY] ========== QUERY REQUEST START ==========")
        logger.info(f"[QUERY] Question: {request.question[:100]}...")
        logger.info(f"[QUERY] Document: {request.doc_id if request.doc_id else 'ALL'}")
        logger.info(f"[QUERY] Top-K: {request.top_k}")

        logger.info(f"[QUERY] Step 1: Using consolidated RAG pipeline...")
        try:
            rag_result = await answer_question(
                question=request.question,
                doc_id=request.doc_id,
                top_k=request.top_k,
            )

            processing_time_ms = int((time.time() - start_time) * 1000)

            response = QueryResponse(
                question=request.question,
                answer=rag_result["answer"],
                context_used=rag_result.get("context_used", 0),
                sources=[
                    {
                        "rank": src.get("rank"),
                        "document_id": src.get("document_id"),
                        "similarity": src.get("similarity"),
                        "preview": src.get("preview", ""),
                        # Citation fields for future frontend support
                        # (additive - existing keys above are unchanged).
                        "filename": src.get("filename", ""),
                        "page": src.get("page", 0),
                        "score": src.get("score"),
                    }
                    for src in rag_result.get("sources", [])
                ],
                processing_time_ms=processing_time_ms,
                status=rag_result.get("status", "success"),
                from_cache=False,
            )

            logger.info(f"[QUERY] ========== QUERY COMPLETE ({processing_time_ms}ms) ==========")
            return response

        except ValueError as e:
            logger.error(f"[QUERY] RAG pipeline error: {str(e)}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid input: {str(e)}",
            )
        except gemini_service.GeminiConfigError as e:
            logger.error(f"[QUERY] AI service not configured: {str(e)[:200]}")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="AI answer service is not configured on the server.",
            ) from e
        except (
            gemini_service.GeminiAuthError,
            gemini_service.GeminiModelError,
            gemini_service.GeminiQuotaError,
        ) as e:
            logger.error(f"[QUERY] AI service configuration/quota error: {str(e)[:200]}")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(e)[:300],
            ) from e
        except gemini_service.GeminiTimeoutError as e:
            logger.error(f"[QUERY] AI service timeout: {str(e)[:200]}")
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="AI answer service timed out, please retry.",
            ) from e
        except gemini_service.GeminiError as e:
            logger.error(f"[QUERY] AI service failure: {str(e)[:200]}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(e)[:300],
            ) from e
        except RuntimeError as e:
            # Vector store / embedding failures.
            logger.error(f"[QUERY] Retrieval backend failure: {str(e)[:200]}")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(e)[:300],
            ) from e

    except Exception as e:
        # Inner handlers already mapped known failures to HTTPException -
        # propagate those unchanged instead of converting to 500.
        if isinstance(e, HTTPException):
            raise
        logger.error(f"[QUERY] Unexpected error: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process query. Error: " + str(e)[:100],
        ) from e


@router.post("/context-only")
async def get_context_only(request: QueryRequest) -> dict:
    """
    Get the FILTERED context for a question without AI answer generation.

    Applies the same RAG_MIN_SIMILARITY relevance gate as /ask and /stream,
    so weak chunks are never presented as authoritative. For no passing
    context returns an explicit no-context result instead of misleading
    sources.
    """
    try:
        from app.services.rag_service import retrieve_relevant

        logger.info(f"Retrieving context for: {request.question[:100]}...")

        gated = await retrieve_relevant(
            question=request.question,
            doc_id=request.doc_id,
            top_k=request.top_k,
        )
        passing = gated["passing"]

        logger.info(
            f"Context retrieved. Passing: {len(passing)}/{len(gated['retrieved'])}"
        )

        return {
            "query": request.question,
            "context_summary": "\n\n".join([c.get("content", "") for c in passing]),
            "retrieved_chunks": passing,
            "total_chunks": len(passing),
            "retrieved_count": len(gated["retrieved"]),
            "applied_threshold": gated["min_similarity"],
            "status": "success" if passing else "no_context",
        }

    except ValueError as e:
        logger.error(f"Validation error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid input: {str(e)}",
        ) from e
    except RuntimeError as e:
        logger.error(f"Vector store failure: {str(e)[:200]}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(e)[:300],
        ) from e

    except Exception as e:
        if isinstance(e, HTTPException):
            raise
        logger.error(f"Error retrieving context: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve context",
        ) from e



@router.post("/stream")
async def stream_question(
    request: QueryRequest,
    db: Session = Depends(get_db),
    user = Depends(get_current_user_optional),
):
    """
    Stream a grounded answer token-by-token (newline-delimited JSON).

    Uses the exact shared RAG stages as /ask: retrieve → relevance gate →
    build_context → grounded prompt → Gemini streaming. No-context streams
    emit metadata + refusal token + done WITHOUT calling Gemini.
    """
    return StreamingResponse(
        stream_query_response(
            question=request.question,
            doc_id=request.doc_id,
            top_k=request.top_k,
        ),
        media_type="application/x-ndjson",
    )


@router.post("/stream-sse")
async def stream_question_sse(
    request: QueryRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Stream a question response using Server-Sent Events (SSE) format (Phase 11).

    This endpoint provides streaming via standard SSE, compatible with
    browser EventSource API for easier frontend integration.

    Streaming Format (SSE):
    ```
    data: {"type": "step", "content": "Generating embeddings..."}
    
    data: {"type": "token", "content": "The"}
    
    data: {"type": "token", "content": " answer"}
    
    data: {"type": "done"}
    ```

    Args:
        request: QueryRequest with question, doc_id, top_k
        db: Database session
        user: Authenticated user

    Returns:
        StreamingResponse in SSE format

    Example Client (JavaScript - EventSource API):
    ```javascript
    const eventSource = new EventSource(
        `/api/query/stream-sse?question=${encodeURIComponent(question)}`
    );
    
    eventSource.onmessage = (event) => {
        const data = JSON.parse(event.data);
        if (data.type === 'token') {
            console.log(data.content);
        } else if (data.type === 'done') {
            eventSource.close();
        }
    };
    
    eventSource.onerror = () => {
        console.error('Streaming failed');
        eventSource.close();
    };
    ```
    """
    try:
        logger.info(f"[SSE] Starting SSE stream for user {user.username}")

        # Phase 9: Validate document ownership (sync lookup - no await)
        if request.doc_id:
            from app.services.document_db_service import get_document_by_id as get_doc_by_id
            doc = get_doc_by_id(db, request.doc_id)
            
            if not doc or doc.user_id != user.id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You do not have permission to query this document",
                )

        return StreamingResponse(
            stream_with_sse_format(
                question=request.question,
                doc_id=request.doc_id,
                top_k=request.top_k,
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[SSE] Streaming error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to stream response",
        ) from e


@router.post("/stream-metadata")
async def get_stream_metadata(
    request: QueryRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """
    Get metadata about what will be streamed (Phase 11).

    Useful for:
    - Showing user what sources will be used
    - Progress indication before streaming
    - Transparency about context

    Args:
        request: QueryRequest
        db: Database session
        user: Authenticated user

    Returns:
        Metadata dict with:
        - chunks_count: int (number of context chunks)
        - sources: list (source previews with confidence)
        - top_confidence: str (highest confidence level)
        - total_context_chars: int (total context size)
        - status: str (ready, no_content, error)
    """
    try:
        logger.info(f"[METADATA] Getting stream metadata for user {user.username}")

        # Phase 9: Validate document ownership (sync lookup - no await)
        if request.doc_id:
            from app.services.document_db_service import get_document_by_id as get_doc_by_id
            doc = get_doc_by_id(db, request.doc_id)
            
            if not doc or doc.user_id != user.id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You do not have permission to query this document",
                )

        metadata = await stream_metadata_context(
            question=request.question,
            doc_id=request.doc_id,
            top_k=request.top_k,
        )

        return metadata

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[METADATA] Error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to get metadata",
        ) from e


@router.post("/stream-token-estimate")
async def estimate_stream_tokens(
    request: QueryRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """
    Estimate token usage for a streaming query (Phase 11).

    Useful for:
    - Cost estimation per query
    - Rate limiting decisions
    - Performance planning

    Args:
        request: QueryRequest
        db: Database session
        user: Authenticated user

    Returns:
        Token estimate dict with:
        - input_tokens: int
        - estimated_output_tokens: int
        - total_estimated: int
        - estimated_cost_usd: float
        - status: str
    """
    try:
        logger.info(f"[TOKENS] Estimating tokens for user {user.username}")

        if request.doc_id:
            from app.services.document_db_service import get_document_by_id as get_doc_by_id
            doc = get_doc_by_id(db, request.doc_id)
            
            if not doc or doc.user_id != user.id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You do not have permission to query this document",
                )

        estimates = await estimate_tokens_in_context(
            question=request.question,
            doc_id=request.doc_id,
            top_k=request.top_k,
        )

        return estimates

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[TOKENS] Error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to estimate tokens",
        ) from e
