"""Find the applicable support contact without using the company's own contact."""

from .admin_audit import system_connect as connect
from .client_emails import partner_brand

CAMPAIGN_PARTNER_JOIN = """LEFT JOIN LATERAL (
  WITH candidates AS (
    SELECT pc.partner_organization_id, bool_or(pa.id IS NOT NULL) AS exact
    FROM partner_clients pc
    LEFT JOIN partner_client_authorizations pa ON (pa.partner_organization_id,pa.client_id)=
      (pc.partner_organization_id,pc.id)
      AND pa.institutional_request_id=a.id AND pa.product_code='simulator' AND pa.status='approved'
    WHERE pc.operational_organization_id=c.organization_id
      AND pc.onboarding_status<>'suspended'
    GROUP BY pc.partner_organization_id
  )
  SELECT partner_organization_id FROM candidates q
  WHERE (q.exact OR NOT EXISTS (SELECT 1 FROM candidates WHERE exact))
    AND (SELECT count(*) FROM candidates WHERE exact=q.exact)=1
) campaign_partner ON true"""


def load_campaign_partner(database_url, organization_id, campaign_id):
    # Called after the campaign has been scoped by the report reader.
    from psycopg.rows import dict_row

    with connect(database_url, row_factory=dict_row) as conn:
        cursor = conn.cursor()
        row = cursor.execute("""SELECT campaign_partner.partner_organization_id
            FROM campaigns c JOIN organization_authorizations a
              ON (a.organization_id,a.id)=(c.organization_id,c.authorization_id)
            """ + CAMPAIGN_PARTNER_JOIN + """
            WHERE c.organization_id=%s AND c.id=%s""", (organization_id, campaign_id)).fetchone()
        return partner_brand(cursor, row['partner_organization_id']) if row else None
