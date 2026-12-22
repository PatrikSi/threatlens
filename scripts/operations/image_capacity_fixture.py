"""Private synthetic inputs for the baked-image capacity harness.

Send these programs to the selected backend image via stdin. Never mount the
checkout or read deployment credentials. The feed server has no external route.
"""

from __future__ import annotations

SOURCE = r"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import re
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def do_GET(self):
        if re.fullmatch(r"/feed/[0-9]+", self.path):
            index = self.path.split("/")[-1]
            docs = [f'<item><guid isPermaLink="false">batch-{index}-{n}</guid>'
                    f'<title>Vendor release {index}.{n}</title>'
                    f'<link>http://source.example.test:9001/article/{index}/{n}</link>'
                    '<description>Check the latest release notes.</description></item>'
                    for n in range(4)]
            content = '<rss version="2.0"><channel><title>Qualification</title>'+''.join(docs)+'</channel></rss>'
            media = 'application/rss+xml'
        elif re.fullmatch(r"/article/[0-9]+/[0-9]+", self.path):
            paragraph = ('A synthetic security bulletin documents a release update for ProductX. '
                         'Review the affected inventory and confirm vendor guidance for CVE-2025-12345. ')
            content = '<html><body><article><h1>Release notes</h1><p>'+paragraph*15+'</p></article></body></html>'
            media = 'text/html'
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', media+'; charset=utf-8')
        self.send_header('Content-Length', str(len(content.encode())))
        self.end_headers()
        self.wfile.write(content.encode())
ThreadingHTTPServer(('0.0.0.0',9001),Handler).serve_forever()
"""

SEED = r"""
import json, sys, uuid
from datetime import datetime, timezone, timedelta
from sqlalchemy import text
from app.core.security import generate_api_token
from app.db.session import SessionLocal
from app.models.api_token import ApiToken
from app.models.data_policy import DataPolicyState, HandlingLabel, UNRESTRICTED_HANDLING_LABEL_ID
from app.models.feed import Feed
from app.models.ioc import IOC
from app.models.user import User
from app.services.ai_config import get_or_create_ai_settings

count, batches, credentials = map(int, sys.argv[1:])
now = datetime.now(timezone.utc)
with SessionLocal() as db:
    if db.scalar(text('SELECT EXISTS(SELECT FROM items) OR EXISTS(SELECT FROM users) OR EXISTS(SELECT FROM feeds)')):
        raise RuntimeError('Capacity seed requires an empty database')
    users = [User(email=f'synthetic{n}@example.test', password_hash='!', role='analyst' if n else 'admin',
                  is_active=True, is_approved=True) for n in range(credentials+1)]
    label = HandlingLabel(key='restricted-capacity', name='Private synthetic source', is_system=False,
                          is_active=True, is_unrestricted=False, revision=1)
    db.add_all([*users,label])
    db.flush()
    tokens = []
    for n,user in enumerate(users):
        value,prefix,digest=generate_api_token()
        scopes=['read:items','read:stats','read:research','write:research'] if n else ['write:feeds']
        db.add(ApiToken(user_id=user.id,name='Owned qualification',token_prefix=prefix,token_hash=digest,
                        scopes=scopes,expires_at=now+timedelta(hours=1)))
        tokens.append(value)
    # Feed 19 shares the high-frequency IOC and must be excluded under enforced policy.
    feeds = [Feed(name=f'Retained {i}',url=f'https://retained-{i+1}.example.test/rss',enabled=False,
                  handling_label_id=label.id if i==18 else UNRESTRICTED_HANDLING_LABEL_ID) for i in range(20)]
    live = [Feed(name=f'Live {i}',url=f'http://source.example.test:9001/feed/{i}',enabled=True,
                 fetch_interval_seconds=86400,next_fetch_at=now+timedelta(hours=2),
                 handling_label_id=UNRESTRICTED_HANDLING_LABEL_ID) for i in range(batches)]
    ioc = IOC(type='domain',value_raw='synthetic.example.test',value_norm='synthetic.example.test')
    db.add_all([*feeds,*live,ioc])
    db.flush()
    settings=get_or_create_ai_settings(db)
    settings.base_url='https://provider:9000/v1'
    settings.model='synthetic-research'
    settings.request_timeout_seconds=20
    settings.request_max_retries=0
    settings.max_completion_tokens=1536
    settings.auto_enrich_new_items=False
    state=db.get(DataPolicyState,1)
    state.mode='enforced'
    state.coverage_version=1
    state.revision+=1
    state.enforced_at=now
    state.enforced_by_user_id=users[0].id
    state.updated_by_user_id=users[0].id
    params={'feeds':[f.id for f in feeds], 'ioc':ioc.id, 'now':now}
    hidden=feeds[-2].id
    live_ids=[str(f.id) for f in live]
    # Avoid a long uncommitted import and statement timeouts. One transaction
    # per batch includes its articles, classifications and indicator links.
    for offset in range(0,count,2000):
        db.execute(text('''
            WITH corpus AS (
                SELECT n, greatest(1, n%22 - 1) AS f,
                       'https://retained-' || greatest(1,n%22 - 1) || '.example.test/' || n AS url
                  FROM generate_series(cast(:low AS integer),cast(:high AS integer)) n
            ), added AS (
                INSERT INTO items(id,feed_id,source_guid,url,url_domain,title,summary,published_at,
                                  first_seen_at,dedupe_key,content_hash,status,classification_completed_version,
                                  ioc_extraction_state)
                SELECT gen_random_uuid(),(cast(:feeds as uuid[]))[f], 'seed-' || n, url,
                       'retained-' || f || '.example.test', 'Retained ProductX update ' || n,
                       'Vendor update about a synthetic ProductX release, CVE-2025-12345 and affected inventory.',
                       CASE WHEN n%7<>0 THEN :now - ((n*103)%86400)*interval '1 minute' END,
                       :now - ((n*37)%2592000)*interval '1 second',
                       'seed-' || n, repeat(md5(cast(n AS text)),2), 'content_fetched',1,
                       CASE WHEN n%10=0 THEN 'completed' ELSE 'completed_empty' END
                FROM corpus RETURNING id,url,content_hash,source_guid
            ), content AS (
                INSERT INTO articles(id,item_id,final_url,http_status,text,word_count,extraction_method)
                SELECT gen_random_uuid(),id,url,200,
                       repeat('Review ProductX release notes and CVE-2025-12345 for inventory changes. ' || source_guid || ' ',
                              CASE right(source_guid,1) WHEN '0' THEN 150 WHEN '1' THEN 8 ELSE 32 END),
                       320,'synthetic'
                FROM added
            ), classified AS (
                INSERT INTO item_classifications(item_id,primary_category,secondary_categories,
                                                confidence,scores_json,matched_terms_json,source_hash)
                SELECT id,'vulnerability','[]',0.9,'{}','{}',content_hash FROM added
            )
            INSERT INTO item_iocs(item_id,ioc_id,occurrences)
            SELECT id,:ioc,1 FROM added WHERE right(source_guid,1)='0'
        '''), {**params,'low':offset,'high':min(offset+2000,count)-1})
        db.commit()
    item = db.scalar(text("SELECT id FROM items WHERE source_guid='seed-0'"))
    hidden_count = db.scalar(text("SELECT count(*) FROM items WHERE feed_id=:feed"),{'feed':hidden})
    if not item or not hidden_count or db.scalar(text('SELECT count(*) FROM articles'))!=count:
        raise RuntimeError("Incomplete synthetic corpus")
    # Equal-weight synthetic links all end in 0. Derive the expected visible
    # set independently of the graph query and the application's policy code.
    graph = db.execute(text('''
        SELECT i.id, f.name
        FROM items i JOIN feeds f ON i.feed_id = f.id
        WHERE i.feed_id <> :hidden AND right(i.source_guid,1) = '0'
        ORDER BY (i.id = :root) DESC, i.first_seen_at DESC, i.id LIMIT 17
    '''),{'hidden':hidden,'root':item})
    print(json.dumps({'tokens':tokens,'live_ids':live_ids,'item_id':str(item),'visible':count-hidden_count,
                      'hidden_feed':str(hidden),'ioc_id':str(params['ioc']),
                      'graph':{str(key):name for key,name in graph}}))
