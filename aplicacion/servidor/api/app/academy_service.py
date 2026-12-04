import os
from uuid import UUID

from .auth import AuthPrincipal
from .academy_repository import (
    learning_subject_hash,
    load_organization_member_progress,
    load_organization_context,
    load_personal_context,
    save_organization_attempt,
    save_personal_attempt,
)
from .models import (
    AcademyAttemptRequest,
    AcademyAttemptResponse,
    AcademyExerciseResponse,
    AcademyLessonResponse,
    AcademyOrganizationOverviewResponse,
    AcademyPathResponse,
    AcademyRecommendationResponse,
)


LESSONS = (
    {
        "slug": "pausa-ante-urgencia",
        "title": "Frenar la urgencia",
        "summary": "Una pausa breve evita que la presión decida por vos.",
        "duration_minutes": 4,
        "topics": ["urgencia", "presión", "canal alternativo"],
        "exercise": {
            "id": "urgencia-01",
            "prompt": "Un mensaje dice que tu cuenta se bloquea en diez minutos y pide actuar desde un botón. ¿Qué hacés primero?",
            "options": ["Abrir el botón", "Responder el mensaje", "Entrar por el sitio oficial o llamar a un contacto conocido"],
            "answer": "Entrar por el sitio oficial o llamar a un contacto conocido",
            "explanation": "La urgencia no debe cambiar el canal de verificación. Abrí vos mismo el sitio oficial o usá un contacto que ya conozcas.",
        },
    },
    {
        "slug": "verificar-remitente",
        "title": "Comprobar quién escribe",
        "summary": "El nombre visible puede imitar a una persona o área conocida.",
        "duration_minutes": 5,
        "topics": ["remitente", "dominio", "suplantación"],
        "exercise": {
            "id": "remitente-01",
            "prompt": "El nombre dice “Soporte”, pero el dominio es desconocido. ¿Cuál es la señal más importante?",
            "options": ["El logo", "El dominio real del remitente", "El color del mensaje"],
            "answer": "El dominio real del remitente",
            "explanation": "El nombre y el logo son fáciles de copiar. El dominio real aporta una señal verificable, aunque tampoco reemplaza la confirmación oficial.",
        },
    },
    {
        "slug": "verificar-enlaces",
        "title": "Revisar enlaces sin abrirlos",
        "summary": "Reconocé acortadores, dominios extraños y direcciones sin HTTPS.",
        "duration_minutes": 5,
        "topics": ["enlaces", "acortadores", "dominio"],
        "exercise": {
            "id": "enlace-01",
            "prompt": "Un correo bancario trae un enlace acortado. ¿Cuál es la opción segura?",
            "options": ["Abrirlo en incógnito", "Ingresar escribiendo la dirección oficial", "Reenviarlo a otra persona"],
            "answer": "Ingresar escribiendo la dirección oficial",
            "explanation": "El modo incógnito no vuelve seguro un enlace. Escribí la dirección oficial o usá la aplicación conocida.",
        },
    },
    {
        "slug": "proteger-datos",
        "title": "Proteger datos y credenciales",
        "summary": "Contraseñas, códigos, PIN y datos financieros nunca se entregan por un pedido recibido.",
        "duration_minutes": 4,
        "topics": ["credenciales", "códigos", "datos financieros"],
        "exercise": {
            "id": "datos-01",
            "prompt": "Alguien que dice ser soporte te pide un código de verificación. ¿Qué hacés?",
            "options": ["Lo comparto si conoce mi nombre", "No lo comparto y contacto al soporte oficial", "Comparto solo la mitad"],
            "answer": "No lo comparto y contacto al soporte oficial",
            "explanation": "Los códigos de verificación son secretos de acceso. Ningún soporte legítimo necesita que se los dictes.",
        },
    },
    {
        "slug": "adjuntos-seguros",
        "title": "Tratar adjuntos con cuidado",
        "summary": "Verificá origen, necesidad y tipo de archivo antes de descargar o habilitar contenido.",
        "duration_minutes": 5,
        "topics": ["adjuntos", "archivos ejecutables", "macros"],
        "exercise": {
            "id": "adjunto-01",
            "prompt": "Recibís una factura inesperada en un archivo .zip. ¿Qué corresponde?",
            "options": ["Abrirla para saber de qué se trata", "Confirmar el envío por un canal oficial antes de descargar", "Cambiarle el nombre"],
            "answer": "Confirmar el envío por un canal oficial antes de descargar",
            "explanation": "Un archivo inesperado no debe abrirse para averiguar su origen. Primero confirmá el pedido por otro canal.",
        },
    },
    {
        "slug": "casillas-compartidas",
        "title": "Decidir en casillas compartidas",
        "summary": "Usá un procedimiento común para pagos, cambios de cuenta y pedidos sensibles.",
        "duration_minutes": 6,
        "topics": ["casilla compartida", "doble control", "proceso"],
        "exercise": {
            "id": "casilla-01",
            "prompt": "Llega a una casilla compartida un cambio urgente de CBU de un proveedor. ¿Qué conviene?",
            "options": ["Actualizarlo si el correo parece habitual", "Validarlo con doble control y un contacto ya registrado", "Responder pidiendo más datos bancarios"],
            "answer": "Validarlo con doble control y un contacto ya registrado",
            "explanation": "Las casillas compartidas necesitan un proceso verificable. La medición y la mejora pertenecen a la casilla y al proceso, no a una persona.",
        },
    },
)


