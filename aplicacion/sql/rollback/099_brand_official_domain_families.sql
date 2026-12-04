-- Restore the pre-099 catalog. Deploy the preceding application image too;
-- the new reader deliberately reports unavailable if its schema is missing.
DROP TABLE brand_family_domains;
DROP TABLE brand_family_members;
DROP TABLE brand_domain_families;
