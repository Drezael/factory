"""Install pinned official release binaries, checking each architecture's hash."""
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tarfile
from urllib.request import urlopen

lock = json.loads(Path(sys.argv[1]).read_text())
arch = sys.argv[2]
if arch not in ('amd64', 'arm64'):
    raise SystemExit('Unsupported crypto tools architecture')
epoch = int(os.environ.get('SOURCE_DATE_EPOCH', '1795824000'))
for name, tool in lock.items():
    version = tool['version']
    asset = f'sops-v{version}.linux.{arch}' if name == 'sops' else f'age-v{version}-linux-{arch}.tar.gz'
    url = f'https://github.com/{tool["repository"]}/releases/download/v{version}/{asset}'
    with urlopen(url, timeout=90) as response:
        content = response.read(150_000_001)
    if len(content) > 150_000_000 or hashlib.sha256(content).hexdigest() != tool[arch]:
        raise SystemExit('Crypto tool checksum mismatch')
    binaries = {'sops': content} if name == 'sops' else {}
    if name == 'age':
        with tarfile.open(fileobj=io.BytesIO(content), mode='r:gz') as archive:
            for binary in ('age', 'age-keygen'):
                member = archive.getmember('age/'+binary)
                if not member.isfile() or member.size > 50_000_000:
                    raise SystemExit('Unexpected age release archive')
                binaries[binary] = archive.extractfile(member).read()
    for binary, data in binaries.items():
        target = Path('/usr/local/bin')/binary
        target.write_bytes(data)
        target.chmod(0o755)
        os.utime(target, (epoch, epoch))
