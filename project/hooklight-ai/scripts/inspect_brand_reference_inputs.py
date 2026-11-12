"""Read-only input inventory, no reference fetch, generation, review or send."""
import json,os,sys
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
    c.read_only=True
    refs=c.execute('''SELECT b.id::text,b.canonical_name,b.official_website,b.official_source,b.visual_source,b.enrichment_status,b.confidence_level
      FROM brand_catalog b JOIN company_systems s ON s.brand_id=b.id
      WHERE s.organization_id='67b48bc2-c245-451b-ada8-9ae76ad54cd2' AND s.approval_status='approved' ORDER BY b.canonical_name''').fetchall()
    revisions=c.execute("SELECT id::text,number,document,content_hash,generation_info,parent_revision_id::text FROM campaign_email_revisions WHERE email_id='f6bd3163-5e9c-5f78-b56b-432d3a97fa83' ORDER BY number").fetchall()
    reviews=c.execute("SELECT id::text,revision_id::text,decision,number FROM campaign_revision_reviews WHERE email_id='f6bd3163-5e9c-5f78-b56b-432d3a97fa83' ORDER BY number").fetchall()
target=Path(sys.argv[1]);target.mkdir(parents=True,exist_ok=True)
(target/'brand-version-before.json').write_text(json.dumps({'references':refs,'revisions':revisions,'reviews':reviews},indent=2,default=str),encoding='utf-8')
print(json.dumps({'references':refs,'versions':[{'id':r['id'],'number':r['number'],'hash':r['content_hash']} for r in revisions],'reviews':reviews},default=str))
