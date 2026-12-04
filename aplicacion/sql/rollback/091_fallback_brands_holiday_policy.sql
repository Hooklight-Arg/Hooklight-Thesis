-- Rollback 091 · vuelve a la definición de la 066 (sin las 4 marcas de respaldo).
-- Recordá también revertir en Python campaign_policy.brand_policy si querés deshacer todo.
BEGIN;
CREATE OR REPLACE FUNCTION hooklight_validate_detail_intention(cid TEXT,pid UUID,eid UUID,at TIMESTAMPTZ,doc JSONB) RETURNS VOID
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE c public.campaigns;k public.campaign_operator_controls;local_at TIMESTAMP;b TEXT;h TEXT;
BEGIN
 SELECT * INTO k FROM public.campaign_operator_controls WHERE campaign_id=cid;
 IF NOT FOUND THEN RETURN; END IF;
 SELECT * INTO c FROM public.campaigns WHERE id=cid;
 local_at=at AT TIME ZONE 'America/Argentina/Buenos_Aires';
 IF NOT public.hooklight_detail_editable(cid) OR NOT public.hooklight_detail_recipient_enabled(cid,pid,false)
  OR public.hooklight_campaign_already_sent(cid,eid,pid) OR extract(isodow FROM local_at)>5
  OR local_at::time<k.preferred_start OR local_at::time>=k.preferred_end
  OR extract(year FROM local_at) NOT BETWEEN 2026 AND 2028 THEN
  RAISE EXCEPTION 'Fecha, destinatario o franja incompatibles con la política' USING ERRCODE='23514'; END IF;
 b=lower(doc->>'brand');
 IF b NOT IN ('arca','afip','anses','microsoft','microsoft 365','office 365','mercado pago','mercadopago','edemsa',
 'google','google workspace','hooklight','banco galicia','galicia','banco nacion','santander','bbva','banco santander','banco macro','macro','banco provincia','banco patagonia') THEN
 RAISE EXCEPTION 'Marca sin política de feriados' USING ERRCODE='23514'; END IF;
 SELECT kind INTO h FROM public.campaign_holidays_ar WHERE day=local_at::date;
 IF h IS NOT NULL AND b NOT IN ('microsoft','microsoft 365','office 365','mercado pago','mercadopago','edemsa','google','google workspace','hooklight')
 AND NOT (h='bank' AND b IN ('arca','afip','anses')) THEN
 RAISE EXCEPTION 'La marca no admite envíos en este feriado' USING ERRCODE='23514'; END IF;
END $$;
COMMIT;
