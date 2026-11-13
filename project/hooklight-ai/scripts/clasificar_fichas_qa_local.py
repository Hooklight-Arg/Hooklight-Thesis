"""Clasifica las cinco fichas históricas con la operación auditada de Hooklight."""

import argparse
import json
import os
from uuid import UUID, uuid4

import psycopg
from psycopg.rows import dict_row


FICHAS = (
    ("99999999-9999-4999-8999-999999999901", "Partner QA LOCAL", "Prueba histórica de Partner en LOCAL."),
    ("9ea33cbe-617c-4562-8d07-803f93c2832b", "Hooklight QA live ce7afcf2", "Prueba histórica de envío en LOCAL."),
    ("c291935c-931f-49eb-a289-72d7879f4cd0", "QA visual descartable Hooklight", "Prueba histórica de presentación visual."),
    ("05c0e178-07d0-4a6a-a5f4-854ae60801c9", "QA visual circuito 20260923", "Prueba histórica del circuito visual."),
    ("fbe67ede-ca9e-47eb-9e2b-53f2752f3a70", "Organizacion QA n8n c21640a4", "Prueba histórica de integración con n8n."),
)
PIEDRA = {
    "5d465fbb-a23e-4a06-82d9-8489b524fc4b": "Piedra Americana",
    "729ea20a-4bc2-4d47-8a38-cbc9c77ea4e8": "Piedra Americana S.A.",
}
ARCHIVE_REASON = "Archivo lógico de las dos fichas de prueba Piedra Americana, aprobado en la primera pasada de QA."


def leer_ficha(cursor, organization_id):
    return cursor.execute("""
        SELECT o.name, c.archived, c.classification, c.version, c.reason,
               c.deleted_at, c.purged_at,
               (SELECT array_agg(id ORDER BY id) FROM organization_classification_history
                 WHERE organization_id = o.id) AS historial,
               (SELECT md5(string_agg(to_jsonb(x)::text, ',' ORDER BY x.id)) FROM campaigns x
                 WHERE x.organization_id = o.id) AS campanas,
               (SELECT md5(string_agg(to_jsonb(x)::text, ',' ORDER BY x.id)) FROM intake_submissions x
                 WHERE x.organization_id = o.id) AS altas,
               (SELECT md5(to_jsonb(x)::text) FROM organization_reviews x
                 WHERE x.organization_id = o.id) AS revision
          FROM organizations o JOIN organization_classifications c ON c.organization_id = o.id
         WHERE o.id = %s FOR UPDATE OF c
    """, (organization_id,)).fetchone()


def clasificar(cursor, actor, request_id):
    if cursor.execute("SELECT hooklight_platform_role(%s) AS role", (actor,)).fetchone()["role"] != "platform_admin":
        raise ValueError("La operación requiere un Administrador activo.")

    cursor.execute("""
        SELECT set_config('hooklight.actor_user_id', %s, true),
               set_config('hooklight.audit_actor_id', %s, true),
               set_config('hooklight.audit_role', 'platform_admin', true),
               set_config('hooklight.audit_kind', 'human', true),
               set_config('hooklight.audit_request_id', %s, true),
               set_config('hooklight.audit_action', 'Clasificó una ficha histórica de QA', true)
    """, (str(actor), str(actor), request_id))

    evidencia = []
    for raw_id, name, reason in FICHAS:
        organization_id = UUID(raw_id)
        before = leer_ficha(cursor, organization_id)
        if not before or before["name"] != name or not before["archived"] or before["deleted_at"] or before["purged_at"]:
            raise ValueError(f"La ficha esperada no está archivada o cambió de identidad: {name}")
        if before["classification"] == "qa" and before["reason"] == reason:
            evidencia.append({"id": raw_id, "antes": before, "despues": before, "actualizada": False})
            continue
        if before["classification"] != "unclassified":
            raise ValueError(f"La ficha {name} ya tiene otra clasificación o motivo.")

        cursor.execute("SET LOCAL ROLE hooklight_rls_runtime")
        cursor.execute("SELECT set_config('hooklight.organization_id', %s, true)", (raw_id,))
        cursor.execute("SELECT hooklight_update_organization_classification(%s, %s, %s, 'qa', true, %s)",
                       (actor, organization_id, before["version"], reason))
        cursor.execute("RESET ROLE")

        after = leer_ficha(cursor, organization_id)
        old_history = set(before["historial"] or [])
        new_history = set(after["historial"] or [])
        if (after["classification"] != "qa" or not after["archived"]
                or after["version"] != before["version"] + 1
                or not old_history <= new_history or len(new_history - old_history) != 1
                or any(after[key] != before[key] for key in ("campanas", "altas", "revision"))):
            raise ValueError(f"La clasificación o el historial de {name} no coincide con lo esperado.")

        history_id, = new_history - old_history
        audit = cursor.execute("""
            SELECT id FROM platform_operation_audit
             WHERE actor_user_id = %s AND actor_role = 'platform_admin' AND request_id = %s
               AND resource_type = 'organization_classification_history' AND resource_id = %s
               AND organization_id_snapshot = %s
        """, (actor, request_id, str(history_id), organization_id)).fetchone()
        if not audit:
            raise ValueError(f"Falta el registro de Auditoría para {name}.")
        evidencia.append({"id": raw_id, "antes": before, "despues": after, "actualizada": True,
                          "auditoria_id": audit["id"]})
    return evidencia


