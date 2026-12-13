'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { FileUpload } from '../../components';
import { DocumentSelector } from '../../components/DocumentSelector';
import { Document } from '../../lib/types';

export default function UploadPage() {
  const [uploadedDocuments, setUploadedDocuments] = useState<Document[]>([]);
  const [selectedDocument, setSelectedDocument] = useState<Document | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleUploadComplete = (documents: Document[]) => {
    setUploadedDocuments((prev) => [...prev, ...documents]);
    setError(null);
  };

  const handleUploadError = (err: string) => {
    setError(err);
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
              className='px-4 py-1.5 text-sm font-medium rounded-full bg-white text-gray-900 shadow-sm'
            >
              Upload
            </Link>
            <Link
              href='/chat'
              className='px-4 py-1.5 text-sm font-medium rounded-full text-gray-600 hover:text-gray-900'
            >
              Chat
            </Link>
          </nav>
        </div>
      </header>

      {/* Main content */}
      <main className='max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8'>
        <div className='grid grid-cols-1 lg:grid-cols-3 gap-8'>
          {/* Upload section */}
          <div className='lg:col-span-2'>
            <div className='bg-white rounded-2xl border border-gray-200/80 shadow-sm p-6 sm:p-8'>
              <div className='mb-6'>
                <h2 className='text-2xl font-bold tracking-tight text-gray-900'>
                  Chat with your PDF
                </h2>
                <p className='text-sm text-gray-600 mt-2'>
                  Upload a document, then ask anything about it. Answers come
                  from your PDF, with sources.
                </p>
              </div>

              <FileUpload
                onUploadComplete={handleUploadComplete}
                onError={handleUploadError}
              />

              {/* Quick tips */}
              <div className='mt-6 p-4 bg-indigo-50/70 rounded-2xl border border-indigo-100'>
                <h3 className='text-sm font-semibold text-indigo-900'>Tips:</h3>
                <ul className='text-sm text-indigo-800 mt-2 space-y-1'>
                  <li>• Upload PDF documents up to 25MB</li>
                  <li>• You can upload multiple documents at once</li>
                  <li>• Processing typically takes 1-2 minutes per document</li>
                  <li>• Once processed, you can start asking questions</li>
                </ul>
              </div>

              {/* Success message */}
              {uploadedDocuments.length > 0 && !error && (
                <div className='mt-4 p-4 bg-green-50 border border-green-200 rounded-lg'>
                  <p className='text-sm font-medium text-green-900'>
                    ✓ {uploadedDocuments.length} document
                    {uploadedDocuments.length !== 1 ? 's' : ''} uploaded successfully
                  </p>
                  <p className='text-xs text-green-700 mt-1'>
                    Processing will complete shortly. Go to Chat to start asking questions.
                  </p>
                  <Link href='/chat' className='mt-3 inline-block rounded-full bg-indigo-600 px-5 py-2 text-sm font-medium text-white hover:bg-indigo-700 transition-colors'>
                    Start asking questions →
                  </Link>
                </div>
              )}

              {/* Error message */}
              {error && (
                <div className='mt-4 p-4 bg-red-50 border border-red-200 rounded-lg'>
                  <p className='text-sm font-medium text-red-900'>Error</p>
                  <p className='text-sm text-red-700 mt-1'>{error}</p>
                </div>
              )}
            </div>
          </div>

          {/* Sidebar */}
          <div className='lg:col-span-1'>
            <DocumentSelector
              onSelectDocument={setSelectedDocument}
              selectedDocumentId={selectedDocument?.id}
            />

            {/* Info box */}
            <div className='mt-6 bg-white rounded-lg border border-gray-200 shadow-sm p-4'>
              <h3 className='font-semibold text-gray-900'>How it works</h3>
              <ol className='text-sm text-gray-600 mt-3 space-y-2 list-decimal list-inside'>
                <li>Upload a PDF document</li>
                <li>Wait for processing to complete</li>
                <li>Go to Chat and select the document</li>
                <li>Ask questions about the content</li>
                <li>Get AI-powered answers with sources</li>
              </ol>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
