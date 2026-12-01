from app.local_admin_bootstrap import prompt_for_password
from app.passwords import hash_password, verify_password


def test_password_hash_uses_random_salt_and_verifies():
    first = hash_password("local-password-2026")
    second = hash_password("local-password-2026")

    assert first.startswith("scrypt$")
    assert first != second
    assert verify_password("local-password-2026", first) is True
    assert verify_password("wrong-password-2026", first) is False


def test_password_hash_rejects_short_values():
    try:
        hash_password("short1")
    except ValueError as exc:
        assert "8" in str(exc)
    else:
        raise AssertionError("short password was accepted")


def test_password_hash_requires_letters_and_numbers():
    for value in ("solamenteletras", "1234567890"):
        try:
            hash_password(value)
        except ValueError as exc:
            assert "letras y números" in str(exc)
        else:
            raise AssertionError(f"accepted {value!r}")
    assert hash_password("clave2026").startswith("scrypt$")


def test_password_verifier_fails_closed_for_unknown_format():
    assert verify_password("local-password-2026", "plaintext") is False


def test_interactive_password_retries_after_mismatch(monkeypatch, capsys):
    answers = iter(("first-password-2026", "different-value", "valid-password-2026", "valid-password-2026"))
    monkeypatch.setattr("app.local_admin_bootstrap.getpass.getpass", lambda _prompt: next(answers))

    assert prompt_for_password() == "valid-password-2026"
    assert "no coinciden" in capsys.readouterr().out


def test_interactive_password_retries_after_short_value(monkeypatch, capsys):
    answers = iter(("short", "short", "valid-password-2026", "valid-password-2026"))
    monkeypatch.setattr("app.local_admin_bootstrap.getpass.getpass", lambda _prompt: next(answers))

    assert prompt_for_password() == "valid-password-2026"
    assert "8 caracteres" in capsys.readouterr().out


def test_password_hash_rejects_leaked_passwords_offline():
    # NIST SP 800-63B: además de la regla base, se rechazan contraseñas filtradas o comunes (lista local versionada).
    from app.passwords import LEAKED_MESSAGE, leaked_passwords
    assert len(leaked_passwords()) > 20000
    for value in ("password123", "PASSWORD123", "Password123", "qwerty123", "abc12345"):
        try:
            hash_password(value)
        except ValueError as exc:
            assert str(exc) == LEAKED_MESSAGE
        else:
            raise AssertionError(f"leaked password accepted: {value}")
    assert verify_password("Hooklight2026qa", hash_password("Hooklight2026qa"))


def test_leaked_list_only_keeps_passwords_that_pass_the_base_rule():
    import re
    from app.passwords import leaked_passwords
    for value in leaked_passwords():
        assert len(value) >= 8 and re.search(r"[^\W\d_]", value) and re.search(r"\d", value)
        assert value == value.casefold()
