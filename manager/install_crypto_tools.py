"""Build pinned crypto sources with reviewed dependency locks and Go toolchain.

The Go compiler and module cache exist only in the build stage. Runtime receives
three static binaries, their exact build inputs and dependency license notices.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
from urllib.parse import quote
from urllib.request import urlopen

MAX_DOWNLOAD = 200_000_000


def download(url, digest):
    with urlopen(url, timeout=90) as response:
        content = response.read(MAX_DOWNLOAD + 1)
    if len(content) > MAX_DOWNLOAD or hashlib.sha256(content).hexdigest() != digest:
        raise ValueError('Crypto build input checksum or size mismatch')
    return content


def extract(content, directory):
    with tarfile.open(fileobj=io.BytesIO(content), mode='r:gz') as archive:
        archive.extractall(directory, filter='data')
    roots = list(directory.iterdir())
    if len(roots) != 1 or not roots[0].is_dir() or roots[0].is_symlink():
        raise ValueError('Unexpected source archive layout')
    return roots[0]


def run(args, cwd, env):
    subprocess.run(args, cwd=cwd, env=env, check=True)


def licenses(go, source, env, destination, packages):
    # Index modules actually linked into the shipped commands, rather than
    # unused modules in the complete (lazily downloaded) dependency graph.
    raw = subprocess.check_output([go, 'list', '-deps', '-json=Module', *packages],
                                  cwd=source, env=env, text=True)
    decoder = json.JSONDecoder()
    seen = set()
    while raw.strip():
        package, end = decoder.raw_decode(raw.lstrip())
        raw = raw.lstrip()[end:]
        value = package.get('Module')
        if not value or value['Path'] in seen:
            continue
        seen.add(value['Path'])
        if not value.get('Dir'):
            raise ValueError('Module source missing for license indexing')
        directory = Path(value['Dir'])
        target = destination / quote(value['Path'] + '@' + value.get('Version', 'source'), safe='')
        for path in directory.iterdir():
            if path.is_file() and path.name.lower().startswith(('license', 'copying', 'notice', 'copyright')):
                target.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target/path.name)


def main():
    lock_path = Path(sys.argv[1])
    build_arch, target_arch = sys.argv[2:4]
    output = Path(sys.argv[4])
    if build_arch not in ('amd64', 'arm64') or target_arch not in ('amd64', 'arm64'):
        raise SystemExit('Unsupported crypto tools architecture')
    lock = json.loads(lock_path.read_text())
    if lock['format'] != 2:
        raise SystemExit('Unsupported crypto source lock')
    epoch = int(os.environ.get('SOURCE_DATE_EPOCH', '1795824000'))
    (output/'bin').mkdir(parents=True)
    (output/'licenses').mkdir()
    (output/'build-inputs').mkdir()
    shutil.copyfile(lock_path, output/'build-inputs/crypto-tools.lock')
    with tempfile.TemporaryDirectory(prefix='factory-crypto-build-') as temporary:
        work = Path(temporary)
        toolchain = lock['go']['archives'][build_arch]
        go_root = extract(download(toolchain['url'], toolchain['sha256']), work/'toolchain')
        go = str(go_root/'bin/go')
        env = {'PATH':str(go_root/'bin')+':/usr/bin:/bin', 'HOME':str(work),
               'GOTOOLCHAIN':'local', 'GOPROXY':'https://proxy.golang.org', 'GOSUMDB':'sum.golang.org',
               'GOPATH':str(work/'gopath'), 'GOCACHE':str(work/'cache'), 'CGO_ENABLED':'0',
               'GOOS':'linux', 'GOARCH':target_arch, 'GOMAXPROCS':'4', 'GOFLAGS':'-mod=readonly'}
        if subprocess.check_output([go,'version'], env=env, text=True).split()[2] != lock['go']['version']:
            raise ValueError('Crypto toolchain version mismatch')
        shutil.copyfile(go_root/'LICENSE', output/'licenses/Go-LICENSE')
        for name, tool in lock['tools'].items():
            source = extract(download(tool['url'], tool['sha256']), work/name)
            modules = lock_path.parent/'modules'/name
            for filename in ('go.mod', 'go.sum'):
                shutil.copyfile(modules/filename, source/filename)
                target = output/'build-inputs'/name
                target.mkdir(exist_ok=True)
                shutil.copyfile(modules/filename, target/filename)
            run([go,'mod','download'], source, env)
            run([go,'mod','verify'], source, env)
            version = tool['version']+'+'+tool['build_revision']
            binaries = {'sops':'./cmd/sops'} if name == 'sops' else {'age':'./cmd/age','age-keygen':'./cmd/age-keygen'}
            for binary, package in binaries.items():
                symbol = 'github.com/getsops/sops/v3/version.Version' if name == 'sops' else 'main.Version'
                flags = '-s -w -buildid= -X '+symbol+'='+version
                run([go,'build','-trimpath','-buildvcs=false','-ldflags',flags,
                     '-o',str(output/'bin'/binary),package], source, env)
            licenses(go, source, env, output/'licenses/dependencies', list(binaries.values()))
    for path in output.rglob('*'):
        if path.is_file():
            path.chmod(0o755 if path.parent.name == 'bin' else 0o644)
        os.utime(path, (epoch, epoch))


if __name__ == '__main__':
    main()
