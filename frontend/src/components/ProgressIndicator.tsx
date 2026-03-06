const STAGES = [
  { key: 'crawling', label: 'Crawling' },
  { key: 'filtering', label: 'Filtering' },
  { key: 'analyzing_seed', label: 'Analyzing Seed' },
  { key: 'matching', label: 'Matching' },
  { key: 'aggregating', label: 'Aggregating' },
  { key: 'complete', label: 'Complete' },
];

interface Props {
  stage: string;
  progress: number;
  message: string;
}

export function ProgressIndicator({ stage, progress, message }: Props) {
  const currentIdx = STAGES.findIndex((s) => s.key === stage);

  return (
    <div className="space-y-3">
      {/* Stage pills */}
      <div className="flex gap-1.5 flex-wrap">
        {STAGES.map((s, i) => {
          let color = 'bg-gray-200 text-gray-500';
          if (i < currentIdx) color = 'bg-green-100 text-green-700';
          if (i === currentIdx && stage !== 'complete') color = 'bg-blue-100 text-blue-700';
          if (stage === 'complete' && s.key === 'complete') color = 'bg-green-100 text-green-700';
          return (
            <span key={s.key} className={`px-2.5 py-1 rounded-full text-xs font-medium ${color}`}>
              {s.label}
            </span>
          );
        })}
      </div>

      {/* Progress bar */}
      <div className="w-full bg-gray-200 rounded-full h-2">
        <div
          className="bg-blue-600 h-2 rounded-full transition-all duration-500"
          style={{ width: `${Math.round(progress * 100)}%` }}
        />
      </div>

      {/* Message */}
      <p className="text-sm text-gray-600">{message}</p>
    </div>
  );
}
