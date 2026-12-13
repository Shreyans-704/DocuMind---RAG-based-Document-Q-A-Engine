'use client';

import React, { useEffect, useState } from 'react';
import { Document } from '../lib/types';
import api from '../lib/api';

interface DocumentSelectorProps {
  onSelectDocument: (document: Document | null) => void;
  selectedDocumentId?: string | null;
}

export function DocumentSelector({
  onSelectDocument,
  selectedDocumentId,
}: DocumentSelectorProps) {
  const [documents, setDocuments] = useState<Document[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchDocuments = async () => {
    setLoading(true);
    setError(null);

    try {
      const response = await api.getDocuments();
      setDocuments(response.documents);
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to load documents';
      console.error('[DocumentSelector] Error fetching documents:', err);
      setError(message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchDocuments();
  }, []);

  const handleDelete = async (documentId: string) => {
    if (!window.confirm('Are you sure you want to delete this document?')) {
      return;
    }

    try {
      await api.deleteDocument(documentId);
      setDocuments((prev) => prev.filter((d) => d.id !== documentId));
      if (selectedDocumentId === documentId) {
        onSelectDocument(null);
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Delete failed';
      setError(message);
    }
  };

  if (loading) {
    return (
      <div className='p-4 text-center text-gray-600'>Loading documents...</div>
    );
  }

  return (
    <div className='bg-white rounded-2xl border border-gray-200/80 shadow-sm overflow-hidden'>
      <div className='border-b border-gray-200 p-4'>
        <h3 className='font-semibold text-gray-900'>Your Documents</h3>
        <p className='text-sm text-gray-600 mt-1'>{documents.length} documents</p>
      </div>

      {error && (
        <div className='m-4 p-3 bg-red-50 border border-red-200 rounded text-sm text-red-700'>
          {error}
        </div>
      )}

      {documents.length === 0 ? (
        <div className='p-4 text-center text-gray-500'>
          <p className='text-sm'>No documents uploaded yet</p>
        </div>
      ) : (
        <div className='divide-y divide-gray-200'>
          {documents.map((doc) => (
            <div
              key={doc.id}
              onClick={() => onSelectDocument(doc)}
              className={`p-4 cursor-pointer transition-colors ${
                selectedDocumentId === doc.id ? 'bg-indigo-50/70' : 'hover:bg-slate-50'
              }`}
            >
              <div className='flex items-start gap-3'>
                <input
                  type='radio'
                  name='document'
                  value={doc.id}
                  checked={selectedDocumentId === doc.id}
                  onChange={() => onSelectDocument(doc)}
                  className='mt-1 cursor-pointer'
                  title={`Select ${doc.original_filename}`}
                />
                <div className='flex-1 min-w-0'>
                  <p className='font-medium text-gray-900 truncate'>
                    {doc.original_filename}
                  </p>
                  <p className='text-xs text-gray-600 mt-1'>
                    {(doc.file_size / 1024 / 1024).toFixed(2)} MB •{' '}
                    {doc.page_count && `${doc.page_count} pages`}
                  </p>
                  <div className='flex items-center gap-2 mt-2'>
                    <span
                      className={`inline-block px-2 py-1 rounded text-xs font-medium ${
                        doc.status === 'ready'
                          ? 'bg-green-100 text-green-800'
                          : doc.status === 'processing'
                          ? 'bg-yellow-100 text-yellow-800'
                          : 'bg-red-100 text-red-800'
                      }`}
                    >
                      {doc.status}
                    </span>
                  </div>
                  {doc.error_message && (
                    <p className='text-xs text-red-600 mt-2'>
                      Error: {doc.error_message}
                    </p>
                  )}
                </div>
                <button
                  onClick={(e) => { e.stopPropagation(); handleDelete(doc.id); }}
                  className='px-2 py-1 text-xs text-gray-400 hover:text-red-600 hover:bg-red-50 rounded-full transition-colors'
                >
                  Delete
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      <div className='border-t border-gray-200 p-4'>
        <button
          onClick={fetchDocuments}
          className='w-full px-4 py-2 text-sm font-medium text-indigo-600 hover:bg-indigo-50 rounded-full transition-colors'
        >
          Refresh
        </button>
      </div>
    </div>
  );
}