def archivar_piedra(cursor, actor, request_id):
    before = {}
    targets = []
    for organization_id, name in PIEDRA.items():
        row = leer_ficha(cursor, UUID(organization_id))
        if not row or row["name"] != name or row["deleted_at"] or row["purged_at"]:
            raise ValueError(f"Cambió la identidad o el estado de {name}.")
        before[organization_id] = row
        if not row["archived"]:
            targets.append({"id": organization_id, "name": name, "version": row["version"]})
    if not targets:
        return []

    cursor.execute("""
        SELECT set_config('hooklight.organization_id', '', true),
               set_config('hooklight.read_scope', 'global', true),
               set_config('hooklight.token_kind', 'user', true),
               set_config('hooklight.audit_action', 'Archivó fichas de prueba Piedra Americana', true)
    """)
    cursor.execute("SET LOCAL ROLE hooklight_rls_runtime")
    result = cursor.execute("""
        SELECT hooklight_apply_organization_batch(
            %s, %s, md5(%s), 'archive', %s::jsonb,
            extract(epoch FROM clock_timestamp() + interval '60 seconds')::double precision, %s
        ) AS resultado
    """, (actor, UUID(request_id), json.dumps(targets), json.dumps(targets), ARCHIVE_REASON)).fetchone()["resultado"]
    cursor.execute("RESET ROLE")
    if result["count"] != len(targets):
        raise ValueError("El lote de archivo no coincide con las fichas seleccionadas.")
    for target in targets:
        organization_id = target["id"]
        after = leer_ficha(cursor, UUID(organization_id))
        previous = before[organization_id]
        if (not after["archived"] or after["version"] != previous["version"] + 1
                or not set(previous["historial"] or []) <= set(after["historial"] or [])
                or any(after[key] != previous[key] for key in ("campanas", "altas", "revision", "classification"))):
            raise ValueError(f"El archivo o el historial de {target['name']} no coincide con lo esperado.")
    return result["items"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--actor", type=UUID, required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--aplicar", action="store_true")
    parser.add_argument("--archivar-piedra", action="store_true")
    args = parser.parse_args()
    with psycopg.connect(os.environ["HOOKLIGHT_DATABASE_URL"], row_factory=dict_row) as connection:
        if connection.info.dbname != args.base:
            raise ValueError("La conexión no apunta a la base esperada.")
        request_id = str(uuid4())
        evidencia = clasificar(connection, args.actor, request_id)
        piedra = archivar_piedra(connection, args.actor, request_id) if args.archivar_piedra else []
        if not args.aplicar:
            connection.rollback()
    print(json.dumps({"base": args.base, "persistido": args.aplicar, "operacion": request_id,
                      "fichas": evidencia, "piedra": piedra}, default=str, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
