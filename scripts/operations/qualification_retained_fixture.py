"""Bounded retained-corpus controls for the existing disposable HTTP fixture."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import importlib.util
import os
from pathlib import Path
import threading
import time
import uuid

from fastapi import Depends, HTTPException, Query
import httpx
import redis
from sqlalchemy import and_, func, insert, select, text

from app.models.ai_provider_attempt_receipt import AIProviderAttemptReceipt
from app.models.ai_task_run import AITaskRun
from app.models.ai_usage_event import AIUsageEvent
from app.models.item_classification import ItemClassification
from app.models.processing_work import ProcessingWork
from app.schemas.ai import AISettingsUpdate
from app.services.ai_config import apply_ai_settings_update, get_or_create_ai_settings
from app.services.ai_integration import test_ai_connection
from app.services.ai_ops import finish_ai_task_run, queue_ai_task_run, start_ai_task_run
from app.services.authorization import authorization_context_for_user
from app.services.data_access_policy import current_data_policy_revision, update_data_policy_mode
from app.services.connectors.rss import RSSConnector
from app.services.feed_pipeline import upsert_item_from_parsed


class RetainedFixture:
    def __init__(self, fixture):
        self.fixture = fixture
        self.provider_base = None
        self.ingest_feed_id = None
        self.evidence_feed_ids: list[uuid.UUID] = []
        self.owner_id = None
        self.retained_items = 0
        self.active_feed_ids: set[uuid.UUID] = set()
        self.ai_runs: list[uuid.UUID] = []
        self.lock = threading.Lock()

    @contextmanager
    def local_sources(self, repository: Path):
        path = repository / "backend/tests/capacity/workload_support.py"
        spec = importlib.util.spec_from_file_location("qualification_local_sources", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        profile = {"items_per_feed": 4, "provider_delay_seconds": .1, "duration_seconds": 1}
        with module.local_sources(profile) as base:
            self.provider_base = base
            yield

    def seed(self, *, count: int, article_bytes: int, owner_id: uuid.UUID) -> dict:
        if self.retained_items or self.provider_base is None:
            raise HTTPException(409, "Retained qualification controls are unavailable or already seeded")
        fixture = self.fixture
        began = time.monotonic()
        now = datetime.now(timezone.utc)
        with fixture.SessionLocal.begin() as db:
            owner = db.get(fixture.User, owner_id)
            if owner is None or owner.role != "admin" or not owner.is_active:
                raise HTTPException(403, "Synthetic qualification owner is unavailable")
            feeds = [fixture.Feed(name=f"Retained corpus {i}",
                url=f"https://retained-{i}.example/feed.xml", enabled=False,
                handling_label_id=fixture.UNRESTRICTED_HANDLING_LABEL_ID) for i in range(20)]
            ingest = fixture.Feed(name="Qualification controlled ingestion", enabled=True,
                fetch_interval_seconds=3600, next_fetch_at=now + timedelta(hours=1),
                url=f"{self.provider_base}/feed/0", handling_label_id=fixture.UNRESTRICTED_HANDLING_LABEL_ID)
            evidence = [fixture.Feed(name=f"Qualification accepted export evidence {index}", enabled=False,
                url=f"https://qualification.example/evidence-{index}.xml",
                handling_label_id=fixture.UNRESTRICTED_HANDLING_LABEL_ID) for index in range(8)]
            db.add_all([*feeds, ingest, *evidence])
            db.flush()
            self.ingest_feed_id = ingest.id
            self.evidence_feed_ids = [feed.id for feed in evidence]
            self.active_feed_ids.update(self.evidence_feed_ids)
            body = ("Retained defensive research with CVE-2025-12345, ProductX and example.org. "
                    * (article_bytes // 70 + 2))[:article_bytes]
            for start in range(0, count, 1000):
                items, articles, classifications = [], [], []
                for index in range(start, min(count, start + 1000)):
                    identity = uuid.uuid4()
                    # The first feed has three times a peer's population.
                    feed_index = max(0, index % 22 - 2)
                    address = f"https://retained-{feed_index}.example/article/{index}"
                    digest = f"{index + 1:064x}"
                    items.append({"id": identity, "feed_id": feeds[feed_index].id,
                        "source_guid": f"retained-capacity:{index}", "dedupe_key": address,
                        "url": address, "url_domain": f"retained-{feed_index}.example",
                        "title": f"Retained vulnerability research ProductX {index}",
                        "summary": "Synthetic retained evidence for bounded qualification.",
                        "published_at": None if index % 7 == 0 else now - timedelta(minutes=index % 43200),
                        "first_seen_at": now - timedelta(seconds=index % 2_592_000),
                        "content_hash": digest, "status": "content_fetched",
                        "classification_completed_version": 1, "ioc_extraction_state": "completed_empty"})
                    articles.append({"item_id": identity, "final_url": address, "http_status": 200,
                        "text": body, "word_count": len(body.split()), "extraction_method": "synthetic_qualification"})
                    classifications.append({"item_id": identity, "primary_category": "threat",
                        "confidence": 1.0, "source_hash": digest})
                db.execute(insert(fixture.Item), items)
                db.execute(insert(fixture.Article), articles)
                db.execute(insert(ItemClassification), classifications)
            ai = get_or_create_ai_settings(db)
            apply_ai_settings_update(ai, AISettingsUpdate(base_url=self.provider_base,
                model="capacity-local", auto_enrich_new_items=False,
                request_timeout_seconds=5, request_max_retries=0))
        with fixture.SessionLocal() as db:
            update_data_policy_mode(db, mode="enforced", expected_revision=current_data_policy_revision(db),
                                    actor_user_id=owner_id)
            db.commit()
            for table in ("items", "articles", "item_classifications"):
                db.execute(text(f"ANALYZE {table}"))
            db.commit()
        self.retained_items, self.owner_id = count, owner_id
        return {"retained_items": count, "retained_feeds": len(feeds),
                "article_bytes": article_bytes, "feed_skew": "first feed has three times peer items",
                "seed_elapsed_ms": round((time.monotonic() - began) * 1000, 3), "handling_mode": "enforced"}

    def ai(self) -> dict:
        if self.owner_id is None or len(self.ai_runs) >= 180:
            raise HTTPException(409, "Synthetic provider run budget is unavailable or exhausted")
        fixture = self.fixture
        with fixture.SessionLocal() as db:
            run = queue_ai_task_run(db, task_type="connection_test", trigger_source="manual")
            db.commit()
            with self.lock:
                self.ai_runs.append(run.id)
            start_ai_task_run(db, run_id=run.id, worker_name="qualification-controlled-provider")
            db.commit()
            authorization = authorization_context_for_user(db, db.get(fixture.User, self.owner_id))
            result = test_ai_connection(db, task_run_id=run.id, request_authorization=authorization)
            finish_ai_task_run(db, run_id=run.id, status="ready" if result.success else "error")
            db.commit()
            return {"success": result.success}

    def progress(self) -> dict:
        fixture = self.fixture
        with fixture.SessionLocal() as db:
            ingest_total = db.scalar(select(func.count(fixture.Item.id)).where(fixture.Item.feed_id == self.ingest_feed_id))
            ready = db.scalar(select(func.count(fixture.Item.id)).join(fixture.Article,
                fixture.Article.item_id == fixture.Item.id).join(ItemClassification,
                ItemClassification.item_id == fixture.Item.id).where(
                    fixture.Item.feed_id == self.ingest_feed_id,
                    fixture.Item.status == "content_fetched", func.length(fixture.Article.text) > 0,
                    fixture.Item.classification_completed_version == fixture.Item.classification_required_version,
                    fixture.Item.ioc_extraction_state.in_(("completed", "completed_empty")),
                    fixture.Item.tagging_pending.is_(False)))
            observed_feeds = [self.ingest_feed_id, *self.active_feed_ids]
            active_work = and_(ProcessingWork.feed_id.in_(observed_feeds),
                ProcessingWork.status.in_(("waiting", "queued", "running", "retry_wait")))
            pending, oldest = db.execute(select(func.count(ProcessingWork.id), func.min(ProcessingWork.created_at))
                                         .where(active_work)).one()
            work_states = [{"stage": row.stage, "status": row.status, "reason": row.reason,
                            "attempts": row.attempts, "count": row.count}
                for row in db.execute(select(ProcessingWork.stage, ProcessingWork.status, ProcessingWork.reason,
                    ProcessingWork.attempts, func.count().label("count"))
                    .where(ProcessingWork.feed_id.in_(observed_feeds))
                    .group_by(ProcessingWork.stage, ProcessingWork.status, ProcessingWork.reason, ProcessingWork.attempts))]
            unfinished = [{"item_id": str(row.item_id), "stage": row.stage, "status": row.status,
                "reason": row.reason, "attempts": row.attempts,
                "next_retry_at": row.next_retry_at.isoformat() if row.next_retry_at else None,
                "lease_expires_at": row.lease_expires_at.isoformat() if row.lease_expires_at else None}
                for row in db.scalars(select(ProcessingWork).where(active_work).order_by(ProcessingWork.created_at).limit(20))]
            ai_ids = list(self.ai_runs)
            successful_runs = db.scalar(select(func.count(AITaskRun.id)).where(
                AITaskRun.id.in_(ai_ids), AITaskRun.status == "ready")) if ai_ids else 0
            receipts = db.scalar(select(func.count(AIProviderAttemptReceipt.id)).where(
                AIProviderAttemptReceipt.task_run_id_snapshot.in_(ai_ids),
                AIProviderAttemptReceipt.state == "succeeded")) if ai_ids else 0
            usages = db.scalar(select(func.count(AIUsageEvent.id)).where(
                AIUsageEvent.task_run_id_snapshot.in_(ai_ids), AIUsageEvent.success.is_(True))) if ai_ids else 0
            database = db.execute(text("SELECT count(*) FILTER (WHERE state='active') AS active, "
                "count(*) FILTER (WHERE wait_event_type='Lock') AS lock_waiters, "
                "coalesce(max(extract(epoch from(clock_timestamp()-query_start))) "
                "FILTER(WHERE wait_event_type='Lock'),0) AS lock_query_age "
                "FROM pg_stat_activity WHERE datname=current_database()" )).mappings().one()
        queues = ("default", "ingest", "processing", "exports-v1", "ai", "maintenance", "notifications")
        with redis.Redis.from_url(os.environ["REDIS_URL"], socket_connect_timeout=1, socket_timeout=2) as broker:
            lengths = dict(zip(queues, broker.pipeline().llen("default").llen("ingest").llen("processing")
                .llen("exports-v1").llen("ai").llen("maintenance").llen("notifications").execute(), strict=True))
            unacked = broker.hlen("unacked")
        age = max(0, (datetime.now(timezone.utc) - oldest).total_seconds() * 1000) if oldest else 0
        return {"ingested_items": ingest_total, "ingestion_ready": ready,
                "processing_pending": pending, "processing_oldest_age_ms": round(age, 3),
                "processing_work_by_state": work_states, "unfinished_work_sample": unfinished,
                "queue_lengths": lengths, "unacked": unacked,
                "database_active": database["active"], "database_lock_waiters": database["lock_waiters"],
                "lock_waiting_query_age_ms": round(float(database["lock_query_age"]) * 1000, 3),
                "ai_runs": len(ai_ids), "ai_ready": successful_runs, "ai_receipts": receipts, "ai_usage": usages}


def install_capacity_controls(application, require_control, fixture) -> RetainedFixture:
    state = RetainedFixture(fixture)

    @application.post("/__browser__/qualification-retained", dependencies=[Depends(require_control)])
    def retained(owner_id: uuid.UUID, items: int = Query(ge=100, le=100_000),
                 article_bytes: int = Query(default=2048, ge=256, le=8192)):
        return state.seed(count=items, article_bytes=article_bytes, owner_id=owner_id)

    @application.post("/__browser__/qualification-ingest", dependencies=[Depends(require_control)])
    def ingest():
        if state.ingest_feed_id is None:
            raise HTTPException(409, "Synthetic ingestion is not configured")
        # Fetch a controlled RSS document, normalize it with the production
        # connector and persist through its ordinary item-upsert service. The
        # caller then accepts article work through the actual recovery API;
        # publishing legacy tasks as well would create a second admission path.
        with httpx.Client(timeout=5, trust_env=False, follow_redirects=False) as client:
            response = client.get(f"{state.provider_base}/feed/0")
            response.raise_for_status()
            if len(response.content) > 65536:
                raise HTTPException(413, "Controlled RSS fixture exceeded its bound")
        parsed, _ = RSSConnector().poll({"body": response.content}, None)
        identities = []
        with fixture.SessionLocal.begin() as db:
            feed = db.get(fixture.Feed, state.ingest_feed_id)
            for entry in parsed:
                item, _, _ = upsert_item_from_parsed(db, feed, entry)
                identities.append(str(item.id))
            feed.last_fetch_at = datetime.now(timezone.utc)
            feed.next_fetch_at = feed.last_fetch_at + timedelta(hours=1)
        return {"expected_additional_items": len(identities), "item_ids": identities,
                "feed_ids": [str(state.ingest_feed_id)]}

    @application.post("/__browser__/qualification-ai", dependencies=[Depends(require_control)])
    def ai():
        return state.ai()

    @application.get("/__browser__/qualification-capacity-progress", dependencies=[Depends(require_control)])
    def progress():
        return state.progress()

    return state
