"""Verify: el tope técnico diario se avisa como tal (y no como «sin límite»)."""
import pytest


def test_verify_security_limit_distinguishes_daily_cap_from_short_pause():
    from datetime import datetime, timedelta, timezone
    from fastapi import HTTPException
    from app.entitlements import require_available
    from app.models import VerifyQuotaResponse
    ahora = datetime.now(timezone.utc)
    for faltan, texto in ((timedelta(hours=20), 'Llegaste al tope diario de seguridad de Verify. Se renueva el'),
                          (timedelta(seconds=40), 'Alcanzaste un límite de seguridad de Verify. Podés volver a consultar el')):
        cuota = VerifyQuotaResponse(plan='plus', remaining=0, security_limited=True, next_available_at=ahora + faltan)
        with pytest.raises(HTTPException) as error:
            require_available(cuota)
        assert error.value.status_code == 429 and error.value.detail.startswith(texto)
        assert int(error.value.headers['Retry-After']) > 0
