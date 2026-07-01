"""
Event Ingestion Service – receives user events via REST, publishes to Kafka.
"""

from __future__ import annotations

import logging
import os
from uuid import uuid4

import uvicorn
from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware

from streaming.kafka_producers.event_producer import EventProducer
from services.recommendation_service.schemas import EventRequest, EventResponse

logger = logging.getLogger(__name__)

app = FastAPI(
    title="StreamMind Ultra – Event Service",
    description="Real-time user event ingestion → Kafka",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["POST", "GET"],
    allow_headers=["*"],
)

_producer: EventProducer = None


def get_producer() -> EventProducer:
    global _producer
    if _producer is None:
        _producer = EventProducer()
    return _producer


@app.post("/events", response_model=EventResponse, status_code=status.HTTP_202_ACCEPTED)
async def ingest_event(event: EventRequest):
    """
    Ingest a user interaction event.

    Accepted event types:
    - watch_movie
    - click_movie
    - rate_movie
    - search_movie

    Events are published to Kafka asynchronously. The response is
    returned immediately after the message is buffered (not after delivery).
    """
    if event.event_type not in ("watch_movie", "click_movie", "rate_movie", "search_movie"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unknown event_type: {event.event_type}",
        )

    event_id = str(uuid4())

    metadata = {**event.metadata}
    if event.rating is not None:
        metadata["rating"] = event.rating
    if event.watch_duration_sec is not None:
        metadata["watch_duration_sec"] = event.watch_duration_sec
    if event.query is not None:
        metadata["query"] = event.query
    if event.session_id is not None:
        metadata["session_id"] = event.session_id

    try:
        producer = get_producer()
        producer.produce_event(
            user_id=event.user_id,
            event_type=event.event_type,
            item_id=event.item_id,
            metadata={**metadata, "event_id": event_id},
        )
    except Exception as e:
        logger.error("Failed to publish event: %s", e)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Event stream unavailable",
        )

    return EventResponse(status="accepted", event_id=event_id)


@app.get("/health")
async def health():
    return {"status": "healthy", "service": "event-service"}


if __name__ == "__main__":
    uvicorn.run("services.event_service.main:app", host="0.0.0.0", port=8001, reload=False)
