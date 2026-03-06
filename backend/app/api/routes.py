import asyncio
import logging
from uuid import uuid4

from fastapi import APIRouter, Request
from sse_starlette.sse import EventSourceResponse

from app.models import DiscoverRequest, ProgressEvent
from app.pipeline.orchestrator import run_discovery
from app.utils.trace import trace

router = APIRouter()
logger = logging.getLogger(__name__)

jobs: dict[str, dict] = {}


@router.post("/discover")
async def start_discovery(request: DiscoverRequest) -> dict:
    job_id = str(uuid4())
    queue: asyncio.Queue[ProgressEvent] = asyncio.Queue()
    jobs[job_id] = {"queue": queue, "status": "running"}
    trace(f"[api.start] job_id={job_id} url={request.url} title={request.title!r}")
    logger.info("Started job %s for %s", job_id, request.url)

    async def _run() -> None:
        try:
            result = await run_discovery(request, queue)
            jobs[job_id]["result"] = result
            jobs[job_id]["status"] = "complete"
            trace(
                f"[api.run] job_id={job_id} status=complete "
                f"results={len(result.results)} total_links={result.total_links_found} "
                f"candidates={result.total_candidates_analyzed}"
            )
        except Exception as exc:
            await queue.put(
                ProgressEvent(stage="error", message=str(exc))
            )
            jobs[job_id]["status"] = "error"
            trace(f"[api.run] job_id={job_id} status=error error={exc}")

    asyncio.create_task(_run())
    return {"job_id": job_id}


@router.get("/discover/{job_id}/stream")
async def stream_progress(job_id: str, request: Request):
    if job_id not in jobs:
        trace(f"[api.stream] job_id={job_id} not found")
        return {"error": "Job not found"}

    async def event_generator():
        queue = jobs[job_id]["queue"]
        trace(f"[api.stream] connected job_id={job_id}")
        while True:
            if await request.is_disconnected():
                trace(f"[api.stream] disconnected job_id={job_id}")
                break
            try:
                event = await asyncio.wait_for(queue.get(), timeout=30)
            except asyncio.TimeoutError:
                trace(f"[api.stream] heartbeat job_id={job_id}")
                yield {"data": '{"stage":"heartbeat","message":"waiting"}', "event": "progress"}
                continue
            trace(f"[api.stream] job_id={job_id} stage={event.stage} msg={event.message}")
            yield {"data": event.model_dump_json(), "event": "progress"}
            if event.stage in ("complete", "error"):
                trace(f"[api.stream] closing job_id={job_id} final_stage={event.stage}")
                break

    return EventSourceResponse(event_generator())
