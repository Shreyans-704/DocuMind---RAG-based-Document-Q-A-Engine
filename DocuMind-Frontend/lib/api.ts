/**
 * API client for DocuMind backend
 * Handles authentication, file uploads, queries, and streaming
 */

import {
  QueryRequest,
  QueryResponse,
  StreamingEvent,
  StreamMetadataRequest,
  StreamMetadataResponse,
  TokenEstimateRequest,
  TokenEstimateResponse,
  Document,
  DocumentsResponse,
  AuthResponse,
} from './types';

function resolveApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL;

  if (configured && configured.trim() !== '') {
    return configured.trim().replace(/\/$/, '');
  }

  // In production a missing NEXT_PUBLIC_API_URL must fail clearly instead of
  // silently talking to localhost (which breaks deployed frontends and
  // hides misconfiguration).
  if (process.env.NODE_ENV === 'production') {
    throw new Error(
      'NEXT_PUBLIC_API_URL is not configured. ' +
        'Set NEXT_PUBLIC_API_URL to your backend URL (e.g. https://<backend>.onrender.com) ' +
        'in your Vercel / hosting environment variables.'
    );
  }

  if (typeof window !== 'undefined') {
    const host = window.location.hostname;
    const isLocalhost = host === 'localhost' || host === '127.0.0.1';
    if (!isLocalhost) {
      throw new Error(
        `NEXT_PUBLIC_API_URL is not configured and the app is served from "${host}". ` +
          'Set NEXT_PUBLIC_API_URL to your backend URL instead of falling back to localhost.'
      );
    }
  }

  // Development-only fallback (localhost). Warn loudly so it is never
  // mistaken for a production configuration.
  console.warn(
    'NEXT_PUBLIC_API_URL is not set - falling back to http://localhost:8000 (development only).'
  );
  return 'http://localhost:8000';
}

const API_BASE_URL = resolveApiBaseUrl();

export function getApiBaseUrl(): string {
  return API_BASE_URL;
}

class DocuMindAPI {
  private baseURL: string;
  private token: string | null = null;

  constructor(baseURL: string = API_BASE_URL) {
    this.baseURL = baseURL;
    this.loadToken();
  }

  /**
   * Load token from localStorage (client-side only)
   */
  private loadToken(): void {
    if (typeof window !== 'undefined') {
      this.token = localStorage.getItem('auth_token');
    }
  }

  /**
   * Save token to localStorage
   */
  private saveToken(token: string): void {
    this.token = token;
    if (typeof window !== 'undefined') {
      localStorage.setItem('auth_token', token);
    }
  }

  /**
   * Clear token from localStorage
   */
  clearToken(): void {
    this.token = null;
    if (typeof window !== 'undefined') {
      localStorage.removeItem('auth_token');
    }
  }

  /**
   * Get authorization headers
   */
  private getHeaders(includeAuth: boolean = true, multipart: boolean = false): HeadersInit {
    const headers: HeadersInit = {};

    if (!multipart) {
      headers['Content-Type'] = 'application/json';
    }

    if (includeAuth && this.token) {
      headers['Authorization'] = `Bearer ${this.token}`;
    }

    return headers;
  }

  /**
   * Generic fetch wrapper with error handling
   */
  private async fetch<T>(
    endpoint: string,
    options: RequestInit = {}
  ): Promise<T> {
    const url = `${this.baseURL}${endpoint}`;
    
    // Only add Content-Type for requests with a body
    const includeContentType = options.body !== undefined;
    
    const response = await fetch(url, {
      ...options,
      headers: {
        ...(includeContentType && !options.body?.toString().startsWith('------') ? 
          { 'Content-Type': 'application/json' } : {}),
        ...(this.token ? { 'Authorization': `Bearer ${this.token}` } : {}),
        ...(options.headers || {}),
      },
    });

    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(
        error.detail || error.message || `API Error: ${response.status}`
      );
    }

