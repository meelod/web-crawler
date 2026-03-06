interface LogEvent {
  at: string;
  stage: string;
  message: string;
  progress: number | null;
  partialCount: number;
}

interface Props {
  jobId: string | null;
  events: LogEvent[];
}

export function EventLog({ jobId, events }: Props) {
  if (events.length === 0) return null;

  return (
    <div className="mt-4 border border-gray-200 rounded-lg">
      <div className="px-3 py-2 bg-gray-50 border-b border-gray-200 flex items-center justify-between">
        <span className="text-xs font-semibold text-gray-700">Live Event Log</span>
        <span className="text-xs text-gray-500">job: {jobId ?? 'n/a'}</span>
      </div>
      <div className="max-h-64 overflow-auto p-3 space-y-2 bg-white">
        {events.map((event, idx) => (
          <div key={`${event.at}-${idx}`} className="text-xs text-gray-700 border-b border-gray-100 pb-2">
            <div className="font-medium text-gray-900">
              [{event.at}] {event.stage}
              {event.progress != null ? ` (${Math.round(event.progress * 100)}%)` : ''}
            </div>
            <div>{event.message}</div>
            {event.partialCount > 0 && (
              <div className="text-gray-500">partial results: {event.partialCount}</div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

