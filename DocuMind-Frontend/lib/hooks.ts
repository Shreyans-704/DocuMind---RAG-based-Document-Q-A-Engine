/**
 * Custom React hooks for DocuMind
 * - useStream: Handle streaming responses
 * - useUpload: Handle file uploads
 */

'use client';

import { useState, useCallback } from 'react';
import {
  ChatMessage,
  QueryRequest,
  UploadProgress,
  Document,
} from './types';
import api from './api';

/**
 * Hook for streaming query responses
 */
export function useStream() {
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const stream = useCallback(
    async (request: QueryRequest): Promise<string> => {
      setIsStreaming(true);
      setError(null);
      let fullResponse = '';

      try {
        for await (const event of api.streamQuery(request)) {
          if (event.type === 'token' && event.content) {
            fullResponse += event.content;
          } else if (event.type === 'error') {
            throw new Error(event.content || 'Streaming error');
          }
        }
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Streaming failed';
        setError(message);
        throw err;
      } finally {
        setIsStreaming(false);
      }

      return fullResponse;
    },
    []
  );

  const streamWithCallback = useCallback(
    async (
      request: QueryRequest,
      onToken: (token: string) => void,
      onStep?: (step: string) => void,
      onComplete?: () => void
    ): Promise<void> => {
      setIsStreaming(true);
      setError(null);

      try {
        for await (const event of api.streamQuery(request)) {
          if (event.type === 'token' && event.content) {
            onToken(event.content);
          } else if (event.type === 'step' && event.content && onStep) {
            onStep(event.content);
          } else if (event.type === 'done' && onComplete) {
            onComplete();
          } else if (event.type === 'error') {
            throw new Error(event.content || 'Streaming error');
          }
        }
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Streaming failed';
        setError(message);
        throw err;
      } finally {
        setIsStreaming(false);
      }
    },
    []
  );

  return { stream, streamWithCallback, isStreaming, error };
}

/**
 * Hook for file uploads
 */
export function useUpload() {
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState<Map<string, UploadProgress>>(
    new Map()
  );
  const [error, setError] = useState<string | null>(null);

  const upload = useCallback(
    async (files: FileList | File[]): Promise<Document[]> => {
      setUploading(true);
      setError(null);
      const uploaded: Document[] = [];

      try {
        for (let i = 0; i < files.length; i++) {
          const file = files[i];

          // Update progress for this file
          setProgress((prev) => {
            const newMap = new Map(prev);
            newMap.set(file.name, {
              filename: file.name,
              progress: 0,
              status: 'uploading',
            });
            return newMap;
          });

          const doc = await api.uploadDocument(file);
          uploaded.push(doc);

          // Update progress
          setProgress((prev) => {
            const newMap = new Map(prev);
            newMap.set(file.name, {
              filename: file.name,
              progress: 100,
              status: 'processing',
            });
            return newMap;
          });

          // Poll for processing completion
          let isProcessing = true;
          let attempts = 0;
          while (isProcessing && attempts < 60) {
            await new Promise((resolve) => setTimeout(resolve, 1000));
            const status = await api.getDocument(doc.id);

            if (status.status === 'ready') {
              isProcessing = false;
              setProgress((prev) => {
                const newMap = new Map(prev);
                newMap.set(file.name, {
                  filename: file.name,
                  progress: 100,
                  status: 'complete',
                });
                return newMap;
              });
            } else if (status.status === 'error') {
              isProcessing = false;
              setProgress((prev) => {
                const newMap = new Map(prev);
                newMap.set(file.name, {
                  filename: file.name,
                  progress: 0,
                  status: 'error',
                  error: status.error_message || 'Unknown error',
                });
                return newMap;
              });
            }
            attempts++;
          }
        }
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Upload failed';
        setError(message);
        throw err;
      } finally {
        setUploading(false);
      }

      return uploaded;
    },
    []
  );

  const clearProgress = useCallback(() => {
    setProgress(new Map());
  }, []);

  return { upload, uploading, progress, error, clearProgress };
}

/**
 * Hook for managing chat messages and history
 */
export function useChat(documentId: string | null) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const { streamWithCallback } = useStream();

  const addMessage = useCallback((message: ChatMessage) => {
    setMessages((prev) => [...prev, message]);
  }, []);

  const updateLastUserMessage = useCallback((content: string) => {
    setMessages((prev) => {
      const newMessages = [...prev];
      for (let i = newMessages.length - 1; i >= 0; i--) {
        if (newMessages[i].role === 'user') {
          newMessages[i].content = content;
          break;
        }
      }
      return newMessages;
    });
  }, []);

  const streamMessage = useCallback(
    async (question: string) => {
      if (!documentId) {
        throw new Error('No document selected');
      }

      // Add user message
      const userMessage: ChatMessage = {
        id: `user-${Date.now()}`,
        role: 'user',
        content: question,
        timestamp: Date.now(),
      };
      addMessage(userMessage);

      // Create placeholder for assistant message
      const assistantMessage: ChatMessage = {
        id: `assistant-${Date.now()}`,
        role: 'assistant',
        content: '',
        timestamp: Date.now(),
        streaming: true,
      };
      addMessage(assistantMessage);

      setIsLoading(true);

      try {
        await streamWithCallback(
          { question, doc_id: documentId },
          (token) => {
            // Update the last assistant message
            setMessages((prev) => {
              const newMessages = [...prev];
              const lastIdx = newMessages.length - 1;
              if (lastIdx >= 0 && newMessages[lastIdx].role === 'assistant') {
                newMessages[lastIdx].content += token;
              }
              return newMessages;
            });
          },
          () => {
            // Step indicator - could be used for progress
          },
          () => {
            // Mark streaming complete
            setMessages((prev) => {
              const newMessages = [...prev];
              const lastIdx = newMessages.length - 1;
              if (lastIdx >= 0 && newMessages[lastIdx].role === 'assistant') {
                newMessages[lastIdx].streaming = false;
              }
              return newMessages;
            });
          }
        );
      } catch (err) {
        const errorMessage =
          err instanceof Error ? err.message : 'Failed to stream message';

        setMessages((prev) => {
          const newMessages = [...prev];
          const lastIdx = newMessages.length - 1;
          if (lastIdx >= 0 && newMessages[lastIdx].role === 'assistant') {
            newMessages[lastIdx].error = errorMessage;
            newMessages[lastIdx].streaming = false;
          }
          return newMessages;
        });
      } finally {
        setIsLoading(false);
      }
    },
    [documentId, streamWithCallback, addMessage]
  );

  const clearMessages = useCallback(() => {
    setMessages([]);
  }, []);

  return {
    messages,
    isLoading,
    addMessage,
    streamMessage,
    clearMessages,
    updateLastUserMessage,
  };
}
