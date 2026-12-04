"""Editorial scenarios for the synthetic defense seed; no external generation.

The current OFFLINE generator supplies the campaign contract and provenance;
the current typed renderer composes the reviewed, scenario-specific copy.
Both current validators run on every resulting recipient artifact.
"""
from html import escape
import re

from app.domain_contracts import Content
from app.educational_templates import EducationalEmail, render_email, validate_safe_email
from app.generation_context import identity, resolve_bindings, trace
from app.models import CampaignGenerationRequest, OrganizationContext, ParticipantContext, CampaignContext
from app.research_generation import generate_researched_content
from app.campaign_validator import validate_campaign

BATCH = 'defense-seed-20261118-v2'
PREVIOUS = 'defense-seed-20261106-v1'
NOTE = 'Historial sintético de defensa; no acredita envíos reales ni autoriza transporte.'

# Both clinic measurements retain the same difficulty and access pretext so the
# before/after comparison is not confounded by a deliberately easier second mail.
# Pretexts that originally mentioned credentials/attachments use safe consultation.
SCENARIOS = {
    'clinica-baseline': ('media', 'service', 'Acceso al portal de turnos pendiente de revisión', 'El portal de turnos de {{ORGANIZATION_NAME}} presenta un aviso de acceso pendiente para el equipo de admisión.', 'Revisá la comunicación antes de continuar con la coordinación de turnos.', 'Consultar aviso de acceso'),
    'clinica-mejora': ('media', 'service', 'Revisión del acceso a la agenda de consultorios', 'La agenda de consultorios de {{ORGANIZATION_NAME}} tiene una comunicación sobre los permisos de consulta del equipo.', 'Consultá el aviso pendiente antes de organizar la siguiente agenda de atención.', 'Revisar comunicación de acceso'),
    'clinica-aprobacion': ('media', 'administrative', 'Actualización de cobertura para el circuito de admisión', 'Hay una comunicación sobre el circuito de cobertura de prestaciones de {{ORGANIZATION_NAME}}.', 'Consultá el detalle para reconocer qué avisos corresponde verificar con admisión.', 'Consultar comunicación de cobertura'),
    'clinica-borrador': ('baja', 'notification', 'Capacitación del próximo ciclo de atención', 'El próximo ciclo preventivo de {{ORGANIZATION_NAME}} incluye una propuesta de capacitación para la atención administrativa.', 'Revisá el temario de coordinación para conocer la actividad propuesta al equipo.', 'Consultar temario preventivo'),
    'fintech-activa': ('alta', 'service', 'Acceso corporativo al panel de conciliaciones', 'El panel de conciliaciones de {{ORGANIZATION_NAME}} muestra una revisión pendiente de los accesos del equipo operativo.', 'Consultá el aviso de permisos antes de retomar el seguimiento de conciliaciones.', 'Ver aviso del panel'),
    'fintech-previa': ('media', 'administrative', 'Validación del circuito de pagos para conciliación', 'Hay una comunicación operativa para el equipo que concilia pagos en {{ORGANIZATION_NAME}}.', 'Revisá el detalle pendiente del circuito antes de continuar con la conciliación habitual.', 'Consultar circuito de pagos'),
    'fintech-agenda': ('media', 'notification', 'Aviso de seguridad sobre sesiones del equipo', 'El equipo de {{ORGANIZATION_NAME}} tiene disponible una comunicación de seguridad sobre el uso de sesiones de trabajo.', 'Consultá la recomendación para reconocer avisos relacionados con el acceso al servicio.', 'Ver comunicación de seguridad'),
    'escuela-aprobacion': ('media', 'service', 'Cambio de contraseña del portal docente: aviso disponible', 'El portal docente de {{ORGANIZATION_NAME}} tiene una comunicación sobre la política de cambio de contraseña.', 'Consultá el aviso antes de organizar las próximas tareas del equipo docente.', 'Consultar aviso del portal'),
    'escuela-previa': ('media', 'document', 'Documento de planificación académica compartido', 'Hay un documento de planificación académica para los equipos de {{ORGANIZATION_NAME}}.', 'Consultá la comunicación pendiente antes de coordinar las actividades de las aulas.', 'Ver planificación académica'),
    'escuela-borrador': ('baja', 'notification', 'Agenda de preparación del ciclo docente', 'La preparación del ciclo docente de {{ORGANIZATION_NAME}} incluye una propuesta de agenda de trabajo.', 'Revisá la comunicación del equipo para conocer los temas de coordinación pedagógica.', 'Consultar agenda docente'),
    'software-activa': ('alta', 'service', 'Acceso al repositorio: permisos de colaboración', 'El repositorio de {{ORGANIZATION_NAME}} muestra una comunicación pendiente sobre los permisos de colaboración.', 'Consultá el aviso antes de retomar la revisión de cambios del equipo de desarrollo.', 'Revisar aviso del repositorio'),
    'software-previa': ('media', 'notification', 'Herramientas de trabajo: espacio de revisión del equipo', 'El equipo de {{ORGANIZATION_NAME}} tiene una comunicación sobre su espacio de revisión de tareas.', 'Consultá el detalle pendiente antes de continuar con la coordinación del desarrollo.', 'Consultar espacio de trabajo'),
    'software-borrador': ('baja', 'document', 'Documento de buenas prácticas para revisión de cambios', 'Hay una propuesta de buenas prácticas para la revisión de cambios en {{ORGANIZATION_NAME}}.', 'Consultá el documento para conocer los temas que se van a trabajar con el equipo.', 'Ver buenas prácticas'),
    'cooperativa-agenda': ('media', 'administrative', 'Facturación de servicios: comunicación del circuito', 'Hay una comunicación sobre el circuito de facturación de servicios de {{ORGANIZATION_NAME}}.', 'Revisá el detalle pendiente antes de continuar con la atención de consultas de asociados.', 'Consultar circuito de facturación'),
    'cooperativa-previa': ('media', 'administrative', 'Aviso administrativo para la atención de asociados', 'El equipo de atención de {{ORGANIZATION_NAME}} tiene disponible una comunicación administrativa.', 'Consultá el aviso pendiente antes de coordinar las respuestas de la oficina de atención.', 'Ver aviso administrativo'),
    'cooperativa-aprobacion': ('media', 'document', 'Documento de facturación para revisión del equipo', 'Hay una comunicación sobre la documentación de facturación de {{ORGANIZATION_NAME}}.', 'Revisá el documento de consulta para reconocer el circuito de atención correspondiente.', 'Consultar documento de facturación'),
    'contable-previa': ('media', 'administrative', 'Temporada fiscal: comunicación de tareas del estudio', 'La temporada fiscal de {{ORGANIZATION_NAME}} tiene una comunicación de coordinación para el equipo del estudio.', 'Consultá el detalle pendiente antes de continuar con las tareas de revisión impositiva.', 'Ver coordinación fiscal'),
    'contable-borrador': ('baja', 'document', 'Pedido de documentación: circuito de recepción', 'Hay una propuesta de circuito para los pedidos de documentación de {{ORGANIZATION_NAME}}.', 'Consultá la comunicación para conocer la organización de la recepción de material del estudio.', 'Consultar circuito documental'),
    'contable-agenda': ('media', 'notification', 'Novedades impositivas para la agenda del estudio', 'El equipo de {{ORGANIZATION_NAME}} tiene disponible una comunicación sobre novedades impositivas.', 'Revisá el aviso para reconocer los temas de coordinación de la agenda profesional.', 'Ver novedades del estudio'),
    'retail-activa': ('alta', 'service', 'Acceso a cuentas de proveedores para compras', 'El circuito de compras de {{ORGANIZATION_NAME}} presenta una comunicación sobre el acceso a cuentas de proveedores.', 'Consultá el aviso pendiente antes de continuar con la coordinación del abastecimiento.', 'Ver aviso de proveedores'),
    'retail-rebotes': ('media', 'administrative', 'Comunicaciones del padrón de proveedores del comercio', 'Hay una comunicación para el equipo que mantiene el padrón de proveedores de {{ORGANIZATION_NAME}}.', 'Revisá el aviso para reconocer el circuito de contacto utilizado en las compras del comercio.', 'Consultar aviso del padrón'),
    'retail-aprobacion': ('media', 'document', 'Documento de precios para revisión de compras', 'El equipo de compras de {{ORGANIZATION_NAME}} tiene una comunicación sobre el documento de precios.', 'Consultá el material pendiente antes de coordinar las referencias de abastecimiento.', 'Ver documento de precios'),
    'logistica-activa': ('alta', 'document', 'Documentación de entregas para coordinación operativa', 'Hay una comunicación sobre la documentación de entregas de {{ORGANIZATION_NAME}}.', 'Consultá el documento pendiente antes de continuar con la coordinación del despacho.', 'Ver documentación de entregas'),
    'logistica-previa': ('media', 'document', 'Planilla de ruta compartida con el equipo de despacho', 'El equipo de despacho de {{ORGANIZATION_NAME}} tiene una comunicación sobre la planilla de ruta.', 'Revisá el documento pendiente antes de organizar la coordinación de recorridos.', 'Consultar planilla de ruta'),
    'logistica-agenda': ('media', 'administrative', 'Comprobantes operativos del circuito de distribución', 'Hay una comunicación sobre los comprobantes del circuito de distribución de {{ORGANIZATION_NAME}}.', 'Consultá el aviso antes de coordinar la revisión administrativa de las entregas.', 'Ver comprobantes operativos'),
}


