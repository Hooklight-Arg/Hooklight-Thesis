# Integracion n8n - Workflow 1 con Hooklight IA

## Objetivo

Conectar el Workflow 1 de envio de campanas con Hooklight IA para que el correo simulado no este escrito a mano en el nodo Mailgun.

## Flujo propuesto

```text
Formulario institucional / Google Sheets
        |
n8n lee participantes
        |
Code normaliza cada fila
        |
HTTP Request -> Hooklight IA /campaigns/generate-from-row
        |
Validador IA devuelve correo o fallback seguro
        |
Aprobacion por lote
        |
Mailgun envia HTML generado
        |
PostgreSQL registra evento sent
```

## Body JSON por participante

Si n8n lee directamente la hoja recomendada, puede enviar la fila completa al endpoint:

```text
POST http://hooklight-ai:8010/campaigns/generate-from-row
```

Ejemplo de fila JSON:

```json
{
  "organization_name": "Clinica San Martin",
  "organization_industry": "salud",
  "organization_domain": "clinicasanmartin.com",
  "authority_first_name": "Laura",
  "authority_last_name": "Ruiz",
  "authority_role": "Directora General",
  "authority_email": "laura.ruiz@clinicasanmartin.com",
  "authorization_confirmed": true,
  "allowed_start_date": "2026-08-15",
  "allowed_end_date": "2026-08-30",
  "authorized_brand_names": "Clinica San Martin",
  "notes": "No usar temas medicos sensibles",
  "campaign_id": "camp01",
  "campaign_goal": "medir riesgo ante comunicaciones internas falsas",
  "first_name": "Ana",
  "last_name": "Gomez",
  "email": "ana.gomez@clinicasanmartin.com",
  "area": "Recepcion",
  "role": "Gestion de turnos",
  "age_range": "26-35",
  "province": "Mendoza",
  "department": "Capital"
}
```

## Respuesta

```json
{
  "user_id": "uuid-deterministico",
  "campaign_id": "camp01",
  "email": "ana.gomez@clinicasanmartin.com",
  "approval_status": "ready_for_batch_approval",
  "campaign": {
    "scenario": "Simulacion personalizada para Recepcion en rubro salud",
    "subject": "Revision pendiente para Recepcion",
    "sender_name": "Mesa de Ayuda Interna",
    "sender_email": "no-reply@mg.hooklight.org",
    "html_body": "<html>...</html>",
    "landing_html": "<html>...</html>",
    "risk_signals": ["personalizacion por nombre y area"],
    "ethical_notes": ["No solicita contrasenas ni datos reales sensibles."],
    "requires_human_approval": true,
    "generation_mode": "ai_provider",
    "validation_warnings": []
  }
}
```

## Placeholders

Hooklight IA devuelve:

```text
{{OPEN_PIXEL}}
{{TRACKING_LINK}}
```

n8n debe reemplazarlos antes del envio:

```text
{{OPEN_PIXEL}}
https://www.hooklight.org/webhook/open?uid={{user_id}}&cid={{campaign_id}}

{{TRACKING_LINK}}
https://www.hooklight.org/webhook/phishing-click?uid={{user_id}}&cid={{campaign_id}}
```

## Plantillas nuevas agregadas

Se agregaron plantillas separadas para no romper el workflow actual:

```text
project/workflows/Workflow 4 - Hooklight IA Draft Generation TEMPLATE.json
project/workflows/Workflow 5 - Hooklight IA Approved Sending TEMPLATE.json
```

## Nodo Mailgun

Usar:

```text
subject = {{ $json.subject }}
fromEmail = {{ $json.sender_name }} <{{ $json.sender_email }}>
html = {{ $json.html_body }}
```

## Aprobacion por lote

Para no revisar correo por correo:

```text
1. IA genera todos los drafts.
2. El validador marca advertencias.
3. Se agrupan resultados.
4. El admin ve un resumen.
5. Si no hay advertencias criticas, aprueba el lote completo.
6. Si hay advertencias, revisa solo excepciones.
```
