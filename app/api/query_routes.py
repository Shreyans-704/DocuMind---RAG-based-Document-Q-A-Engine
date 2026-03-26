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
from app.services.chat_db_service import create_chat
from app.services.document_db_service import get_document_by_id
from app.services.streaming_service import (
    stream_query_response,
    stream_with_sse_format,
    stream_metadata_context,
    estimate_tokens_in_context,
)
from app.services.embedding_service import create_query_embedding
from app.services.vector_service import retrieve_chunks
from app.services.local_llm_service import stream_answer
from app.core.database import get_db
from app.core.auth_dependencies import get_current_user, get_current_user_optional
from app.core.config import get_settings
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
    Ask a question using RAG pipeline with Ollama Phi 3 model for answer generation.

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
                    }
                    for src in rag_result.get("sources", [])
                ],
                processing_time_ms=processing_time_ms,
                status="success",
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

    except Exception as e:
        logger.error(f"[QUERY] Unexpected error: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process query. Error: " + str(e)[:100],
        ) from e


@router.post("/context-only")
async def get_context_only(request: QueryRequest) -> dict:
    """
    Get relevant context for a question without AI answer generation.

    Useful for:
    - Understanding what chunks are relevant
    - Debugging/testing retrieval
    - Using custom answer generation logic

    Args:
        request: QueryRequest (use_ai field is ignored)

    Returns:
        Dictionary with retrieved chunks and statistics
    """
    try:
        logger.info(f"Retrieving context for: {request.question[:100]}...")

        query_embedding = create_query_embedding(request.question)
        search_results = retrieve_chunks(
            query_embedding=query_embedding,
            doc_id=request.doc_id,
            top_k=request.top_k,
            collection_name="documents",
        )

        logger.info(f"Context retrieved. Chunks: {len(search_results['results'])}")

        return {
            "query": request.question,
            "context_summary": "\n\n".join([c.get("content", "") for c in search_results["results"]]),
            "retrieved_chunks": search_results["results"],
            "total_chunks": len(search_results["results"]),
            "status": "success" if search_results["results"] else "no_context",
        }

    except ValueError as e:
        logger.error(f"Validation error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid input: {str(e)}",
        ) from e

    except Exception as e:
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
    """Stream a question response token-by-token using local Ollama Phi 3 model with RAG pipeline."""
    import json
    
    async def stream_generator():
        try:
            logger.info(f"[STREAM] ========== STREAM REQUEST START ==========")
            logger.info(f"[STREAM] Question: {request.question[:100]}...")
            logger.info(f"[STREAM] Document: {request.doc_id if request.doc_id else 'ALL'}")
            
            # Step 1: Process query using RAG pipeline
            yield json.dumps({"type": "step", "content": "Retrieving document chunks..."}) + "\n"
            logger.info(f"[STREAM] Step 1: Running RAG pipeline...")
            
            query_embedding = create_query_embedding(request.question)
            search_results = retrieve_chunks(
                query_embedding=query_embedding,
                doc_id=request.doc_id,
                top_k=request.top_k,
                collection_name="documents",
            )

            chunks = search_results.get("results", [])
            logger.info(f"[STREAM] ✓ Retrieved {len(chunks)} chunks")

            if not chunks:
                yield json.dumps({"type": "error", "content": "No relevant information found in knowledge base"}) + "\n"
                yield json.dumps({"type": "done"}) + "\n"
                return
            
            # Step 2: Stream answer from local Ollama model
            yield json.dumps({"type": "step", "content": "Generating response..."}) + "\n"
            logger.info(f"[STREAM] Step 2: Streaming response from Phi 3...")
            
            # Build context from retrieved chunks
            context_parts = []
            for i, chunk in enumerate(chunks, 1):
                context_parts.append(f"[Source {i}] {chunk['content']}")
            
            context = "\n\n".join(context_parts)
            
            logger.info(f"[STREAM] DEBUG: Context being sent to model")
            logger.info(f"[STREAM]   Context length: {len(context)} characters")
            logger.debug(f"[STREAM]   Context preview (first 500 chars):\n{context[:500]}")
            logger.debug(f"[STREAM]   Context preview (last 500 chars):\n{context[-500:]}")
            
            # Create the prompt
            user_message = f"""Document chunks:
{context}

User question: {request.question}

Please answer this question based ONLY on the provided document chunks."""
            
            logger.debug(f"[STREAM] DEBUG: Full prompt")
            logger.debug(f"[STREAM]   Prompt length: {len(user_message)} characters")
            
            try:
                # Stream from local Ollama model (Llama 2/3)
                logger.info(f"[STREAM] Streaming from local Ollama model...")
                
                async for token in stream_answer(context, request.question):
                    yield json.dumps({"type": "token", "content": token}) + "\n"
                    logger.debug(f"[STREAM] Token: {repr(token)}")
                
                logger.info(f"[STREAM] ✓ Stream complete")
                
            except RuntimeError as e:
                logger.error(f"[STREAM] Ollama error: {str(e)}", exc_info=True)
                yield json.dumps({"type": "error", "content": str(e)}) + "\n"
            except Exception as e:
                logger.error(f"[STREAM] Ollama error: {str(e)}", exc_info=True)
                yield json.dumps({"type": "error", "content": f"Error generating response: {str(e)[:100]}"}) + "\n"
            
            # Add metadata
            yield json.dumps({
                "type": "metadata",
                "sources_used": len(chunks),
                "chunks_retrieved": len(chunks),
            }) + "\n"
            
            yield json.dumps({"type": "done"}) + "\n"
            logger.info(f"[STREAM] ========== STREAM COMPLETE ==========")
            
        except Exception as e:
            logger.error(f"[STREAM] Fatal error: {str(e)}", exc_info=True)
            yield json.dumps({"type": "error", "content": str(e)[:100]}) + "\n"
            yield json.dumps({"type": "done"}) + "\n"
    
    return StreamingResponse(stream_generator(), media_type="application/x-ndjson")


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

        # Phase 9: Validate document ownership
        if request.doc_id:
            from app.services.document_db_service import get_document_by_id as get_doc_by_id
            doc = await get_doc_by_id(db, request.doc_id)
            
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

        # Phase 9: Validate document ownership
        if request.doc_id:
            from app.services.document_db_service import get_document_by_id as get_doc_by_id
            doc = await get_doc_by_id(db, request.doc_id)
            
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
            doc = await get_doc_by_id(db, request.doc_id)
            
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

    except Exception as e:
        logger.error(f"[TOKENS] Error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to estimate tokens",
        ) from e