from .academy_personalization import extra_lessons
LESSONS = (*LESSONS, *extra_lessons())

SIGNAL_LESSONS = {
    "lookalike_domain": "detectar-dominios-parecidos",
    "display_domain_mismatch": "nombre-y-dominio",
    "display_brand_mismatch": "nombre-y-dominio",
    "brand_sender_mismatch": "nombre-y-dominio",
    "brand_link_mismatch": "marca-y-enlace",
    "urgent_language": "pausa-ante-urgencia",
    "action_link": "pausa-ante-urgencia",
    "trusted_identity": "verificar-remitente",
    "sender_domain_social_engineering": "verificar-remitente",
    "links_present": "verificar-enlaces",
    "short_url": "verificar-enlaces",
    "no_https": "verificar-enlaces",
    "ip_url": "verificar-enlaces",
    "sensitive_request": "proteger-datos",
    "dangerous_attachment": "adjuntos-seguros",
    "credential_action": "proteger-datos",
    "link_text_mismatch": "verificar-enlaces",
    "url_userinfo": "verificar-enlaces",
    "mixed_script_domain": "verificar-remitente",
    "lookalike_domain": "verificar-remitente",
    "deceptive_subdomain": "verificar-remitente",
    "reply_to_mismatch": "verificar-remitente",
    "active_attachment": "adjuntos-seguros",
    "double_extension_attachment": "adjuntos-seguros",
    "bidi_attachment": "adjuntos-seguros",
    "uncatalogued_brand_claim": "verificar-remitente",
    "temporary_hosting": "verificar-enlaces",
}


def personal_academy_path(learner_id: UUID) -> AcademyPathResponse:
    hashed = learning_subject_hash(str(learner_id))
    context = load_personal_context(_database_url(), hashed)
    return build_personal_path(context)


def submit_personal_attempt(learner_id: UUID, lesson_slug: str, payload: AcademyAttemptRequest) -> AcademyAttemptResponse:
    lesson = _lesson(lesson_slug)
    exercise = lesson["exercise"]
    correct = payload.answer.strip().casefold() == exercise["answer"].casefold()
    saved = save_personal_attempt(
        _database_url(), learner_hash=learning_subject_hash(str(learner_id)), lesson_slug=lesson_slug,
        exercise_id=exercise["id"], correct=correct,
    )
    path = personal_academy_path(learner_id)
    return AcademyAttemptResponse(
        correct=correct,
        explanation=exercise["explanation"],
        attempts=int(saved["attempts"]),
        completed=bool(saved["completed"]),
        path=path,
    )


def organization_academy_overview(principal: AuthPrincipal) -> AcademyOrganizationOverviewResponse:
    context = load_organization_context(principal)
    simulator = context.get("simulator", {})
    sent = int(simulator.get("sent_subjects") or 0)
    clicked = int(simulator.get("clicked_subjects") or 0)
    click_rate = round(clicked / sent * 100) if sent else 0
    risk_counts = {str(item["risk_level"]): int(item["analyses"]) for item in context.get("verify", [])}
    recommendations: list[AcademyRecommendationResponse] = []
    if click_rate >= 20:
        recommendations.extend([
            AcademyRecommendationResponse(lesson_slug="pausa-ante-urgencia", source="Simulator", reason="La tasa agregada de interacción sugiere practicar una pausa antes de actuar.", priority="alta"),
            AcademyRecommendationResponse(lesson_slug="verificar-enlaces", source="Simulator", reason="Conviene reforzar la comprobación de enlaces en los procesos observados.", priority="alta"),
        ])
    if risk_counts.get("Alto", 0) + risk_counts.get("Critico", 0) > 0:
        recommendations.append(AcademyRecommendationResponse(lesson_slug="proteger-datos", source="Verify", reason="Hubo análisis de riesgo alto o crítico y conviene reforzar la protección de datos.", priority="alta"))
    if not recommendations:
        recommendations.append(AcademyRecommendationResponse(lesson_slug="verificar-remitente", source="Base preventiva", reason="Es un punto inicial útil mientras todavía no hay señales agregadas suficientes.", priority="media"))
    progress = context.get("progress", {})
    attempted = int(progress.get("attempted_exercises") or 0)
    completed = int(progress.get("completed_exercises") or 0)
    lesson_metrics = [
        {
            "lesson_slug": item["lesson_slug"],
            "attempted_exercises": int(item["attempted_exercises"]),
            "completed_exercises": int(item["completed_exercises"]),
        }
        for item in context.get("lessons", [])
    ]
    return AcademyOrganizationOverviewResponse(
        organization_name=principal.organization_name,
        active_learners=int(progress.get("active_subjects") or 0),
        attempted_exercises=attempted,
        completed_exercises=completed,
        completion_percent=round(completed / attempted * 100) if attempted else 0,
        simulator_click_rate_percent=click_rate,
        verify_risk_counts=risk_counts,
        recommendations=recommendations,
        lesson_metrics=lesson_metrics,
        privacy_notice="Las métricas son agregadas. No se muestran rankings ni se etiqueta a personas. Las casillas compartidas se tratan por casilla y proceso.",
    )


