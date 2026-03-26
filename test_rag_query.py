#!/usr/bin/env python3
"""
Test script for DocuMind RAG query pipeline
Tests hybrid LLM routing (local Ollama vs cloud Gemini)
"""

import requests
import json
import time

def test_rag_query():
    url = 'http://localhost:8000/api/query/ask'
    doc_id = '27e56bb5-303e-4686-a6f7-e91329a5988b'
    
    query_data = {
        'question': 'What are the main differences between MEAN and MERN stacks?',
        'doc_id': doc_id,
        'top_k': 3
    }
    
    print('🔍 Testing RAG Query Pipeline...')
    print(f'📝 Question: {query_data["question"]}')
    print(f'📄 Document ID: {doc_id}\n')
    print('⏳ Calling LLM for answer generation...\n')
    
    try:
        start = time.time()
        response = requests.post(url, json=query_data, timeout=180)
        
        if response.status_code == 200:
            result = response.json()
            elapsed = time.time() - start
            
            print('✅ QUERY SUCCESS!\n')
            print('=' * 70)
            print('ANSWER:')
            print('=' * 70)
            print(result.get('answer', 'No answer'))
            print()
            print('=' * 70)
            print(f'⏱️  Processing Time: {result.get("processing_time_ms")}ms ({elapsed:.1f}s wall time)')
            print(f'📊 Context Chunks Used: {result.get("context_used")} chunks')
            print(f'🎯 Status: {result.get("status")}')
            print(f'💾 From Cache: {result.get("from_cache")}')
            print('=' * 70)
            
            if result.get('sources'):
                print('\n📚 Sources:')
                for i, src in enumerate(result['sources'][:3], 1):
                    print(f"  {i}. Similarity: {src.get('similarity'):.3f}")
                    print(f"     Preview: {src.get('preview', '')[:80]}...")
        else:
            print(f'❌ Query failed: {response.status_code}')
            print(response.text[:800])
    except Exception as e:
        print(f'❌ Error: {str(e)}')
        import traceback
        traceback.print_exc()

if __name__ == '__main__':
    test_rag_query()
