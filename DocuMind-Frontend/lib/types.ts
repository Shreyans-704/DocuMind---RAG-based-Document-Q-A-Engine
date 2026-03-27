/**
 * Type definitions for DocuMind API
 * Interfaces for requests, responses, and streaming events
 */

// Auth types
export interface AuthResponse {
  access_token: string;
  token_type: string;
}

export interface LoginRequest {
  username: string;
  password: string;
}

export interface RegisterRequest {
  username: string;
  email: string;
  password: string;
}

// Document types
export interface Document {
  id: string;
  doc_id: string;
  filename: string;
  original_filename: string;
  file_size: number;
  upload_date: string;
  status: 'processing' | 'ready' | 'error';
  page_count?: number;
  error_message?: string;
}

export interface DocumentsResponse {
  documents: Document[];
  total: number;
}

// Query/Chat types
export interface QueryRequest {
  question: string;
  doc_id: string;
  top_k?: number;
}

export interface QueryResponse {
  question: string;
  answer: string;
  context_used: number;
  sources: Array<{
    rank: number;
    confidence: number;
    content_preview: string;
  }>;
  processing_time_ms: number;
}

// Streaming types
export interface StreamingEvent {
  type: 'step' | 'token' | 'error' | 'done';
  content?: string;
}

export interface StreamMetadataRequest {
  question: string;
  document_id: string;
  top_k?: number;
}

export interface StreamMetadataResponse {
  chunks_count: number;
  sources: Array<{
    rank: number;
    confidence: number;
    content_preview: string;
  }>;
  top_confidence: number;
  total_context_chars: number;
  context_preview: string;
  status: 'ready' | 'no_content' | 'error';
}

export interface TokenEstimateRequest {
  question: string;
  document_id: string;
  top_k?: number;
}

export interface TokenEstimateResponse {
  input_tokens: number;
  estimated_output_tokens: number;
  total_estimated: number;
  estimated_cost_usd: number;
  model: string;
  pricing: {
    input_cost_per_1k: number;
    output_cost_per_1k: number;
  };
  status: 'success' | 'error';
}

// Chat types
export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: number;
  streaming?: boolean;
  error?: string;
  metadata?: {
    chunks_count?: number;
    processing_time_ms?: number;
  };
}

export interface UploadProgress {
  filename: string;
  progress: number;
  status: 'uploading' | 'processing' | 'complete' | 'error';
  error?: string;
}
