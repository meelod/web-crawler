import { useState } from 'react';
import type { CandidateMatch } from '../types';

interface Props {
  result: CandidateMatch;
  index: number;
}

function confidenceColor(c: number): string {
  if (c >= 0.8) return 'bg-green-100 text-green-800';
  if (c >= 0.5) return 'bg-yellow-100 text-yellow-800';
  return 'bg-red-100 text-red-800';
}

function confidenceLabel(c: number): string {
  if (c >= 0.8) return 'High';
  if (c >= 0.5) return 'Medium';
  return 'Low';
}

export function ResultCard({ result, index }: Props) {
  const [expanded, setExpanded] = useState(false);

  return (
    <div className="border border-gray-200 rounded-lg p-4 hover:shadow-sm transition-shadow">
      <div className="flex items-start justify-between gap-3">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-gray-400 text-sm font-mono">#{index + 1}</span>
            <h3 className="text-sm font-semibold text-gray-900 truncate">
              {result.title || 'Untitled Document'}
            </h3>
          </div>
          <a
            href={result.url}
            target="_blank"
            rel="noopener noreferrer"
            className="text-xs text-blue-600 hover:text-blue-800 truncate block mb-2"
          >
            {result.url}
          </a>
          <div className="flex items-center gap-2 flex-wrap">
            {result.date && (
              <span className="px-2 py-0.5 bg-gray-100 text-gray-700 rounded text-xs font-medium">
                {result.date}
              </span>
            )}
            <span className={`px-2 py-0.5 rounded text-xs font-medium ${confidenceColor(result.confidence)}`}>
              {confidenceLabel(result.confidence)} ({Math.round(result.confidence * 100)}%)
            </span>
            <span className="px-2 py-0.5 bg-gray-100 text-gray-500 rounded text-xs">
              {result.match_method}
            </span>
          </div>
        </div>
      </div>

      {result.reasoning && (
        <div className="mt-2">
          <button
            onClick={() => setExpanded(!expanded)}
            className="text-xs text-gray-500 hover:text-gray-700 font-medium"
          >
            {expanded ? 'Hide reasoning' : 'Show reasoning'}
          </button>
          {expanded && (
            <p className="mt-1 text-xs text-gray-600 bg-gray-50 rounded p-2">
              {result.reasoning}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
