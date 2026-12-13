'use client';

import React, { useRef, useEffect, useState } from 'react';
import { ChatMessage } from '../lib/types';

interface ChatUIProps {
  messages: ChatMessage[];
  isLoading: boolean;
  onSendMessage: (message: string) => Promise<void>;
  error?: string | null;
}

export function ChatUI({
  messages,
  isLoading,
  onSendMessage,
  error,
}: ChatUIProps) {
  const [input, setInput] = useState('');
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const [isSending, setIsSending] = useState(false);

  // Auto-scroll to bottom
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();

    if (!input.trim() || isSending) return;

    const message = input.trim();
    setInput('');
    setIsSending(true);

    try {
      await onSendMessage(message);
    } catch (err) {
      console.error('Failed to send message:', err);
    } finally {
      setIsSending(false);
    }
  };

  return (
    <div className='flex flex-col h-[600px] bg-white rounded-2xl border border-gray-200/80 shadow-sm overflow-hidden'>
      {/* Messages container */}
      <div className='flex-1 overflow-y-auto p-4 space-y-4'>
        {messages.length === 0 ? (
          <div className='flex items-center justify-center h-full text-gray-500'>
            <div className='text-center px-4'>
              <p className='text-lg font-semibold text-gray-800'>Ask anything about this document</p>
              <p className='text-sm mt-1'>Try one of these to get started</p>
              <div className='mt-4 flex flex-wrap justify-center gap-2'>
                {['Summarise this document', 'What are the key points?', 'Explain it in simple words'].map((q) => (
                  <button key={q} type='button' onClick={() => onSendMessage(q)}
                    className='rounded-full border border-indigo-200 bg-indigo-50 px-4 py-1.5 text-sm text-indigo-700 hover:bg-indigo-100 transition-colors'>
                    {q}
                  </button>
                ))}
              </div>
            </div>
          </div>
        ) : (
          messages.map((msg) => (
            <div
              key={msg.id}
              className={`flex ${
                msg.role === 'user' ? 'justify-end' : 'justify-start'
              }`}
            >
              <div
                className={`max-w-xs lg:max-w-md xl:max-w-lg px-4 py-2.5 rounded-2xl leading-relaxed ${
                  msg.role === 'user'
                    ? 'bg-gradient-to-br from-indigo-600 to-violet-600 text-white rounded-br-md'
                    : 'bg-slate-100 text-gray-900 rounded-bl-md'
                }`}
              >
                <p className='text-sm break-words whitespace-pre-wrap'>
                  {msg.content}
                </p>

                {/* Error indicator */}
                {msg.error && (
                  <p className='mt-2 text-xs text-red-500'>
                    Error: {msg.error}
                  </p>
                )}

                {/* Metadata */}
                {msg.metadata && (
                  <div className='mt-2 text-xs opacity-75 border-t border-current pt-1'>
                    {msg.metadata.chunks_count && (
                      <p>Sources: {msg.metadata.chunks_count} chunks</p>
                    )}
                    {msg.metadata.processing_time_ms && (
                      <p>
                        Time: {(msg.metadata.processing_time_ms / 1000).toFixed(2)}s
                      </p>
                    )}
                  </div>
                )}

                {/* Streaming indicator */}
                {msg.streaming && (
                  <div className='mt-2 flex items-center gap-1'>
                    <span className='text-xs'>Streaming</span>
                    <span className='flex gap-1'>
                      <span className='w-1 h-1 bg-current rounded-full animate-pulse' />
                      <span className='w-1 h-1 bg-current rounded-full animate-pulse animation-delay-200' />
                      <span className='w-1 h-1 bg-current rounded-full animate-pulse animation-delay-400' />
                    </span>
                  </div>
                )}
              </div>
            </div>
          ))
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* Error display */}
      {error && (
        <div className='mx-4 mb-4 p-3 bg-red-50 border border-red-200 rounded text-sm text-red-700'>
          {error}
        </div>
      )}

      {/* Input form */}
      <form onSubmit={handleSubmit} className='border-t border-gray-200 p-4'>
        <div className='flex gap-2'>
          <input
            type='text'
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder='Ask a question about your document...'
            disabled={isLoading || isSending}
            className='flex-1 px-5 py-3 border border-gray-300 rounded-full focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-transparent disabled:bg-gray-50 disabled:text-gray-500 text-black placeholder-gray-400'
          />
          <button
            type='submit'
            disabled={!input.trim() || isLoading || isSending}
            className='px-6 py-3 bg-indigo-600 text-white font-medium rounded-full hover:bg-indigo-700 disabled:bg-gray-300 disabled:cursor-not-allowed transition-colors'
          >
            {isSending ? 'Sending...' : 'Send'}
          </button>
        </div>
      </form>
    </div>
  );
}
