"""Asignacion global de escenarios para la segmentacion del padron (Pedido 4).

Decide QUE correo de practica recibe cada persona (contenido), no CUANDO:
la fecha la sigue poniendo campaign_policy.plan(), que ya esquiva feriados.

Invariantes (pedido Segmentacion):
- Ninguna combinacion (area, marca, pretexto) se repite entre personas.
  Como el asunto deriva de area + pretexto, esto implica que no se repite
  marca + pretexto + asunto entre personas.
- Personas de una misma area reciben pretextos distintos mientras alcancen.
- Una persona puede recibir mas de un correo, nunca del mismo pretexto
  (ni de la misma marca, cuando hay marcas autorizadas).
- Funcion pura y determinista: mismo padron + misma semilla => misma salida.

PRETEXT_COUNT debe coincidir con la cantidad de blueprints de
campaign_generator._variant_blueprint. variant_number = pretext_index + 1.
"""
from __future__ import annotations

PRETEXT_COUNT = 4


def _rotation(seed: str, modulo: int) -> int:
    # Hash estable entre corridas (hash() de str esta aleatorizado por proceso).
    acc = 0
    for ch in seed:
        acc = (acc * 131 + ord(ch)) % 1_000_003
    return acc % modulo if modulo else 0


def assign_scenarios(participants, authorized_brands, *, emails_per_person: int = 1, seed: str = ""):
    """participants: iterable de dicts con 'participant_id', 'area', 'role'.
    authorized_brands: marcas autorizadas (vacio => remitente funcional, marca=None).

    Devuelve:
      {'assignments': {participant_id: [ {'brand', 'pretext_index', 'variant_number'} ]},
       'overflow':    [participant_id, ...],   # personas sin combos suficientes
       'combos_per_area': int}
    """
    brands = list(dict.fromkeys(authorized_brands)) or [None]
    combos_per_area = len(brands) * PRETEXT_COUNT
    used: set = set()            # (area, brand, pretext) a nivel global
    assignments: dict = {}
    overflow: list = []
    ordered = sorted(
        participants,
        key=lambda r: ((r.get("area") or ""), (r.get("role") or ""), str(r.get("participant_id"))),
    )
    for person in ordered:
        pid = person.get("participant_id")
        area = person.get("area") or "general"
        rot = _rotation(f"{seed}|{area}|{person.get('role') or ''}", PRETEXT_COUNT)
        picks: list = []
        taken_brands: set = set()
        taken_pretexts: set = set()
        candidates = [
            (brand, (rot + step) % PRETEXT_COUNT)
            for brand in brands
            for step in range(PRETEXT_COUNT)
        ]
        for brand, pretext in candidates:
            if len(picks) >= emails_per_person:
                break
            if (area, brand, pretext) in used:
                continue
            if pretext in taken_pretexts:
                continue
            if brand is not None and brand in taken_brands:
                continue
            used.add((area, brand, pretext))
            taken_pretexts.add(pretext)
            taken_brands.add(brand)
            picks.append({"brand": brand, "pretext_index": pretext, "variant_number": pretext + 1})
        if len(picks) < emails_per_person:
            overflow.append(pid)
        assignments[pid] = picks
    return {"assignments": assignments, "overflow": overflow, "combos_per_area": combos_per_area}
