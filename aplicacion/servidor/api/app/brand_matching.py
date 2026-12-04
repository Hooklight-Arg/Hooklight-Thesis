import re
import unicodedata
from difflib import SequenceMatcher

from .models import BrandCatalogCandidate, BrandMatchRequest, BrandMatchResponse


def normalize_brand_name(value: str) -> str:
    text = unicodedata.normalize("NFKD", value)
    text = "".join(character for character in text if not unicodedata.combining(character))
    text = re.sub(r"[^a-zA-Z0-9]+", " ", text.lower())
    return " ".join(text.split())


def match_brand(request: BrandMatchRequest) -> BrandMatchResponse:
    normalized = normalize_brand_name(request.submitted_name)
    best_candidate: BrandCatalogCandidate | None = None
    best_score = 0.0
    best_type = "new"

    for candidate in request.candidates:
        names = [(candidate.canonical_name, "canonical")]
        names.extend((alias, "alias") for alias in candidate.aliases)
        for candidate_name, source_type in names:
            candidate_normalized = normalize_brand_name(candidate_name)
            if normalized == candidate_normalized:
                return BrandMatchResponse(
                    normalized_name=normalized,
                    match_type="exact" if source_type == "canonical" else "alias",
                    confidence=1.0,
                    matched_brand=candidate,
                    requires_confirmation=False,
                )

            score = SequenceMatcher(None, normalized, candidate_normalized).ratio()
            if request.sector and candidate.sector:
                if normalize_brand_name(request.sector) == normalize_brand_name(candidate.sector):
                    score = min(1.0, score + 0.05)
            if score > best_score:
                best_score = score
                best_candidate = candidate
                best_type = "similar"

    if best_candidate is not None and best_score >= 0.78:
        return BrandMatchResponse(
            normalized_name=normalized,
            match_type=best_type,
            confidence=round(best_score, 3),
            matched_brand=best_candidate,
            requires_confirmation=True,
        )

    return BrandMatchResponse(
        normalized_name=normalized,
        match_type="new",
        confidence=round(best_score, 3),
        matched_brand=None,
        requires_confirmation=True,
    )
