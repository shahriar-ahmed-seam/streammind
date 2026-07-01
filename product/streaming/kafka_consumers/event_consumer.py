"""
Kafka event consumer – processes user events and updates the online feature store.

Pipeline:
  user-events topic
      ↓
  EventConsumer (this file)
      ↓
  Feature computation
      ↓
  Online Feature Store (Redis)
      ↓
  (optional) Recommendation cache invalidation

This runs as a long-lived service in the background.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import sys
import time
from datetime import datetime
from typing import Any

import structlog
from confluent_kafka import Consumer, KafkaError, KafkaException

from src.features.feature_store import FeatureStoreClient

# ── Structured logging ────────────────────────────────────────────────────────
structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.JSONRenderer(),
    ]
)
log = structlog.get_logger()

BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
USER_EVENTS_TOPIC = os.getenv("KAFKA_USER_EVENTS_TOPIC", "user-events")
CONSUMER_GROUP = os.getenv("KAFKA_CONSUMER_GROUP", "streammind-consumer-group")


class EventConsumer:
    """
    Kafka consumer that processes user events in real-time and
    updates the online feature store to reflect current user state.

    Event handlers:
      watch_movie  → increment watch_count, update trending, invalidate recs
      click_movie  → increment click_count, update trending
      rate_movie   → update avg_rating
      search_movie → log search, update genre preferences
    """

    def __init__(
        self,
        bootstrap_servers: str = BOOTSTRAP_SERVERS,
        group_id: str = CONSUMER_GROUP,
        batch_size: int = 100,
        commit_interval_ms: int = 5000,
    ) -> None:
        self.feature_store = FeatureStoreClient()
        self.batch_size = batch_size
        self.running = False

        self._consumer = Consumer({
            "bootstrap.servers": bootstrap_servers,
            "group.id": group_id,
            "auto.offset.reset": "latest",
            "enable.auto.commit": False,          # Manual commits for reliability
            "max.poll.interval.ms": 300000,
            "session.timeout.ms": 30000,
            "fetch.min.bytes": 1,
            "fetch.max.wait.ms": 500,
        })

        # Graceful shutdown
        signal.signal(signal.SIGTERM, self._shutdown)
        signal.signal(signal.SIGINT, self._shutdown)

    def _shutdown(self, *args) -> None:
        log.info("shutdown_signal_received")
        self.running = False

    def start(self, topics: list[str] = None) -> None:
        """Start consuming messages."""
        if topics is None:
            topics = [USER_EVENTS_TOPIC]

        self._consumer.subscribe(topics, on_assign=self._on_assign)
        self.running = True
        log.info("consumer_started", topics=topics, group=CONSUMER_GROUP)

        events_processed = 0
        last_commit_time = time.time()

        try:
            while self.running:
                msg = self._consumer.poll(timeout=1.0)

                if msg is None:
                    continue

                if msg.error():
                    if msg.error().code() == KafkaError._PARTITION_EOF:
                        log.debug("partition_eof", partition=msg.partition())
                    else:
                        raise KafkaException(msg.error())
                    continue

                # ── Process event ──────────────────────────────────────────
                try:
                    event = json.loads(msg.value().decode("utf-8"))
                    self._process_event(event)
                    events_processed += 1
                except json.JSONDecodeError as e:
                    log.error("json_decode_error", error=str(e), raw=msg.value()[:200])
                except Exception as e:
                    log.error("event_processing_error", error=str(e), event_id=event.get("event_id"))

                # ── Periodic commit ─────────────────────────────────────────
                now = time.time()
                if events_processed % self.batch_size == 0 or \
                        (now - last_commit_time) * 1000 >= commit_interval_ms:
                    self._consumer.commit(asynchronous=True)
                    last_commit_time = now
                    if events_processed % 1000 == 0:
                        log.info("events_processed", count=events_processed)

        finally:
            self._consumer.commit()
            self._consumer.close()
            log.info("consumer_stopped", total_processed=events_processed)

    def _on_assign(self, consumer, partitions) -> None:
        log.info("partitions_assigned", partitions=[p.partition for p in partitions])

    def _process_event(self, event: dict[str, Any]) -> None:
        """Route events to appropriate feature update handlers."""
        event_type = event.get("event_type")
        user_id = event.get("user_id")
        item_id = event.get("item_id")

        if not user_id:
            return

        handlers = {
            "watch_movie":  self._handle_watch,
            "click_movie":  self._handle_click,
            "rate_movie":   self._handle_rate,
            "search_movie": self._handle_search,
        }

        handler = handlers.get(event_type)
        if handler:
            handler(user_id, item_id, event)
        else:
            log.debug("unknown_event_type", event_type=event_type)

    def _handle_watch(
        self,
        user_id: str,
        item_id: str,
        event: dict[str, Any],
    ) -> None:
        """Update features after a watch event."""
        # Increment user watch count
        self.feature_store.increment_user_counter(user_id, "user_watch_count_7d")
        # Update item watch count
        self.feature_store.increment_item_counter(item_id, "movie_watch_count_7d")
        # Update trending score (heavier weight for watch)
        self.feature_store.update_trending_score(item_id, increment=2.0)
        # Invalidate cached recommendations (user behavior changed)
        self.feature_store.invalidate_recommendations(user_id)

        log.debug("watch_processed", user_id=user_id, item_id=item_id)

    def _handle_click(
        self,
        user_id: str,
        item_id: str,
        event: dict[str, Any],
    ) -> None:
        """Update features after a click event."""
        self.feature_store.increment_user_counter(user_id, "user_click_count_24h")
        self.feature_store.increment_item_counter(item_id, "movie_click_rate_24h")
        self.feature_store.update_trending_score(item_id, increment=1.0)

    def _handle_rate(
        self,
        user_id: str,
        item_id: str,
        event: dict[str, Any],
    ) -> None:
        """Update running average rating for user and item."""
        rating = float(event.get("rating", 3.5))

        # Retrieve existing features for rolling average
        user_feats = self.feature_store.get_user_features(user_id)
        item_feats = self.feature_store.get_item_features(item_id)

        # Exponential moving average update: new_avg = 0.9 * old + 0.1 * new
        old_user_avg = float(user_feats.get("user_avg_rating_30d", 3.5))
        old_item_avg = float(item_feats.get("movie_avg_rating", 3.5))

        new_user_avg = 0.9 * old_user_avg + 0.1 * rating
        new_item_avg = 0.9 * old_item_avg + 0.1 * rating

        self.feature_store.set_user_features(user_id, {
            **user_feats,
            "user_avg_rating_30d": round(new_user_avg, 4),
        })
        self.feature_store.set_item_features(item_id, {
            **item_feats,
            "movie_avg_rating": round(new_item_avg, 4),
        })

    def _handle_search(
        self,
        user_id: str,
        item_id: str,
        event: dict[str, Any],
    ) -> None:
        """Track search queries for intent modeling."""
        # If user clicked a search result, treat as a click signal
        clicked_id = event.get("clicked_item_id")
        if clicked_id:
            self.feature_store.increment_item_counter(clicked_id, "movie_click_rate_24h")
            self.feature_store.update_trending_score(clicked_id, increment=0.5)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    consumer = EventConsumer()
    consumer.start()


if __name__ == "__main__":
    main()
