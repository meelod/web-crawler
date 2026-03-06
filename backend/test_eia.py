"""Quick test - runs pipeline directly."""
import asyncio
import sys
sys.path.insert(0, ".")

from app.models import DiscoverRequest, ProgressEvent
from app.pipeline.orchestrator import run_discovery


async def main():
    url = sys.argv[1] if len(sys.argv) > 1 else "https://www.eia.gov/totalenergy/data/monthly/"
    title = sys.argv[2] if len(sys.argv) > 2 else None
    print(f"Testing: {url} (title={title})", flush=True)

    queue = asyncio.Queue()
    request = DiscoverRequest(url=url, title=title)

    async def drain_queue():
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=1)
                n = len(event.partial_results) if event.partial_results else 0
                print(f"  [{event.stage}] {event.message} (results={n})", flush=True)
                if event.stage in ("complete", "error"):
                    if event.partial_results:
                        for r in event.partial_results[:15]:
                            print(f"    -> {r.title} | {r.url} | conf={r.confidence}", flush=True)
                    return
            except asyncio.TimeoutError:
                continue

    drain_task = asyncio.create_task(drain_queue())
    result = await run_discovery(request, queue)
    await drain_task

    print(f"\n=== FINAL: {len(result.results)} results ===", flush=True)
    for r in result.results[:20]:
        print(f"  {r.date or 'N/A':10} | {r.confidence:.2f} | {r.title[:60]} | {r.url}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