    return response.json() as Promise<T>;
  }

  // ============ Auth ============

  async login(email: string, password: string): Promise<AuthResponse> {
    const formData = new FormData();
    formData.append('username', email);
    formData.append('password', password);

    const response = await fetch(`${this.baseURL}/api/auth/login`, {
      method: 'POST',
      body: formData,
    });

    if (!response.ok) {
      throw new Error('Login failed');
    }

    const data = await response.json();
    this.saveToken(data.access_token);
    return data;
  }

  async register(
    username: string,
    email: string,
    password: string
  ): Promise<AuthResponse> {
    const response = await fetch(`${this.baseURL}/api/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, email, password }),
    });

    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || 'Registration failed');
    }

    const data = await response.json();
    this.saveToken(data.access_token);
    return data;
  }

  // ============ Documents ============

  async uploadDocument(file: File): Promise<Document> {
    const formData = new FormData();
    formData.append('file', file);

    const response = await fetch(`${this.baseURL}/api/documents/upload`, {
      method: 'POST',
      headers: this.getHeaders(true, true) as Record<string, string>,
      body: formData,
    });

    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(
        error.detail || error.message || 'Upload failed'
      );
    }

    return response.json();
  }

  async getDocuments(): Promise<DocumentsResponse> {
    return this.fetch<DocumentsResponse>('/api/documents/');
  }

  async getDocument(id: string): Promise<Document> {
    return this.fetch<Document>(`/api/documents/${id}`);
  }

  async deleteDocument(id: string): Promise<{ message: string }> {
    return this.fetch(`/api/documents/${id}`, {
      method: 'DELETE',
    });
  }

  // ============ Queries ============

  async askQuestion(request: QueryRequest): Promise<QueryResponse> {
    return this.fetch<QueryResponse>('/api/query/ask', {
      method: 'POST',
      body: JSON.stringify(request),
    });
  }

  // ============ Streaming ============

  async *streamQuery(
    request: QueryRequest
  ): AsyncGenerator<StreamingEvent, void, unknown> {
    const response = await fetch(`${this.baseURL}/api/query/stream`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(request),
    });

    if (!response.ok) {
      throw new Error('Stream failed');
    }

    const reader = response.body?.getReader();
    if (!reader) {
      throw new Error('No response body');
    }

    const decoder = new TextDecoder();
    let buffer = '';

    try {
      while (true) {
        const { done, value } = await reader.read();

        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');

        // Keep the last incomplete line in the buffer
        buffer = lines.pop() || '';

        for (const line of lines) {
          if (line.trim()) {
            try {
              const event = JSON.parse(line) as StreamingEvent;
              yield event;
            } catch {
              console.error('Failed to parse event:', line);
            }
          }
        }
      }
    } finally {
      reader.releaseLock();
    }
  }

  async streamQuerySSE(
    request: QueryRequest,
    onMessage: (event: StreamingEvent) => void
  ): Promise<void> {
    const response = await fetch(`${this.baseURL}/api/query/stream-sse`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(request),
    });

    if (!response.ok) {
      throw new Error('Stream SSE failed');
    }

    const reader = response.body?.getReader();
    if (!reader) {
      throw new Error('No response body');
    }

    const decoder = new TextDecoder();
    let buffer = '';

    try {
      while (true) {
        const { done, value } = await reader.read();

        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');

        buffer = lines.pop() || '';

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            try {
              const jsonStr = line.substring(6);
              const event = JSON.parse(jsonStr) as StreamingEvent;
              onMessage(event);
            } catch {
              console.error('Failed to parse SSE event:', line);
            }
          }
        }
      }
    } finally {
      reader.releaseLock();
    }
  }

  async getStreamMetadata(
    request: StreamMetadataRequest
  ): Promise<StreamMetadataResponse> {
    return this.fetch<StreamMetadataResponse>(
      '/api/query/stream-metadata',
      {
        method: 'POST',
        body: JSON.stringify(request),
      }
    );
  }

  async estimateTokens(
    request: TokenEstimateRequest
  ): Promise<TokenEstimateResponse> {
    return this.fetch<TokenEstimateResponse>(
      '/api/query/stream-token-estimate',
      {
        method: 'POST',
        body: JSON.stringify(request),
      }
    );
  }
}

// Create singleton instance (only in browser to prevent build issues)
export const api = typeof window !== 'undefined' ? new DocuMindAPI() : ({} as DocuMindAPI);
export default api;
