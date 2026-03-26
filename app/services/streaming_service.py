"""
Streaming service for DocuMind.
Provides real-time token streaming from local Ollama Phi 3 model for ChatGPT-like UX.

Phase 11: Streaming responses for better user experience.
Phase 12: Ollama integration for local LLM streaming.
"""

import logging
import asyncio
from typing import AsyncGenerator, Dict, Optional, List
from app.core.config import get_settings
from app.services.embedding_service import create_query_embedding
from app.services.vector_service import retrieve_chunks
from app.services.local_llm_service import stream_answer

logger = logging.getLogger(__name__)


def _rerank_by_similarity(chunks: List[Dict]) -> List[Dict]:
    """
    Rerank chunks by similarity score (descending - highest first).
    
    Args:
        chunks: List of retrieved chunks with similarity_score field
        
    Returns:
        Reranked list (highest similarity first)
    """
    try:
        sorted_chunks = sorted(
            chunks,
            key=lambda x: x.get("similarity_score", 0),
            reverse=True
        )
        
        for idx, chunk in enumerate(sorted_chunks, 1):
            chunk["rank"] = idx
            
        logger.info(f"Reranked {len(sorted_chunks)} chunks. "
                   f"Score range: {sorted_chunks[-1]['similarity_score']:.2%} - {sorted_chunks[0]['similarity_score']:.2%}")
        return sorted_chunks
        
    except Exception as e:
        logger.error(f"Error reranking chunks: {str(e)}")
        return chunks


def _format_context_enhanced(chunks: List[Dict]) -> tuple:
    """
    Format retrieved chunks into context for AI prompt.
    
    Args:
        chunks: List of retrieved chunks
        
    Returns:
        Tuple of (formatted_context, chunk_summaries)
    """
    if not chunks:
        return "", []

    context_parts = []
    chunk_summaries = []

    for chunk in chunks:
        content = chunk.get("content", "")
        rank = chunk.get("rank", "?")
        score = chunk.get("similarity_score", 0)
        
        # Format: Source [Rank] (Confidence: XX%): Content...
        source_header = f"[Source {rank} - Confidence: {score:.0%}]"
        context_parts.append(f"{source_header}\n{content}")
        
        chunk_summaries.append({
            "rank": rank,
            "confidence": f"{score:.0%}",
            "preview": content[:100] + "..." if len(content) > 100 else content
        })

    formatted_context = "\n\n".join(context_parts)
    return formatted_context, chunk_summaries


async def stream_query_response(
    question: str,
    doc_id: Optional[str] = None,
    top_k: int = 5,
) -> AsyncGenerator[str, None]:
    """
    Stream a query response token-by-token from Ollama Phi 3 model.
    
    This is the core streaming function that:
    1. Retrieves context from vector DB
    2. Sends to Ollama in streaming mode
    3. Yields tokens as they arrive
    
    Each line in the stream is a JSON object:
    ```json
    {"type": "token", "content": "The"}
    {"type": "token", "content": " answer"}
    {"type": "done"}
    ```
    
    Args:
        question: User's question
        doc_id: Optional document filter
        top_k: Number of chunks to retrieve
        
    Yields:
        JSON-formatted streaming events
        
    Raises:
        ValueError: If question is invalid
        RuntimeError: If processing fails
    """
    import json
    
    try:
        if not question or not isinstance(question, str):
            raise ValueError("Question must be a non-empty string")
        
        if top_k < 1 or top_k > 5:
            raise ValueError("top_k must be between 1 and 5")
        
        # Step 1: Generate embedding and retrieve context
        logger.info("[STREAM] Step 1: Generating query embedding...")
        yield json.dumps({"type": "step", "content": "Generating embeddings..."}) + "\n"
        
        query_embedding = create_query_embedding(question)
        
        logger.info("[STREAM] Step 2: Retrieving similar chunks...")
        yield json.dumps({"type": "step", "content": "Retrieving context from knowledge base..."}) + "\n"
        
        search_results = retrieve_chunks(
            query_embedding=query_embedding,
            doc_id=doc_id,
            top_k=top_k,
            collection_name="documents",
        )
        
        retrieved_chunks = search_results.get("results", [])
        logger.info(f"[STREAM] Retrieved {len(retrieved_chunks)} chunks")
        
        if not retrieved_chunks:
            logger.warning("[STREAM] No relevant chunks found")
            yield json.dumps({"type": "error", "content": "No relevant information found in knowledge base"}) + "\n"
            yield json.dumps({"type": "done"}) + "\n"
            return
        
        # Step 2: Rerank and format context
        logger.info("[STREAM] Step 3: Processing context...")
        ranked_chunks = _rerank_by_similarity(retrieved_chunks)
        context_text, chunk_summaries = _format_context_enhanced(ranked_chunks)
        
        yield json.dumps({"type": "step", "content": "Generating response..."}) + "\n"
        
        # Step 3: Stream from Ollama Phi 3
        logger.info("[STREAM] Step 4: Starting Ollama streaming...")
        
        try:
            async for token in stream_answer(context_text, question):
                yield json.dumps({"type": "token", "content": token}) + "\n"
                logger.debug(f"[STREAM] Streamed token: {repr(token)}")
            
            logger.info(f"[STREAM] Streaming complete")
            yield json.dumps({"type": "done"}) + "\n"
            
        except RuntimeError as e:
            logger.error(f"[STREAM] Ollama error: {str(e)}")
            yield json.dumps({"type": "error", "content": str(e)}) + "\n"
            yield json.dumps({"type": "done"}) + "\n"
        
    except ValueError as e:
        logger.error(f"[STREAM] Validation error: {str(e)}")
        import json
        yield json.dumps({"type": "error", "content": str(e)}) + "\n"
        yield json.dumps({"type": "done"}) + "\n"
    except Exception as e:
        logger.error(f"[STREAM] Streaming error: {str(e)}", exc_info=True)
        import json
        yield json.dumps({"type": "error", "content": f"Streaming failed: {str(e)}"}) + "\n"
        yield '{"type": "done"}\n'


