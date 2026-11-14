BEGIN;
DROP TABLE public.company_invitation_drafts;
DROP FUNCTION public.hooklight_can_manage_invitation_drafts(uuid);
COMMIT;
