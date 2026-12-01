"""Bounded, age-only SOPS checkout credentials. No decrypted value is persisted."""
import json
import os
from pathlib import Path
import re
import stat
import subprocess

MAX_BYTES = 16384
KEY_FILE = Path('/run/factory-registry-secrets/age.key')
SOPS = '/usr/local/bin/sops'


class CredentialError(ValueError):
    pass


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise CredentialError('Duplicate registry credential field')
        result[key] = value
    return result


def document(text):
    if not isinstance(text, str) or len(text) > MAX_BYTES:
        raise CredentialError('Invalid encrypted checkout credential')
    try:
        if len(text.encode('utf-8')) > MAX_BYTES:
            raise ValueError()
        data = json.loads(text, object_pairs_hook=unique_object)
    except (ValueError, RecursionError, UnicodeError):
        raise CredentialError('Invalid encrypted checkout credential') from None
    if (not isinstance(data, dict) or set(data) != {'version', 'repository', 'clone_token', 'sops'}
            or type(data['version']) is not int or data['version'] != 2
            or not isinstance(data['repository'], str)
            or not re.fullmatch(r'https://github\.com/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}', data['repository'])
            or '..' in data['repository']
            or data['repository'].endswith('.git')
            or not isinstance(data['clone_token'], str)
            or not data['clone_token'].startswith('ENC[AES256_GCM,') or not data['clone_token'].endswith(',type:str]')):
        raise CredentialError('Invalid encrypted checkout credential')
    meta = data['sops']
    # Do not let untrusted registry data select KMS, key services, SSH or age plugins.
    if (not isinstance(meta, dict) or set(meta) != {'age', 'encrypted_regex', 'lastmodified', 'mac', 'version'}
            or meta['encrypted_regex'] != '^clone_token$'
            or any(not isinstance(meta[k], str) for k in ('lastmodified', 'mac', 'version'))
            or not meta['mac'].startswith('ENC[AES256_GCM,')
            or not isinstance(meta['age'], list) or not 1 <= len(meta['age']) <= 4):
        raise CredentialError('Unsupported registry encryption metadata')
    for recipient in meta['age']:
        if (not isinstance(recipient, dict) or set(recipient) != {'recipient', 'enc'}
                or not isinstance(recipient['recipient'], str)
                or not re.fullmatch(r'age1[023456789acdefghjklmnpqrstuvwxyz]{58}', recipient['recipient'])
                or not isinstance(recipient['enc'], str) or len(recipient['enc']) > 4096
                or not recipient['enc'].startswith('-----BEGIN AGE ENCRYPTED FILE-----\n')
                or not recipient['enc'].endswith('-----END AGE ENCRYPTED FILE-----\n')):
            raise CredentialError('Unsupported registry encryption recipient')
    return data


def validate(text, repository):
    data = document(text)
    if data['repository'].removeprefix('https://github.com/').lower() != repository.lower():
        raise CredentialError('Checkout credential repository mismatch')
    return data


def decrypt(text, repository):
    validate(text, repository)
    fd = None
    try:
        fd = os.open(KEY_FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or not 1 <= info.st_size <= MAX_BYTES:
            raise CredentialError('Invalid registry decryption key permissions or type')
        key = os.read(fd, MAX_BYTES + 1).decode('ascii')
        identities = [line for line in key.splitlines() if line and not line.startswith('#')]
        if not identities or any(not re.fullmatch(r'AGE-SECRET-KEY-1[0-9A-Z]{20,100}', line) for line in identities):
            raise CredentialError('Invalid registry decryption key type')
        os.lseek(fd, 0, os.SEEK_SET)
        # A fixed executable, inherited descriptor and minimal environment prevent
        # key-path injection and inherited cloud/provider credential discovery.
        result = subprocess.run([SOPS, 'decrypt', '--input-type', 'json', '--output-type', 'json', '/dev/stdin'],
                                input=text.encode('utf-8'), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                env={'PATH': '/usr/bin:/bin', 'HOME': '/nonexistent',
                                     'SOPS_AGE_KEY_FILE': f'/proc/self/fd/{fd}'},
                                pass_fds=(fd,), cwd='/', timeout=10, check=True)
        if len(result.stdout) > MAX_BYTES:
            raise CredentialError('Decrypted registry credential exceeds limit')
        plain = json.loads(result.stdout, object_pairs_hook=unique_object)
        if (not isinstance(plain, dict) or set(plain) != {'version', 'repository', 'clone_token'}
                or type(plain['version']) is not int or plain['version'] != 2
                or plain['repository'] != document(text)['repository']
                or not isinstance(plain['clone_token'], str)
                or not re.fullmatch(r'github_pat_[A-Za-z0-9_]{20,1000}', plain['clone_token'])):
            raise CredentialError('Invalid decrypted checkout credential')
        return plain['clone_token']
    except (OSError, ValueError, UnicodeError, RecursionError, subprocess.SubprocessError):
        raise CredentialError('Registry credential could not be decrypted; check the host key and encrypted entry') from None
    finally:
        if fd is not None:
            os.close(fd)
