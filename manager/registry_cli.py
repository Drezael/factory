"""Local key initialization and masked token encryption; never writes plaintext."""
import argparse
import getpass
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import registry_credentials


def encrypt(repository, recipient, token):
    if (not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,99}/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}', repository)
            or '..' in repository or repository.endswith('.git')):
        raise ValueError('Expected GitHub OWNER/REPO')
    if not re.fullmatch(r'age1[023456789acdefghjklmnpqrstuvwxyz]{58}', recipient):
        raise ValueError('Expected an age X25519 public recipient')
    if not re.fullmatch(r'github_pat_[A-Za-z0-9_]{20,1000}', token):
        raise ValueError('Expected a fine-grained GitHub token, not a Classic token')
    payload = {'version': 2, 'repository': 'https://github.com/'+repository, 'clone_token': token}
    result = subprocess.run([registry_credentials.SOPS, 'encrypt', '--input-type', 'json', '--output-type', 'json',
                             '--age', recipient, '--encrypted-regex', '^clone_token$', '/dev/stdin'],
                            input=json.dumps(payload).encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            cwd='/', env={'PATH':'/usr/bin:/bin', 'HOME':'/nonexistent'}, check=True, timeout=10)
    sealed = result.stdout.decode('utf-8')
    registry_credentials.validate(sealed, repository)
    return sealed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    key = commands.add_parser('keygen')
    key.add_argument('--key-file', required=True, type=Path)
    seal = commands.add_parser('encrypt')
    seal.add_argument('repository')
    seal.add_argument('--recipient', required=True)
    seal.add_argument('--output', required=True, type=Path)
    seal.add_argument('--replace', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.command == 'keygen':
            if args.key_file.exists() or args.key_file.is_symlink():
                raise ValueError('Key already exists; it will never be overwritten')
            subprocess.run(['/usr/local/bin/age-keygen', '-o', str(args.key_file)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=10)
            recipient = subprocess.check_output(['/usr/local/bin/age-keygen', '-y', str(args.key_file)],
                                                 text=True, stderr=subprocess.DEVNULL, timeout=10).strip()
            print('Public recipient: '+recipient)
            print('Back up the private age.key separately; do not commit it to Git.')
        else:
            if not sys.stdin.isatty():
                raise ValueError('Use an interactive terminal for masked token input')
            if args.output.suffix != '.repo' or args.output.is_symlink():
                raise ValueError('Output must be a regular .repo path')
            if args.output.exists() and not args.replace:
                raise ValueError('Output exists; use --replace for deliberate token rotation')
            if args.output.exists():
                old = args.output.read_text()
                url = json.loads(old)['repository'] if old.lstrip().startswith('{') else old.strip()
                if url.lower().removesuffix('.git') != ('https://github.com/'+args.repository).lower():
                    raise ValueError('Existing entry belongs to a different repository')
            sealed = encrypt(args.repository, args.recipient, getpass.getpass('Fine-grained GitHub token (hidden): ').strip())
            with tempfile.NamedTemporaryFile(mode='w', dir=args.output.parent, prefix='.registry-encrypted-', delete=False) as target:
                os.chmod(target.name, 0o600)
                target.write(sealed)
                temp_name = target.name
            try:
                if args.replace:
                    os.replace(temp_name, args.output)
                else:
                    os.link(temp_name, args.output)
            finally:
                Path(temp_name).unlink(missing_ok=True)
            print('Encrypted registry entry written: '+args.output.name)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError):
        print('Registry credential operation failed; check arguments, key, output path and pinned crypto tools. No token was printed.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
