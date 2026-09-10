import argparse
import os
import secrets
from pathlib import Path


SECRET_FILES = {
    "hooklight_auth_signing_secret": 48,
    "hooklight_oidc_client_secret": 32,
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Hooklight runtime secret files without printing their values.")
    parser.add_argument("directory", type=Path, help="Existing or new private directory, for example /opt/hooklight/secrets")
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(args.directory, 0o700)
    except OSError:
        pass

    created = []
    for filename, byte_count in SECRET_FILES.items():
        target = args.directory / filename
        if target.exists():
            raise SystemExit(f"Refusing to overwrite existing secret file: {target}")
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(secrets.token_urlsafe(byte_count))
            stream.write("\n")
        created.append(target)

    print(f"Created {len(created)} secret files with private permissions. Values were not printed.")


if __name__ == "__main__":
    main()
