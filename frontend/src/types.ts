export interface SeriesIdentity {
  series_name: string;
  publisher: string;
  document_type: string;
  recurrence: string;
  key_topics: string[];
  naming_patterns: string[];
  date_of_seed: string | null;
}

export interface CandidateMatch {
  url: string;
  title: string;
  date: string | null;
  confidence: number;
  reasoning: string;
  match_method: string;
}

export interface ProgressEvent {
  stage: string;
  message: string;
  progress: number | null;
  partial_results: CandidateMatch[] | null;
}

export interface DiscoverResponse {
  job_id: string;
  seed_url: string;
  series_identity: SeriesIdentity | null;
  results: CandidateMatch[];
  total_links_found: number;
  total_candidates_analyzed: number;
}
