import type { ProgressEvent } from './types';

export async function startDiscovery(
  url: string,
  title?: string
): Promise<string> {
  const resp = await fetch('/api/discover', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url, title: title || null }),
  });
  const data = await resp.json();
  return data.job_id;
}

export function streamProgress(
  jobId: string,
  onEvent: (event: ProgressEvent) => void,
  onError: (error: string) => void
): () => void {
  const es = new EventSource(`/api/discover/${jobId}/stream`);

  es.addEventListener('progress', (e) => {
    try {
      const event: ProgressEvent = JSON.parse(e.data);
      onEvent(event);
      if (event.stage === 'complete' || event.stage === 'error') {
        es.close();
      }
    } catch (err) {
      console.error('Failed to parse SSE event', err);
    }
  });

  es.onerror = () => {
    onError('Connection lost');
    es.close();
  };

  return () => es.close();
}