async def stream_metadata_context(
    question: str,
    doc_id: Optional[str] = None,
    top_k: int = 5,
) -> Dict:
    """
    Get metadata about the context that will be used for streaming.
    
    Useful for:
    - Showing user what documents/chunks are being used
    - Displaying sources
    - UI progress indication
    
    Args:
        question: User's question
        doc_id: Optional document filter
        top_k: Number of chunks to retrieve
        
    Returns:
        Dict with metadata:
        {
            "chunks_count": int,
            "sources": [
                {
                    "rank": int,
                    "confidence": str,
                    "preview": str
                }
            ],
            "top_confidence": str,
            "total_context_chars": int
        }
    """
    try:
        logger.info("[METADATA] Gathering context metadata...")
        
        # Generate embedding
        query_embedding = create_query_embedding(question)
        
        # Search chunks
        search_results = retrieve_chunks(
            query_embedding=query_embedding,
            doc_id=doc_id,
            top_k=top_k,
            collection_name="documents",
        )
        
        chunks = search_results.get("results", [])
        
        if not chunks:
            return {
                "chunks_count": 0,
                "sources": [],
                "top_confidence": "N/A",
                "total_context_chars": 0,
                "status": "no_content"
            }
        
        # Rerank and format
        ranked_chunks = _rerank_by_similarity(chunks)
        context_text, chunk_summaries = _format_context_enhanced(ranked_chunks)
        
        return {
            "chunks_count": len(ranked_chunks),
            "sources": chunk_summaries,
            "top_confidence": f"{ranked_chunks[0]['similarity_score']:.0%}",
            "total_context_chars": len(context_text),
            "status": "ready"
        }
        
    except Exception as e:
        logger.error(f"[METADATA] Error gathering metadata: {str(e)}")
        return {
            "chunks_count": 0,
            "sources": [],
            "top_confidence": "N/A",
            "total_context_chars": 0,
            "status": "error",
            "error": str(e)
        }


async def stream_with_sse_format(
    question: str,
    doc_id: Optional[str] = None,
    top_k: int = 5,
) -> AsyncGenerator[str, None]:
    """
    Stream response in Server-Sent Events (SSE) format.
    
    Compatible with browser EventSource API:
    ```javascript
    const eventSource = new EventSource(
        '/api/query/stream-sse?question=What+is+AI'
    );
    eventSource.onmessage = (event) => {
        const data = JSON.parse(event.data);
        console.log(data.content);
    };
    eventSource.onerror = () => eventSource.close();
    ```
    
    Args:
        question: User's question
        doc_id: Optional document filter
        top_k: Number of chunks to retrieve
        
    Yields:
        SSE-formatted event strings
    """
    logger.info("[SSE] Starting SSE streaming...")
    
    try:
        async for token_line in stream_query_response(
            question=question,
            doc_id=doc_id,
            top_k=top_k,
        ):
            # SSE format: data: {json}\n\n
            import json
            event_data = json.loads(token_line.strip())
            yield f"data: {json.dumps(event_data)}\n\n"
            
    except Exception as e:
        logger.error(f"[SSE] Streaming error: {str(e)}")
        import json
        yield f"data: {json.dumps({'type': 'error', 'content': str(e)})}\n\n"


async def estimate_tokens_in_context(
    question: str,
    doc_id: Optional[str] = None,
    top_k: int = 5,
) -> Dict:
    """
    Estimate token counts for a query (useful for cost estimation).
    
    Args:
        question: User's question
        doc_id: Optional document filter
        top_k: Number of chunks to retrieve
        
    Returns:
        Dict with token estimates:
        {
            "input_tokens": int,
            "estimated_output_tokens": int,
            "total_estimated": int,
            "estimated_cost_usd": float
        }
    """
    try:
        from tiktoken import encoding_for_model
        
        # Get tokenizer (use gpt-3.5-turbo encoding as approximation)
        encoding = encoding_for_model("gpt-3.5-turbo")
        
        # Get context metadata
        metadata = await stream_metadata_context(question, doc_id, top_k)
        
        if metadata["status"] == "error":
            return {
                "status": "error",
                "error": metadata.get("error", "Unknown error")
            }
        
        # Estimate tokens
        context_chars = metadata["total_context_chars"]
        
        # Rough estimate: ~4 chars per token
        context_tokens = len(encoding.encode(question)) + (context_chars // 4)
        
        # Estimate output tokens (max 1000 tokens per response)
        estimated_output = 400  # Average response
        
        total_tokens = context_tokens + estimated_output
        
        # NOTE: Using local Ollama Phi 3 - Zero API cost
        # This function is DEPRECATED. See app/services/local_llm_service.py
        total_cost = 0.0  # Local inference = $0.00
        
        return {
            "input_tokens": context_tokens,
            "estimated_output_tokens": estimated_output,
            "total_estimated": total_tokens,
            "estimated_cost_usd": round(total_cost, 8),
            "status": "success"
        }
        
    except Exception as e:
        logger.error(f"[TOKENS] Error estimating tokens: {str(e)}")
        return {
            "status": "error",
            "error": str(e)
        }
