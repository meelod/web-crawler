import type { CandidateMatch } from '../types';
import { ResultCard } from './ResultCard';

interface Props {
  results: CandidateMatch[];
  isComplete: boolean;
}

export function ResultsList({ results, isComplete }: Props) {
  if (results.length === 0 && isComplete) {
    return (
      <div className="text-center py-8 text-gray-500">
        <p className="text-lg">No matching documents found</p>
        <p className="text-sm mt-1">Try a different URL or add a title hint</p>
      </div>
    );
  }

  if (results.length === 0) return null;

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold text-gray-900">
          Discovered Documents
          <span className="text-sm font-normal text-gray-500 ml-2">
            ({results.length} found)
          </span>
        </h2>
      </div>
      <div className="space-y-2">
        {results.map((result, i) => (
          <ResultCard key={result.url} result={result} index={i} />
        ))}
      </div>
    </div>
  );
}