def generate(campaign, organization, participant, *, origin='http://127.0.0.1:8010', request_override=None):
    key = campaign['id'].removeprefix('defensa-')
    difficulty, template, subject, opening, action, cta = SCENARIOS[key]
    request = request_override or CampaignGenerationRequest(
        organization=OrganizationContext(company_name=organization['name'], industry=organization['industry'],
            corporate_domain=organization['corporate_domain'], authorized_brand_names=['Microsoft', 'ARCA'],
            known_brand_names=organization.get('known_brand_names',[])),
        participant=ParticipantContext(first_name=participant['first_name'] or participant['name'],
            last_name=participant['last_name'], email=participant['email'], area=participant['area'], role=participant['role']),
        campaign=CampaignContext(campaign_goal=campaign['campaign_goal'], difficulty=difficulty,
            scenario_hint=subject, contextual_generation=True),
    )
    request=request.model_copy(update={'campaign':request.campaign.model_copy(update={
        'difficulty':difficulty,'scenario_hint':subject,'contextual_generation':True})})
    base = generate_researched_content(request, None, 'offline')
    signals = [
        'El remitente visible representa una función interna, pero el dominio técnico corresponde al transporte de Hooklight.',
        'El enlace propone consultar una comunicación laboral inesperada; verificá el pedido por otro canal.',
    ]
    if 'pendiente' in opening + action:
        signals.append('El aviso presenta una tarea pendiente para inducir a abrir el enlace.')
    # Low difficulty makes the unexpected context explicit. High difficulty uses
    # a process-specific notice and a quieter layout, without changing metrics.
    if difficulty == 'baja':
        opening = 'Aviso no solicitado: ' + opening[0].lower() + opening[1:]
        signals.append('El aviso se declara no solicitado y debe contrastarse con la agenda del equipo.')
    typed = EducationalEmail(template_id=template, subject=subject, greeting='Hola {{RECIPIENT_LABEL}},',
        blocks=({'kind':'notice' if difficulty == 'baja' else 'paragraph', 'text':opening},
                {'kind':'paragraph', 'text':action}),
        cta_label=cta, footer=identity(request)['name'], risk_signals=tuple(signals))
    bound = resolve_bindings({'subject':subject, 'sender_name':identity(request)['name'],
        'html_body':render_email(typed, identity(request)['name']),
        'landing_html':'<html lang="es-AR"><body><h1>Simulación educativa Hooklight</h1><p>Verificá los pedidos por un canal conocido.</p><ul>' + ''.join('<li>'+escape(s)+'</li>' for s in signals) + '</ul></body></html>'}, request)
    # The current whole-HTML brand scan treats <meta> and max-width as the
    # catalog brands Meta and Max. Keep its rules intact and omit those optional
    # renderer decorations; the resulting email stays UTF-8 and fluid-width.
    bound['html_body']=re.sub(r'<meta\b[^>]*>','',bound['html_body'],flags=re.I)
    bound['html_body']=re.sub(r'max-width\s*:[^;\"\']+;?','',bound['html_body'],flags=re.I)
    result = base.model_copy(update={**bound, 'scenario':subject, 'risk_signals':signals,
        'ethical_notes':[NOTE, 'Consulta educativa sin captura de información ni adjuntos.'], 'validation_warnings':[]})
    checked = validate_campaign(result, request)
    if not checked.ok:
        raise ValueError(f'{key}: {checked.warnings}')
    validate_safe_email(result.html_body)
    content = Content(**result.model_dump(include={'subject','sender_name','sender_email','html_body','landing_html'}), public_origin=origin)
    metadata = dict(scenario=subject, risk_signals=signals, ethical_notes=result.ethical_notes,
        generation_mode='offline_fallback', requires_human_approval=True, validation_warnings=[],
        context_trace=trace(request), research_generation=base.research_generation,
        seed_batch=BATCH, synthetic=True, editorial_copy=True,
        seed_html_normalization=['omit_optional_meta','omit_max_width_decoration'])
    return content, metadata, request
