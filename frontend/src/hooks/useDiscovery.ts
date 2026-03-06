import { useCallback, useRef, useState } from 'react';
import { startDiscovery, streamProgress } from '../api';
import type { CandidateMatch, ProgressEvent, SeriesIdentity } from '../types';

export type DiscoveryStatus = 'idle' | 'loading' | 'streaming' | 'complete' | 'error';

export interface DiscoveryState {
  status: DiscoveryStatus;
  jobId: string | null;
  stage: string;
  progress: number;
  message: string;
  results: CandidateMatch[];
  seriesIdentity: SeriesIdentity | null;
  events: Array<{
    at: string;
    stage: string;
    message: string;
    progress: number | null;
    partialCount: number;
  }>;
  error: string | null;
}

const INITIAL_STATE: DiscoveryState = {
  status: 'idle',
  jobId: null,
  stage: '',
  progress: 0,
  message: '',
  results: [],
  seriesIdentity: null,
  events: [],
  error: null,
};

export function useDiscovery() {
  const [state, setState] = useState<DiscoveryState>(INITIAL_STATE);
  const closeRef = useRef<(() => void) | null>(null);

  const discover = useCallback(async (url: string, title?: string) => {
    closeRef.current?.();

    setState({ ...INITIAL_STATE, status: 'loading', message: 'Starting discovery...' });

    try {
      const jobId = await startDiscovery(url, title);
      setState((s) => ({ ...s, status: 'streaming', jobId }));

      closeRef.current = streamProgress(
        jobId,
        (event: ProgressEvent) => {
          setState((s) => {
            const next = { ...s };
            if (event.stage !== 'heartbeat') {
              next.stage = event.stage;
              next.message = event.message;
              if (event.progress != null) next.progress = event.progress;
              if (event.partial_results) next.results = event.partial_results;
            }
            next.events = [
              ...s.events,
              {
                at: new Date().toLocaleTimeString(),
                stage: event.stage,
                message: event.message,
                progress: event.progress ?? null,
                partialCount: event.partial_results?.length ?? 0,
              },
            ];
            if (event.stage === 'complete') next.status = 'complete';
            if (event.stage === 'error') {
              next.status = 'error';
              next.error = event.message;
            }
            return next;
          });
        },
        (error) => {
          setState((s) => ({ ...s, status: 'error', error }));
        }
      );
    } catch (err) {
      setState((s) => ({
        ...s,
        status: 'error',
        error: err instanceof Error ? err.message : 'Unknown error',
      }));
    }
  }, []);

  const reset = useCallback(() => {
    closeRef.current?.();
    setState(INITIAL_STATE);
  }, []);

  return { state, discover, reset };
}
