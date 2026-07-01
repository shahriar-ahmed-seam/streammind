"""
Simulate realistic user event streams for StreamMind Ultra.

Generates Kafka-compatible events:
  - watch_movie   (high frequency)
  - click_movie   (medium frequency)
  - rate_movie    (low frequency)
  - search_movie  (medium frequency)

Events are published to Kafka or saved to JSONL for offline testing.

Usage:
  python generate_events.py --num-events 100000
  python generate_events.py --mode kafka --num-events 50000
  python generate_events.py --mode file  --num-events 100000
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import random
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

PROCESSED_DIR = Path(__file__).parent.parent / "datasets" / "processed"
OUTPUT_DIR = Path(__file__).parent.parent / "datasets" / "events"

# Realistic user behaviour distribution
EVENT_WEIGHTS = {
    "watch_movie":  0.45,
    "click_movie":  0.30,
    "rate_movie":   0.10,
    "search_movie": 0.15,
}

SEARCH_QUERIES = [
    "action thriller 2020", "comedy family", "sci fi classic",
    "romance drama", "documentary history", "horror new",
    "animation kids", "crime mystery", "war epic", "indie film",
]


def load_entity_ids() -> tuple[list[str], list[str]]:
    """Load user and movie IDs from processed data."""
    try:
        users = pd.read_parquet(PROCESSED_DIR / "users.parquet")["user_id"].tolist()
        movies = pd.read_parquet(PROCESSED_DIR / "movies.parquet")["movie_id"].tolist()
        logger.info("Loaded %d users and %d movies", len(users), len(movies))
    except FileNotFoundError:
        # Fallback: generate synthetic IDs
        logger.warning("Processed data not found — using synthetic IDs")
        users = [str(i) for i in range(1, 1001)]
        movies = [str(i) for i in range(1, 3884)]
    return users, movies


def make_event(
    user_id: str,
    movie_id: str,
    event_type: str,
    session_id: str,
    ts: datetime,
) -> dict[str, Any]:
    """Construct a single user event payload."""
    event: dict[str, Any] = {
        "event_id": str(uuid.uuid4()),
        "user_id": user_id,
        "event_type": event_type,
        "session_id": session_id,
        "timestamp": ts.isoformat(),
    }

    if event_type == "watch_movie":
        # Simulate variable watch duration (1–120 min)
        event["item_id"] = movie_id
        event["watch_duration_sec"] = random.randint(60, 7200)
        event["completed"] = random.random() > 0.4

    elif event_type == "click_movie":
        event["item_id"] = movie_id
        event["source"] = random.choice(
            ["homepage", "recommendation", "trending", "search_results"]
        )

    elif event_type == "rate_movie":
        event["item_id"] = movie_id
        # Ratings follow a slightly positive-skewed distribution
        event["rating"] = random.choices(
            [1, 2, 3, 4, 5],
            weights=[0.05, 0.10, 0.20, 0.35, 0.30],
        )[0]

    elif event_type == "search_movie":
        event["query"] = random.choice(SEARCH_QUERIES)
        # May or may not interact with a result
        if random.random() > 0.3:
            event["clicked_item_id"] = movie_id

    return event


def generate_events(
    num_events: int,
    users: list[str],
    movies: list[str],
    start_time: datetime | None = None,
    time_span_days: int = 30,
) -> list[dict[str, Any]]:
    """
    Generate a chronologically ordered list of user events.
    
    Simulation logic:
    - Users follow sessions (3–10 events/session)
    - Inter-event delay follows exponential distribution
    - Repeating users have higher probability (power-law user distribution)
    """
    if start_time is None:
        start_time = datetime.utcnow() - timedelta(days=time_span_days)

    events = []
    event_types = list(EVENT_WEIGHTS.keys())
    event_probs = list(EVENT_WEIGHTS.values())

    # Power-law user sampling (few heavy users, many light users)
    user_weights = [1 / (i + 1) for i in range(len(users))]
    w_sum = sum(user_weights)
    user_weights = [w / w_sum for w in user_weights]

    # Pre-sample heavy users (top-20% of users produce ~80% of events)
    popular_movies = random.sample(movies, min(200, len(movies)))

    current_time = start_time
    total_sec = time_span_days * 86400
    time_step_mean = total_sec / num_events

    session_id = str(uuid.uuid4())
    session_events = 0
    max_session_events = random.randint(3, 10)

    for _ in range(num_events):
        user_id = random.choices(users, weights=user_weights, k=1)[0]
        event_type = random.choices(event_types, weights=event_probs, k=1)[0]

        # 30% chance to pick a popular (trending) movie
        movie_id = (
            random.choice(popular_movies)
            if random.random() < 0.30
            else random.choice(movies)
        )

        event = make_event(user_id, movie_id, event_type, session_id, current_time)
        events.append(event)

        # Advance time
        delta = random.expovariate(1.0 / time_step_mean)
        current_time += timedelta(seconds=max(1, delta))

        # Session management
        session_events += 1
        if session_events >= max_session_events:
            session_id = str(uuid.uuid4())
            session_events = 0
            max_session_events = random.randint(3, 10)
            # Longer gap between sessions
            current_time += timedelta(minutes=random.randint(5, 120))

    logger.info("Generated %d events", len(events))
    return events


def publish_to_kafka(events: list[dict[str, Any]], bootstrap_servers: str) -> None:
    """Publish events to Kafka with rate limiting."""
    try:
        from confluent_kafka import Producer
    except ImportError:
        logger.error("confluent-kafka not installed. Install with: pip install confluent-kafka")
        return

    producer = Producer({"bootstrap.servers": bootstrap_servers})
    topic = os.getenv("KAFKA_USER_EVENTS_TOPIC", "user-events")

    def delivery_report(err, msg):
        if err:
            logger.error("Message delivery failed: %s", err)

    sent = 0
    for event in events:
        producer.produce(
            topic=topic,
            key=event["user_id"].encode(),
            value=json.dumps(event).encode(),
            callback=delivery_report,
        )
        sent += 1
        if sent % 1000 == 0:
            producer.poll(0)
            logger.info("Published %d / %d events", sent, len(events))
            time.sleep(0.1)  # Rate limit

    producer.flush()
    logger.info("All %d events published to Kafka topic '%s'", sent, topic)


def save_to_file(events: list[dict[str, Any]], output_file: Path) -> None:
    """Save events as newline-delimited JSON (JSONL)."""
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as f:
        for event in events:
            f.write(json.dumps(event) + "\n")
    logger.info("Saved %d events to %s", len(events), output_file)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate simulated user events")
    parser.add_argument("--num-events", type=int, default=100_000,
                        help="Number of events to generate")
    parser.add_argument("--mode", choices=["kafka", "file", "both"], default="file",
                        help="Output mode")
    parser.add_argument("--kafka-servers", default=os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"))
    parser.add_argument("--output-file", default=str(OUTPUT_DIR / "simulated_events.jsonl"))
    parser.add_argument("--time-span-days", type=int, default=30,
                        help="Time span in days to simulate")
    args = parser.parse_args()

    logger.info("=== StreamMind Ultra – Event Generator ===")
    logger.info("Mode: %s | Events: %d | Span: %d days",
                args.mode, args.num_events, args.time_span_days)

    users, movies = load_entity_ids()
    events = generate_events(
        num_events=args.num_events,
        users=users,
        movies=movies,
        time_span_days=args.time_span_days,
    )

    if args.mode in ("file", "both"):
        save_to_file(events, Path(args.output_file))

    if args.mode in ("kafka", "both"):
        publish_to_kafka(events, args.kafka_servers)

    logger.info("=== Event generation complete ===")


if __name__ == "__main__":
    main()
