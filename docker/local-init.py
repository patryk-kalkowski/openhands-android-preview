"""Initialize only the dedicated local-stack project and token volumes."""
import os
import secrets
from pathlib import Path

token = Path('/tokens/build-tools-token')
if not token.exists():
    fd = os.open(token, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        stream.write(secrets.token_urlsafe(36) + '\n')
if token.is_symlink() or not token.is_file() or len(token.read_text().strip()) < 32:
    raise SystemExit('Invalid existing Build Tools token; refusing to replace it')
os.chown(token, 10001, 10001)
os.chmod(token, 0o400)
os.chown('/projects', 10001, 10001)
print('Local project and token volumes ready')
