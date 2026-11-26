SELECT pg_advisory_xact_lock(681102);

-- Exportar los leads antes de revertir una instalación con datos reales.
DROP TABLE public_contact_leads;
