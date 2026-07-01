"""
Kafka event producer – publishes user interaction events to Kafka.

Used by:
  - The event service API (real events from users)
  - The event generator script (simulation)
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from typing import Any, Optional
from uuid import uuid4

from confluent_kafka import Producer
from confluent_kafka.admin import AdminClient, NewTopic

logger = logging.getLogger(__name__)

BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
USER_EVENTS_TOPIC = os.getenv("KAFKA_USER_EVENTS_TOPIC", "user-events")
FEATURE_UPDATES_TOPIC = os.getenv("KAFKA_FEATURE_UPDATES_TOPIC", "feature-updates")


class EventProducer:
    """
    Thread-safe Kafka producer for StreamMind user events.

    Features:
      - Automatic topic creation
      - Message delivery callbacks for monitoring
      - Idempotent delivery (exactly-once semantics)
      - Key-based partitioning by user_id for ordering guarantees
    """

    def __init__(
        self,
        bootstrap_servers: str = BOOTSTRAP_SERVERS,
        config_overrides: Optional[dict] = None,
    ) -> None:
        config = {
            "bootstrap.servers": bootstrap_servers,
            "enable.idempotence": True,
            "acks": "all",
            "retries": 5,
            "retry.backoff.ms": 100,
            "compression.type": "lz4",
            "linger.ms": 5,
            "batch.size": 65536,
            "statistics.interval.ms": 0,
        }
        if config_overrides:
            config.update(config_overrides)

        self._producer = Producer(config)
        self._ensure_topics()

    def _ensure_topics(self) -> None:
        """Create Kafka topics if they don't exist."""
        admin = AdminClient({"bootstrap.servers": BOOTSTRAP_SERVERS})
        topics = [
            NewTopic(USER_EVENTS_TOPIC, num_partitions=6, replication_factor=1),
            NewTopic(FEATURE_UPDATES_TOPIC, num_partitions=3, replication_factor=1),
        ]
        fs = admin.create_topics(topics, validate_only=False)
        for topic, f in fs.items():
            try:
                f.result()
                logger.info("Topic '%s' created.", topic)
            except Exception as e:
                # AlreadyExists is expected
                if "TOPIC_ALREADY_EXISTS" not in str(e):
                    logger.warning("Topic %s: %s", topic, e)

    def _delivery_callback(self, err: Any, msg: Any) -> None:
        if err:
            logger.error(
                "Message delivery failed | topic=%s error=%s",
                msg.topic(), err
            )
        else:
            logger.debug(
                "Delivered | topic=%s partition=%d offset=%d",
                msg.topic(), msg.partition(), msg.offset()
            )

    def produce_event(
        self,
        user_id: str,
        event_type: str,
        item_id: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        """
        Publish a single user event to Kafka.

        Args:
            user_id:    User identifier (used as partition key)
            event_type: One of: watch_movie, click_movie, rate_movie, search_movie
            item_id:    Movie ID (optional for search events)
            metadata:   Additional event payload (rating, duration, etc.)
        """
        event = {
            "event_id": str(uuid4()),
            "user_id": user_id,
            "event_type": event_type,
            "item_id": item_id,
            "timestamp": datetime.utcnow().isoformat(),
            **(metadata or {}),
        }

        self._producer.produce(
            topic=USER_EVENTS_TOPIC,
            key=user_id.encode("utf-8"),
            value=json.dumps(event).encode("utf-8"),
            on_delivery=self._delivery_callback,
        )
        self._producer.poll(0)  # Trigger delivery callbacks without blocking

    def produce_feature_update(self, feature_update: dict[str, Any]) -> None:
        """
        Publish a pre-computed feature update to the feature-updates topic.
        Consumed by the feature service to update the online store.
        """
        self._producer.produce(
            topic=FEATURE_UPDATES_TOPIC,
            key=feature_update.get("entity_id", "").encode("utf-8"),
            value=json.dumps(feature_update).encode("utf-8"),
            on_delivery=self._delivery_callback,
        )
        self._producer.poll(0)

    def flush(self, timeout: float = 10.0) -> int:
        """Flush all buffered messages. Returns number of undelivered messages."""
        return self._producer.flush(timeout=timeout)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.flush()