def submit_organization_attempt(principal: AuthPrincipal, lesson_slug: str, payload: AcademyAttemptRequest) -> AcademyAttemptResponse:
    lesson = _lesson(lesson_slug)
    exercise = lesson["exercise"]
    correct = payload.answer.strip().casefold() == exercise["answer"].casefold()
    saved = save_organization_attempt(
        principal, lesson_slug=lesson_slug, exercise_id=exercise["id"], correct=correct,
    )
    from .academy_personalization import subscriber_context
    context = subscriber_context(principal)
    path = build_personal_path(context, audience="organization_member")
    return AcademyAttemptResponse(
        correct=correct, explanation=exercise["explanation"], attempts=int(saved["attempts"]),
        completed=bool(saved["completed"]), path=path,
    )


def build_personal_path(context: dict[str, object], *, audience: str = "personal") -> AcademyPathResponse:
    verify = context.get("verify", {}) or {}
    signals = list(verify.get("signal_codes") or [])
    progress_rows = context.get("progress", []) or []
    progress = {row["lesson_slug"]: row for row in progress_rows}
    recommendations: list[AcademyRecommendationResponse] = []
    seen: set[str] = set()
    for signal in signals:
        slug = SIGNAL_LESSONS.get(str(signal))
        if slug and slug not in seen:
            seen.add(slug)
            recommendations.append(AcademyRecommendationResponse(
                lesson_slug=slug, source="Verify", reason="Esta práctica responde a una señal observada en una consulta voluntaria.",
                priority="alta" if int(verify.get("maximum_risk_score") or 0) >= 50 else "media",
            ))
    if not recommendations:
        recommendations.append(AcademyRecommendationResponse(
            lesson_slug="verificar-remitente", source="Base preventiva",
            reason="Es un buen punto de partida mientras no haya señales previas suficientes.", priority="media",
        ))
    from .academy_personalization import recommendations as personalized
    evidence = personalized(context, SIGNAL_LESSONS)
    if evidence:
        recommendations = evidence
    ordered_slugs = [item.lesson_slug for item in recommendations]
    ordered_slugs.extend(lesson["slug"] for lesson in LESSONS if lesson["slug"] not in ordered_slugs)
    lessons = [_lesson_response(_lesson(slug), progress.get(slug)) for slug in ordered_slugs]
    completed_lessons = sum(1 for lesson in lessons if lesson.completed)
    total = len(lessons)
    return AcademyPathResponse(
        audience=audience,
        lessons=lessons,
        recommendations=recommendations,
        completed_lessons=completed_lessons,
        total_lessons=total,
        completion_percent=round(completed_lessons / total * 100) if total else 0,
        privacy_notice="El progreso personal usa un identificador irreversible. No conserva nombre, correo ni el contenido compartido en Verify.",
    )


def _lesson(slug: str) -> dict[str, object]:
    lesson = next((item for item in LESSONS if item["slug"] == slug), None)
    if lesson is None:
        raise KeyError(slug)
    return lesson


def _lesson_response(lesson: dict[str, object], progress: dict[str, object] | None) -> AcademyLessonResponse:
    exercise = lesson["exercise"]
    return AcademyLessonResponse(
        slug=lesson["slug"], title=lesson["title"], summary=lesson["summary"],
        duration_minutes=lesson["duration_minutes"], topics=lesson["topics"],
        exercise=AcademyExerciseResponse(id=exercise["id"], prompt=exercise["prompt"], options=exercise["options"]),
        completed=bool(progress and progress.get("completed")), attempts=int(progress.get("attempts") or 0) if progress else 0,
    )


def _database_url() -> str:
    value = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not value:
        raise RuntimeError("HOOKLIGHT_DATABASE_URL no está configurada.")
    return value


def subscriber_academy_path(principal):
    from .academy_personalization import subscriber_context
    return build_personal_path(subscriber_context(principal), audience='organization_member' if principal.organization_id else 'personal')
