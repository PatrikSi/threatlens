"""Maintain exact daily counts per feed and status.

Backfill with writers stopped. SHARE ROW EXCLUSIVE protects the backfill even
if an old writer is still running. All changes roll back with their source.
"""

from alembic import op
import sqlalchemy as sa

revision = "0133_stats_rollups"
down_revision = "0132_credential_age"
branch_labels = depends_on = None

_DAY = "(coalesce(published_at, first_seen_at) AT TIME ZONE 'UTC')::date"
_KEY = "feed_id, day, status"
_EVENTS = {
    "insert": ("NEW TABLE AS added", ("added",)),
    "update": ("OLD TABLE AS removed NEW TABLE AS added", ("removed", "added")),
    "delete": ("OLD TABLE AS removed", ("removed",)),
}


def _trigger(event, transition_tables, sources, schema):
    # Transition tables let COPY, cascades and bulk maintenance collapse an
    # entire statement to sorted net changes. Ignore observations belonging to
    # deleted feeds, because the FK cascades away their complete cache.
    rows = " UNION ALL ".join(
        f"SELECT feed_id, {_DAY} AS day, status, {1 if name == 'added' else -1} AS delta FROM {name}"
        for name in sources
    )
    function = f"stats_items_{event}"
    op.execute(f"""
        CREATE FUNCTION {function}() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, {schema}, pg_temp AS $$
        DECLARE
            bucket record;
            claimed uuid[];
            remaining bigint;
        BEGIN
            FOR bucket IN
                SELECT {_KEY}, SUM(delta) AS change
                FROM ({rows}) AS changes
                WHERE EXISTS (SELECT FROM feeds WHERE id = changes.feed_id)
                GROUP BY {_KEY}
                HAVING SUM(delta) <> 0
                ORDER BY {_KEY}
            LOOP
                -- Feed jobs touch multiple buckets over multiple statements.
                -- Never wait on another writer's cache fragment. Atomically
                -- replace only the fragments claimed here with their sum plus
                -- this statement's signed delta. Locked and uncommitted rows
                -- contribute independently, even if either writer rolls back.
                SELECT array_agg(fragment), coalesce(sum(item_count), 0) + bucket.change
                INTO claimed, remaining
                FROM (
                    SELECT fragment, item_count FROM stats_item_buckets
                     WHERE (feed_id, day, status) = (bucket.feed_id, bucket.day, bucket.status)
                     ORDER BY fragment LIMIT 8 FOR UPDATE SKIP LOCKED
                ) AS available;
                IF claimed IS NULL THEN
                    INSERT INTO stats_item_buckets ({_KEY}, item_count)
                    VALUES (bucket.feed_id, bucket.day, bucket.status, remaining);
                ELSE
                    -- Reuse the primary key for ordinary increments. Replacing
                    -- it on every write amplifies index churn in long imports.
                    IF remaining <> 0 THEN
                        UPDATE stats_item_buckets SET item_count = remaining
                         WHERE (feed_id, day, status, fragment)
                             = (bucket.feed_id, bucket.day, bucket.status, claimed[1]);
                        claimed := claimed[2:];
                    END IF;
                    IF cardinality(claimed) > 0 THEN
                        DELETE FROM stats_item_buckets
                         WHERE (feed_id, day, status) = (bucket.feed_id, bucket.day, bucket.status)
                           AND fragment = ANY(claimed);
                    END IF;
                END IF;
            END LOOP;
            RETURN NULL;
        END
        $$;
    """)
    op.execute(f"""
        CREATE TRIGGER {function} AFTER {event} ON items
        REFERENCING {transition_tables}
        FOR EACH STATEMENT EXECUTE FUNCTION {function}();
    """)


def upgrade():
    op.execute("LOCK TABLE items IN SHARE ROW EXCLUSIVE MODE")
    op.create_table(
        "stats_item_buckets",
        sa.Column("feed_id", sa.Uuid, sa.ForeignKey("feeds.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("day", sa.Date, primary_key=True),
        sa.Column("status", sa.String(32), primary_key=True),
        sa.Column("fragment", sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("item_count", sa.BigInteger, nullable=False),
        sa.CheckConstraint("item_count <> 0", name="ck_stats_item_bucket_nonzero"),
    )
    op.execute(f"""
        INSERT INTO stats_item_buckets ({_KEY}, item_count)
        SELECT feed_id, {_DAY} AS day, status, count(*)
        FROM items GROUP BY {_KEY};
    """)
    connection = op.get_bind()
    schema = connection.dialect.identifier_preparer.quote_schema(
        connection.scalar(sa.text("SELECT current_schema()"))
    )
    for event, (transition_tables, sources) in _EVENTS.items():
        _trigger(event, transition_tables, sources, schema)
    op.execute(f"""
        CREATE FUNCTION stats_items_truncate() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, {schema}, pg_temp AS $$
        BEGIN
            DELETE FROM stats_item_buckets;
            RETURN NULL;
        END
        $$;
    """)
    op.execute("""
        CREATE TRIGGER stats_items_truncate AFTER TRUNCATE ON items
        FOR EACH STATEMENT EXECUTE FUNCTION stats_items_truncate();
    """)
    # Do not publish zero-row planner statistics on a fresh install.
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM stats_item_buckets) THEN
                ANALYZE stats_item_buckets;
            END IF;
        END $$;
    """)


def downgrade():
    for event in (*_EVENTS, "truncate"):
        op.execute(f"DROP TRIGGER stats_items_{event} ON items")
        op.execute(f"DROP FUNCTION stats_items_{event}()")
    op.drop_table("stats_item_buckets")
