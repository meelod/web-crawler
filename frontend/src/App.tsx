import { SearchForm } from './components/SearchForm';
import { ProgressIndicator } from './components/ProgressIndicator';
import { ResultsList } from './components/ResultsList';
import { EventLog } from './components/EventLog';
import { useDiscovery } from './hooks/useDiscovery';

function App() {
  const { state, discover, reset } = useDiscovery();
  const isActive = state.status === 'loading' || state.status === 'streaming';

  return (
    <div className="min-h-screen bg-gray-50">
      <div className="max-w-3xl mx-auto px-4 py-8">
        {/* Header */}
        <div className="mb-8">
          <h1 className="text-2xl font-bold text-gray-900">Sieve</h1>
          <p className="text-sm text-gray-500 mt-1">
            Discover all versions of a recurring document or report
          </p>
        </div>

        {/* Search */}
        <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6 mb-6">
          <SearchForm onSubmit={discover} disabled={isActive} />
        </div>

        {/* Progress */}
        {state.status !== 'idle' && (
          <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6 mb-6">
            <ProgressIndicator
              stage={state.stage}
              progress={state.progress}
              message={state.message}
            />
            <EventLog jobId={state.jobId} events={state.events} />
          </div>
        )}

        {/* Error */}
        {state.status === 'error' && (
          <div className="bg-red-50 border border-red-200 rounded-xl p-4 mb-6">
            <p className="text-sm text-red-700">{state.error}</p>
            <button
              onClick={reset}
              className="mt-2 text-sm text-red-600 hover:text-red-800 font-medium"
            >
              Try again
            </button>
          </div>
        )}

        {/* Results */}
        {state.results.length > 0 && (
          <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
            <ResultsList results={state.results} isComplete={state.status === 'complete'} />
          </div>
        )}

        {state.status === 'complete' && state.results.length === 0 && (
          <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
            <ResultsList results={[]} isComplete={true} />
          </div>
        )}

        {/* Reset button */}
        {state.status === 'complete' && (
          <div className="mt-4 text-center">
            <button
              onClick={reset}
              className="text-sm text-gray-500 hover:text-gray-700 font-medium"
            >
              Start new search
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

export default App;
