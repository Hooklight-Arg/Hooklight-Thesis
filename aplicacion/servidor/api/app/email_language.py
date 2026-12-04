"""Bounded request/negation patterns; mentions alone are not requests."""
import re
import unicodedata


def fold(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', value or '').casefold() if not unicodedata.combining(c))


DATA = r'(?:contrasena|password|passcode|token|codigo de seguridad|security code|tarjeta|credit card|card number|dni|cuil|cuit|clave|pin|credentials|credenciales)'
REQUEST = r'(?:ingres[ae](?:r)?|introduzca|escrib[ai]|indi(?:que|ca)|inform[ae]|proporcion[ae]|envi[ae]|compart[aei]|entreg[au]e?|confirm[ae](?:r)?|verifi(?:que|ca|car)|actuali(?:ce|za)|enter|type|provide|send|share|submit|confirm|verify|update)'
NEGATION = re.compile(r"\b(?:no|nunca|jamas|evite|never|avoid|without|do not|don['’]?t|not required|no solicitamos)\b")


def requests_sensitive_data(value):
    for clause in re.split(r'[.!?;\n]', fold(value)):
        # Keep each match local: an unrelated earlier negation does not bless a
        # later request. Conversely a quoted preventive instruction is excluded.
        for match in re.finditer(r'\b'+REQUEST+r'\b[^.!?;\n]{0,80}?\b'+DATA+r'\b', clause):
            before = clause[max(0, match.start()-45):match.start()]
            if not NEGATION.search(before) and not NEGATION.search(match[0]):
                return True
    return False


def has_action(value):
    value=fold(value)
    return bool(re.search(r'\b(?:verifique|verifica|verificar|confirme|confirma|confirmar|acceda|accede|acceder|haga clic|hace clic|ingrese|ingresa|revise|revisa|actualice|actualiza|click|verify|confirm|sign in)\b',value))


def has_urgency(value):
    value=fold(value)
    return bool(re.search(r'\b(?:urgente|ultimo aviso|suspendid[ao]|bloquead[ao]|vence hoy|verificar ahora|verifique ahora|accion requerida|acceso pendiente|su cuenta sera|revision de acceso|acceso sera|permiso pendiente|permiso.{0,25}(?:vence|revocado)|urgent|final notice|account will be|access pending)\b', value))
