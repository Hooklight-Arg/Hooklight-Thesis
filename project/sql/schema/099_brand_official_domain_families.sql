-- Explicit, publicly sourced brand identities for Guard. Global catalog data,
-- like brand_catalog: runtime can read, but cannot modify these relationships.
-- Apply before deploying the matching risk_signals.py. No campaign/score changes.
CREATE TABLE brand_domain_families (
 id TEXT PRIMARY KEY,
 name TEXT NOT NULL,
 source_url TEXT NOT NULL CHECK (source_url LIKE 'https://%'),
 verified_on DATE NOT NULL
);
CREATE TABLE brand_family_members (
 brand_id UUID PRIMARY KEY REFERENCES brand_catalog(id) ON DELETE CASCADE,
 family_id TEXT NOT NULL REFERENCES brand_domain_families(id),
 source_url TEXT NOT NULL CHECK (source_url LIKE 'https://%')
);
CREATE INDEX brand_family_members_family ON brand_family_members(family_id);
CREATE TABLE brand_family_domains (
 family_id TEXT NOT NULL REFERENCES brand_domain_families(id),
 domain TEXT NOT NULL CHECK (domain=lower(domain) AND domain ~ '^[a-z0-9]([a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}$'
                            AND domain NOT LIKE '%..%'),
 purpose TEXT NOT NULL CHECK (purpose IN ('identity','tracking')),
 source_url TEXT NOT NULL CHECK (source_url LIKE 'https://%'),
 verified_on DATE NOT NULL,
 PRIMARY KEY(family_id,domain),
 CHECK (domain NOT LIKE 'www.%')
);
COMMENT ON COLUMN brand_family_domains.purpose IS
 'identity: explicit mail/web root (including subdomains); tracking: exact link host, only for aligned senders, never mail identity. Brand alignment is not SPF/DKIM authentication.';
GRANT SELECT ON brand_domain_families,brand_family_members,brand_family_domains TO hooklight_rls_runtime;

INSERT INTO brand_domain_families VALUES
 ('google','Google','https://about.google/products/',DATE '2026-11-18'),
 ('microsoft','Microsoft','https://learn.microsoft.com/en-us/microsoft-365/enterprise/urls-and-ip-address-ranges',DATE '2026-11-18'),
 ('arca','ARCA / AFIP','https://www.arca.gob.ar/landing/default.asp',DATE '2026-11-18'),
 ('apple','Apple','https://www.apple.com/icloud/',DATE '2026-11-18'),
 ('amazon','Amazon / Prime Video','https://www.primevideo.com/',DATE '2026-11-18'),
 ('zoom','Zoom','https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0060548',DATE '2026-11-18');

-- Exact identities only: a tenant hosted on a provider does not join its family.
INSERT INTO brand_family_members(brand_id,family_id,source_url)
 SELECT b.id,f.id,f.source_url FROM brand_catalog b JOIN (VALUES
 ('Google','google'),('Google Gemini','google'),('Google Cloud','google'),('Google Workspace','google'),('YouTube','google'),
 ('Microsoft','microsoft'),('Microsoft Outlook','microsoft'),('Microsoft Copilot','microsoft'),
 ('ARCA','arca'),('Apple','apple'),('Amazon','amazon'),('Prime Video','amazon'),('Zoom','zoom')
 ) AS members(name,family_id) ON b.canonical_name=members.name
 JOIN brand_domain_families f ON f.id=members.family_id;

INSERT INTO brand_family_domains VALUES
 ('google','google.com','identity','https://docs.cloud.google.com/resource-manager/docs/managing-notification-contacts',DATE '2026-11-18'),
 ('google','google.com.ar','identity','https://www.google.com.ar/',DATE '2026-11-18'),
 ('google','youtube.com','identity','https://about.google/products/',DATE '2026-11-18'),
 ('google','c.gle','tracking','https://developer.android.com/newsletter/play-monthly/2026/content/october',DATE '2026-11-18'),
 ('microsoft','microsoft.com','identity','https://www.microsoft.com/',DATE '2026-11-18'),
 ('microsoft','outlook.com','identity','https://learn.microsoft.com/en-us/microsoft-365/enterprise/urls-and-ip-address-ranges',DATE '2026-11-18'),
 ('microsoft','outlook.office.com','identity','https://learn.microsoft.com/en-us/microsoft-365/enterprise/urls-and-ip-address-ranges',DATE '2026-11-18'),
 ('microsoft','outlook.office365.com','identity','https://learn.microsoft.com/en-us/microsoft-365/enterprise/urls-and-ip-address-ranges',DATE '2026-11-18'),
 ('microsoft','outlook.cloud.microsoft','identity','https://learn.microsoft.com/en-us/microsoft-365/enterprise/urls-and-ip-address-ranges',DATE '2026-11-18'),
 ('arca','arca.gob.ar','identity','https://www.arca.gob.ar/landing/default.asp',DATE '2026-11-18'),
 ('arca','afip.gob.ar','identity','https://www.arca.gob.ar/landing/default.asp',DATE '2026-11-18'),
 ('apple','apple.com','identity','https://www.apple.com/icloud/',DATE '2026-11-18'),
 ('apple','icloud.com','identity','https://www.apple.com/icloud/',DATE '2026-11-18'),
 ('amazon','amazon.com','identity','https://www.primevideo.com/',DATE '2026-11-18'),
 ('amazon','primevideo.com','identity','https://www.primevideo.com/',DATE '2026-11-18'),
 ('zoom','zoom.com','identity','https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0060548',DATE '2026-11-18'),
 ('zoom','zoom.us','identity','https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0060548',DATE '2026-11-18');
