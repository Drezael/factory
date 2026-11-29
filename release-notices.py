"""Index the license and attribution files shipped in a Docker filesystem."""
import base64
import hashlib
import json
from pathlib import PurePosixPath
import re
import sys
import tarfile


DOCUMENT = re.compile(
    r'^(?:licen[cs]es?|copying|copyright|notice|third[-_ ]party)'
    r'(?:$|[-_. ].*)',
    re.IGNORECASE,
)
MAX_DOCUMENT_BYTES = 8 * 1024 * 1024


def main():
    documents = {}
    files = {}
    with tarfile.open(fileobj=sys.stdin.buffer, mode='r|*') as archive:
        for item in archive:
            path = PurePosixPath(item.name)
            if not (DOCUMENT.fullmatch(path.name)
                    or any(part.casefold() in ('licenses', 'licences') for part in path.parts[:-1])):
                continue
            if item.issym() or item.islnk():
                files[str(path)] = {'link': item.linkname}
                continue
            if not item.isfile():
                continue
            if item.size > MAX_DOCUMENT_BYTES:
                files[str(path)] = {'size': item.size, 'status': 'exceeds document size limit'}
                continue
            with archive.extractfile(item) as license_file:
                content = license_file.read()
            digest = hashlib.sha256(content).hexdigest()
            files[str(path)] = {'sha256': digest}
            if digest not in documents:
                documents[digest] = base64.b64encode(content).decode('ascii')
    json.dump({'files': files, 'documents_base64_by_sha256': documents}, sys.stdout,
              sort_keys=True, separators=(',', ':'))
    sys.stdout.write('\n')


if __name__ == '__main__':
    main()