"""

OBSERVE = r"""
import json
from sqlalchemy import text
from app.db.session import SessionLocal
with SessionLocal() as db:
    samples = db.execute(text('''
        SELECT f.id AS feed_id, count(i.id) AS ingested, count(a.id) AS articles,
               count(*) filter (where i.classification_completed_version >= i.classification_required_version
                                and i.status='content_fetched' and c.item_id is not null
                                and a.text like '%synthetic security bulletin%') AS processed,
               count(*) filter (where i.status='error') AS errors
        FROM feeds f LEFT JOIN items i ON i.feed_id=f.id
        LEFT JOIN articles a ON a.item_id=i.id
        LEFT JOIN item_classifications c ON c.item_id=i.id
        WHERE f.enabled GROUP BY f.id
    ''')).mappings()
    result = {}
    for row in samples:
        counts = dict(row)
        feed_id = counts.pop("feed_id")
        result[str(feed_id)] = counts
    print(json.dumps(result))
"""

PROVIDER_OBSERVATION = r"""
import json,ssl,urllib.request
ctx=ssl.create_default_context(cafile='/provider.pem')
with urllib.request.urlopen('https://provider:9000/',context=ctx,timeout=4) as response:
    print(json.dumps(json.load(response)['counts']))
"""

QUEUE_DEPTH = r"""
import json,os,redis
from app.core.worker_queues import WORKER_QUEUES
broker=redis.Redis.from_url(os.environ['REDIS_URL'],socket_timeout=3)
pipe=broker.pipeline(transaction=False)
for queue in WORKER_QUEUES:
    for suffix in ('','\x06\x163','\x06\x166','\x06\x169'):
        pipe.llen(queue+suffix)
values=pipe.execute()
print(json.dumps({key:sum(values[i*4:i*4+4]) for i,key in enumerate(WORKER_QUEUES)}))
"""

SCHEMA = r"""
import importlib.util, json
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from app.db.session import SessionLocal
head=ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
with SessionLocal() as db:
    if db.scalars(text("SELECT version_num FROM alembic_version")).all() != [head]:
        raise RuntimeError("Migration did not reach the image's single head")
print(json.dumps({"migration":head,"metrics_available":importlib.util.find_spec("scripts.operational_metrics") is not None}))
"""
