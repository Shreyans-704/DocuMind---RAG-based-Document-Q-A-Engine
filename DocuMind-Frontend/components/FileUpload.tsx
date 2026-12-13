'use client';

import React, { useState, useRef } from 'react';
import { useUpload } from '../lib/hooks';
import { Document } from '../lib/types';

interface FileUploadProps {
  onUploadComplete?: (documents: Document[]) => void;
  onError?: (error: string) => void;
}

export function FileUpload({ onUploadComplete, onError }: FileUploadProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [dragActive, setDragActive] = useState(false);
  const { upload, uploading, progress, error } = useUpload();

  const handleFiles = async (files: FileList) => {
    try {
      const documents = await upload(files);
      onUploadComplete?.(documents);
      fileInputRef.current?.form?.reset();
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Upload failed';
      onError?.(message);
    }
  };

  const handleDrag = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === 'dragenter' || e.type === 'dragover') {
      setDragActive(true);
    } else if (e.type === 'dragleave') {
      setDragActive(false);
    }
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);

    const files = e.dataTransfer.files;
    if (files && files.length > 0) {
      handleFiles(files);
    }
  };

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.currentTarget.files;
    if (files && files.length > 0) {
      handleFiles(files);
    }
  };

  const handleClick = () => {
    fileInputRef.current?.click();
  };

  return (
    <div className='w-full max-w-2xl mx-auto'>
      <div
        onDragEnter={handleDrag}
        onDragLeave={handleDrag}
        onDragOver={handleDrag}
        onDrop={handleDrop}
        className={`relative rounded-2xl border-2 border-dashed transition-all duration-200 ${
          dragActive
            ? 'border-indigo-500 bg-indigo-50 scale-[1.01]'
            : 'border-gray-300 bg-slate-50/60 hover:border-indigo-300 hover:bg-indigo-50/40'
        }`}
      >
        <button
          type='button'
          onClick={handleClick}
          className='w-full px-8 py-12 text-center cursor-pointer'
          disabled={uploading}
        >
          <input
            ref={fileInputRef}
            type='file'
            onChange={handleChange}
            multiple
            accept='.pdf'
            disabled={uploading}
            className='hidden'
            title='Select PDF files to upload'
          />

          <div className='space-y-2'>
            <svg
              className='mx-auto h-12 w-12 text-indigo-500'
              stroke='currentColor'
              fill='none'
              viewBox='0 0 48 48'
            >
              <path
                d='M28 8H12a4 4 0 00-4 4v24a4 4 0 004 4h24a4 4 0 004-4V20m-14-12v16m0 0l-4-4m4 4l4-4'
                strokeWidth={2}
                strokeLinecap='round'
                strokeLinejoin='round'
              />
            </svg>

            <p className='text-lg font-semibold text-gray-700'>
              {uploading ? 'Uploading...' : 'Drag and drop your PDF here'}
            </p>
            <p className='text-sm text-gray-500'>or</p>
            <span className='inline-block rounded-full bg-indigo-600 px-5 py-2 text-sm font-medium text-white'>
              Browse files
            </span>
            <p className='text-xs text-gray-400'>PDF only · up to 25MB per file</p>
          </div>
        </button>
      </div>

      {/* Progress display */}
      {progress.size > 0 && (
        <div className='mt-4 space-y-2'>
          {Array.from(progress.entries()).map(([filename, item]) => (
            <div key={filename} className='rounded-xl bg-slate-50 border border-gray-100 p-3'>
              <div className='flex items-center justify-between'>
                <div className='flex-1'>
                  <p className='text-sm font-medium text-gray-900'>
                    {filename}
                  </p>
                  <p className='text-xs text-gray-600'>{item.status}</p>
                </div>
                <div className='ml-4 w-24'>
                  <div className='h-2 w-full bg-gray-200 rounded-full'>
                    <div
                      className='h-full bg-indigo-600 rounded-full transition-all'
                      style={{ width: `${item.progress}%` }}
                    />
                  </div>
                </div>
              </div>
              {item.error && (
                <p className='mt-2 text-xs text-red-600'>{item.error}</p>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Error message */}
      {error && (
        <div className='mt-4 rounded-xl bg-red-50 border border-red-100 p-3'>
          <p className='text-sm text-red-700'>{error}</p>
        </div>
      )}
    </div>
  );
}
