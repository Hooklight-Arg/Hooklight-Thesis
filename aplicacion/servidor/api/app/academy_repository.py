from .admin_audit import system_connect as audited_connect
import hashlib
import hmac
import os
from contextlib import contextmanager
from uuid import uuid4

from .auth import AuthPrincipal
from .runtime_config import privacy_hash_secret


class AcademyRepositoryError(RuntimeError):
    pass


def learning_subject_hash(value: str) -> str:
    return hmac.new(privacy_hash_secret(), value.encode("utf-8"), hashlib.sha256).hexdigest()


def load_personal_context(database_url: str, learner_hash: str) -> dict[str, object]:
    import psycopg
    from psycopg.rows import dict_row

    try:
        with audited_connect(database_url, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT COALESCE(jsonb_agg(signal_code), '[]'::jsonb) AS signal_codes,
                           COALESCE(MAX(risk_score), 0) AS maximum_risk_score
                    FROM verify_consultations consultation
                    LEFT JOIN LATERAL jsonb_array_elements_text(consultation.signal_codes) signal_code ON TRUE
                    WHERE consultation.visitor_hash = %s
                      AND consultation.created_at >= NOW() - INTERVAL '180 days'
                    """,
                    (learner_hash,),
                )
                verify = cursor.fetchone()
                cursor.execute(
                    """
                    SELECT lesson_slug, exercise_id, attempts, completed, last_attempt_at, last_correct
                    FROM academy_personal_progress
                    WHERE learner_hash = %s
                    ORDER BY lesson_slug, exercise_id
                    """,
                    (learner_hash,),
                )
                return {"verify": verify or {}, "progress": list(cursor.fetchall())}
    except Exception as exc:
        raise AcademyRepositoryError("No se pudo consultar el progreso de Academy.") from exc


def save_personal_attempt(
    database_url: str,
    *,
    learner_hash: str,
    lesson_slug: str,
    exercise_id: str,
    correct: bool,
) -> dict[str, object]:
    import psycopg
    from psycopg.rows import dict_row

    try:
        with audited_connect(database_url, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO academy_personal_progress (
                      learner_hash, lesson_slug, exercise_id, attempts, completed, completed_at, last_correct
                    ) VALUES (%s, %s, %s, 1, %s, CASE WHEN %s THEN NOW() ELSE NULL END, %s)
                    ON CONFLICT (learner_hash, lesson_slug, exercise_id) DO UPDATE SET
                      attempts = academy_personal_progress.attempts + 1,
                      completed = academy_personal_progress.completed OR EXCLUDED.completed,
                      completed_at = COALESCE(academy_personal_progress.completed_at, EXCLUDED.completed_at),
                      last_correct = EXCLUDED.last_correct,
                      last_attempt_at = NOW()
                    RETURNING lesson_slug, exercise_id, attempts, completed, last_attempt_at, last_correct
                    """,
                    (learner_hash, lesson_slug, exercise_id, correct, correct, correct),
                )
                return dict(cursor.fetchone())
    except Exception as exc:
        raise AcademyRepositoryError("No se pudo guardar el progreso de Academy.") from exc


def load_organization_context(principal: AuthPrincipal) -> dict[str, object]:
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            SELECT
              COUNT(DISTINCT CASE WHEN event_type = 'sent' THEN user_id END) AS sent_subjects,
              COUNT(DISTINCT CASE WHEN event_type = 'click' THEN user_id END) AS clicked_subjects
            FROM events
            """
        )
        simulator = cursor.fetchone()
        cursor.execute(
            """
            SELECT risk_level, COUNT(*) AS analyses
            FROM email_ai_analyses
            WHERE created_at >= NOW() - INTERVAL '180 days'
            GROUP BY risk_level
            ORDER BY risk_level
            """
        )
        verify = list(cursor.fetchall())
        cursor.execute(
            """
            SELECT
              COUNT(DISTINCT learning_subject_hash) AS active_subjects,
              COUNT(*) AS attempted_exercises,
              COUNT(*) FILTER (WHERE completed) AS completed_exercises
            FROM academy_organization_progress
            """
        )
        progress = cursor.fetchone()
        cursor.execute(
            """
            SELECT lesson_slug,
                   COUNT(*) AS attempted_exercises,
                   COUNT(*) FILTER (WHERE completed) AS completed_exercises
            FROM academy_organization_progress
            GROUP BY lesson_slug
            ORDER BY lesson_slug
            """
        )
        lessons = list(cursor.fetchall())
        return {"simulator": simulator or {}, "verify": verify, "progress": progress or {}, "lessons": lessons}


def save_organization_attempt(
    principal: AuthPrincipal,
    *,
    lesson_slug: str,
    exercise_id: str,
    correct: bool,
) -> dict[str, object]:
    subject_hash = learning_subject_hash(f"{principal.organization_id}:{principal.user_id}")
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            INSERT INTO academy_organization_progress (
              id, organization_id, learning_subject_hash, subject_type,
              lesson_slug, exercise_id, attempts, completed, completed_at, last_correct
            ) VALUES (%s, %s::uuid, %s, 'member', %s, %s, 1, %s, CASE WHEN %s THEN NOW() ELSE NULL END, %s)
            ON CONFLICT (organization_id, learning_subject_hash, lesson_slug, exercise_id) DO UPDATE SET
              attempts = academy_organization_progress.attempts + 1,
              completed = academy_organization_progress.completed OR EXCLUDED.completed,
              completed_at = COALESCE(academy_organization_progress.completed_at, EXCLUDED.completed_at),
              last_correct = EXCLUDED.last_correct,
                      last_attempt_at = NOW()
            RETURNING lesson_slug, exercise_id, attempts, completed, last_attempt_at, last_correct
            """,
            (uuid4(), principal.organization_id, subject_hash, lesson_slug, exercise_id, correct, correct, correct),
        )
        saved = dict(cursor.fetchone())
        from .internal_workspace import audit,is_internal
        if is_internal(principal.organization_id):
            cursor.execute('RESET ROLE')
            audit(cursor.connection,principal,'operator_used_product','Academy')
        return saved


def load_organization_member_progress(principal: AuthPrincipal) -> list[dict[str, object]]:
    subject_hash = learning_subject_hash(f"{principal.organization_id}:{principal.user_id}")
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            SELECT lesson_slug, exercise_id, attempts, completed, last_attempt_at, last_correct
            FROM academy_organization_progress
            WHERE learning_subject_hash = %s AND subject_type = 'member'
            ORDER BY lesson_slug, exercise_id
            """,
            (subject_hash,),
        )
        return list(cursor.fetchall())


@contextmanager
def _organization_cursor(principal: AuthPrincipal):
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise AcademyRepositoryError("La base de datos de Academy no está configurada.")
    try:
        import psycopg
        from psycopg.rows import dict_row

        with audited_connect(database_url, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE hooklight_rls_runtime")
                cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (principal.organization_id,))
                cursor.execute("SELECT set_config('hooklight.actor_user_id', %s, TRUE)", (principal.user_id,))
                yield cursor
    except AcademyRepositoryError:
        raise
    except Exception as exc:
        raise AcademyRepositoryError("No se pudo consultar Academy para la organización.") from exc
