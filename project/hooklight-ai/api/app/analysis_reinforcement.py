"""Optional second opinion. Rules remain authoritative, including on provider failure."""
import json


def reinforce(result, payload):
    from .risk_engine import score_to_level, level_to_action
    from .models import RiskReason
    from .platform_settings import value
    from .ai_provider import get_ai_provider
    try:
        if not value('analysis_ai'):
            return result.model_copy(update={'ai_status':'disabled'})
        provider = get_ai_provider()
        if provider is None:
            return result.model_copy(update={'ai_status':'unavailable'})
        provider.request_timeout = 3
        # Never send message text, mailbox, URLs, attachment names or catalog identities.
        signals = {'rules_score':result.rules_score,
                   'signals':[{'code':r.code,'weight':r.weight} for r in result.reasons]}
        answer = provider.generate_json(json.dumps(signals), system_prompt=
            'Segunda opinión de phishing basada solo en señales técnicas. Las reglas son la base. '
            'Devolvé JSON con score entero 0–100 y explanation breve en español. No afirmes identidades ni certeza de fraude.')
        score, explanation = answer.get('score'), answer.get('explanation')
        if type(score) is not int or not 0 <= score <= 100 or not isinstance(explanation,str) or not explanation.strip():
            return result.model_copy(update={'ai_status':'invalid_response'})
        score = max(result.risk_score, min(score, result.risk_score + 20))
        level = score_to_level(score)
        reason = RiskReason(code='ai_reinforcement', weight=score-result.risk_score,
            description='Segunda opinión de IA: '+explanation.strip()[:400],
            evidence={'provider_score':answer['score'],'maximum_reinforcement':20})
        return result.model_copy(update={'risk_score':score,'risk_level':level,'ai_status':'available',
            'reasons':[*result.reasons,reason], 'suggested_action':level_to_action(level)})
    except Exception:
        # Includes absent credentials, settings DB errors, timeout, malformed JSON and provider errors.
        return result.model_copy(update={'ai_status':'unavailable'})
