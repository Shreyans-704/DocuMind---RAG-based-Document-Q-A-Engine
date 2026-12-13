'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import { ChatUI, DocumentSelector } from '../../components';
import { useChat } from '../../lib/hooks';
import { Document } from '../../lib/types';
import api from '../../lib/api';

export default function ChatPage() {
  const [selectedDocument, setSelectedDocument] = useState<Document | null>(null);
  const { messages, isLoading, streamMessage, clearMessages } = useChat(
    selectedDocument?.doc_id || null
  );
  const [error, setError] = useState<string | null>(null);
  const [isReady, setIsReady] = useState(false);

  useEffect(() => {
    if (!selectedDocument) return;

    const checkStatus = async () => {
      try {
        const doc = await api.getDocument(selectedDocument.id);
        setIsReady(doc.status === 'ready');
      } catch {
        setIsReady(false);
      }
    };

    // Only run once when document selected
    checkStatus();

  }, [selectedDocument]);

  const handleSelectDocument = (doc: Document | null) => {
    setSelectedDocument(doc);
    clearMessages();
    setError(null);
  };

  const handleSendMessage = async (message: string) => {
    if (!selectedDocument || !isReady) {
      setError('Please select a ready document');
      return;
    }

    try {
      setError(null);
      await streamMessage(message);
    } catch (err) {
      const errorMsg = err instanceof Error ? err.message : 'Failed to send message';
      setError(errorMsg);
    }
  };

  return (
    <div className='min-h-screen bg-gradient-to-br from-slate-50 via-indigo-50 to-violet-100'>
      {/* Header */}
      <header className='sticky top-0 z-10 bg-white/80 backdrop-blur border-b border-gray-200/70'>
        <div className='max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-3.5 flex justify-between items-center'>
          <div className='flex items-center gap-3'>
            <span className='grid h-10 w-10 place-items-center rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 text-lg font-bold text-white shadow-sm'>D</span>
            <div>
              <h1 className='text-xl font-bold tracking-tight text-gray-900 leading-tight'>DocuMind</h1>
              <p className='text-xs text-gray-500'>AI-Powered Document Q&A</p>
            </div>
          </div>
          <nav className='flex gap-1 rounded-full bg-gray-100 p-1'>
            <Link
              href='/upload'
              className='px-4 py-1.5 text-sm font-medium rounded-full text-gray-600 hover:text-gray-900'
            >
              Upload
            </Link>
            <Link
              href='/chat'
              className='px-4 py-1.5 text-sm font-medium rounded-full bg-white text-gray-900 shadow-sm'
            >
              Chat
            </Link>
          </nav>
        </div>
      </header>

      {/* Main content */}
      <main className='max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8'>
        {!selectedDocument ? (
          // No document selected
          <div className='max-w-2xl mx-auto'>
            <div className='bg-white rounded-2xl border border-gray-200/80 shadow-sm p-12 text-center'>
              <svg
                className='mx-auto h-16 w-16 text-gray-400'
                fill='none'
                stroke='currentColor'
                viewBox='0 0 24 24'
              >
                <path
                  strokeLinecap='round'
                  strokeLinejoin='round'
                  strokeWidth={2}
                  d='M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z'
                />
              </svg>

              <h2 className='mt-4 text-2xl font-bold text-gray-900'>
                No document selected
              </h2>
              <p className='mt-2 text-gray-600'>
                Select a document from the sidebar to start asking questions.
              </p>

              <div className='mt-8 w-full max-w-xs mx-auto'>
                <DocumentSelector
                  onSelectDocument={handleSelectDocument}
                  selectedDocumentId={null}
                />
              </div>

              <Link
                href='/upload'
                className='mt-6 inline-block px-6 py-2.5 bg-indigo-600 text-white font-medium rounded-full hover:bg-indigo-700 transition-colors'
              >
                Upload a document
              </Link>
            </div>
          </div>
        ) : !isReady ? (
          // Document is being processed
          <div className='max-w-2xl mx-auto'>
            <div className='bg-white rounded-2xl border border-gray-200/80 shadow-sm p-8'>
              <div className='text-center'>
                <div className='inline-block'>
                  <div className='animate-spin h-12 w-12 text-blue-600'>
                    <svg
                      className='h-12 w-12'
                      fill='none'
                      stroke='currentColor'
                      viewBox='0 0 24 24'
                    >
                      <path
                        strokeLinecap='round'
                        strokeLinejoin='round'
                        strokeWidth={2}
                        d='M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15'
                      />
                    </svg>
                  </div>
                </div>

                <h2 className='mt-4 text-xl font-bold text-gray-900'>
                  Processing {selectedDocument.original_filename}
                </h2>
                <p className='mt-2 text-gray-600'>
                  This usually takes 1-2 minutes. We&apos;ll automatically refresh when ready.
                </p>
              </div>

              <div className='mt-6 text-sm text-gray-600 text-center'>
                <p>Current status: <span className='font-medium'>{selectedDocument.status}</span></p>
              </div>
            </div>
          </div>
        ) : (
          // Chat interface
          <div className='grid grid-cols-1 lg:grid-cols-4 gap-8'>
            {/* Chat section */}
            <div className='lg:col-span-3'>
              <ChatUI
                messages={messages}
                isLoading={isLoading}
                onSendMessage={handleSendMessage}
                error={error}
              />
            </div>

            {/* Sidebar */}
            <div className='lg:col-span-1 space-y-6'>
              {/* Document info */}
              <div className='bg-white rounded-2xl border border-gray-200/80 shadow-sm p-5'>
                <h3 className='font-semibold text-gray-900 truncate'>
                  {selectedDocument.original_filename}
                </h3>
                <div className='mt-2 space-y-1 text-xs text-gray-600'>
                  <p>
                    <span className='font-medium'>Size:</span>{' '}
                    {(selectedDocument.file_size / 1024 / 1024).toFixed(2)} MB
                  </p>
                  {selectedDocument.page_count && (
                    <p>
                      <span className='font-medium'>Pages:</span>{' '}
                      {selectedDocument.page_count}
                    </p>
                  )}
                  <p>
                    <span className='font-medium'>Status:</span>{' '}
                    <span className='text-green-600'>Ready</span>
                  </p>
                </div>

                <button
                  onClick={() => {
                    handleSelectDocument(null);
                    clearMessages();
                  }}
                  className='mt-4 w-full px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 rounded transition-colors'
                >
                  Change document
                </button>
              </div>

              {/* Document selector */}
              <DocumentSelector
                onSelectDocument={handleSelectDocument}
                selectedDocumentId={selectedDocument?.id}
              />

              {/* Tips */}
              <div className='bg-indigo-50/70 rounded-2xl border border-indigo-100 p-5'>
                <h3 className='font-semibold text-indigo-900 text-sm'>Tips</h3>
                <ul className='text-xs text-indigo-800 mt-2 space-y-1'>
                  <li>• Ask specific questions</li>
                  <li>• Reference page numbers or sections</li>
                  <li>• Ask follow-up questions</li>
                  <li>• Sources are shown in responses</li>
                </ul>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
