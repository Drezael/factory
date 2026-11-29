"""Build upstream curl fixes as ABI-compatible, versioned Debian packages."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
from urllib.request import urlopen

VERSION = '8.23.0'
SHA256 = '8dadd7d2536a314f982ad05a651b713f426bf7d02cc2c76cffb9796f2218e6c5'
source = Path('/tmp/curl-source')
source.mkdir()
archive = Path('/tmp/curl.tar.xz')
archive.write_bytes(urlopen(f'https://curl.se/download/curl-{VERSION}.tar.xz', timeout=90).read())
if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
    raise ValueError('curl source checksum mismatch')
with tarfile.open(archive) as tar:
    tar.extractall(source, filter='data')
source = source / f'curl-{VERSION}'
# Debian keeps the GnuTLS symbol namespace at CURL_GNUTLS_3, while the
# library SONAME is libcurl-gnutls.so.4. Preserve both parts of that ABI.
p = source / 'lib/CMakeLists.txt'
text = p.read_text()
old = 'set(CURL_LIBCURL_VERSIONED_SYMBOLS_SONAME ${_cmakesoname})'
assert text.count(old) == 1
p.write_text(text.replace(old, 'if(CURL_USE_GNUTLS)\n      set(CURL_LIBCURL_VERSIONED_SYMBOLS_SONAME 3)\n    else()\n      '+old+'\n    endif()'))
arch = subprocess.check_output(['dpkg', '--print-architecture'], text=True).strip()
triplet = subprocess.check_output(['dpkg-architecture', '-qDEB_HOST_MULTIARCH'], text=True).strip()
output = Path('/out')
output.mkdir()
env = {**os.environ, 'SOURCE_DATE_EPOCH': os.environ.get('SOURCE_DATE_EPOCH', '1795824000')}

def run(*cmd):
    subprocess.run(list(map(str, cmd)), check=True, env=env)

def package(name, files):
    root = Path('/tmp') / ('package-' + name)
    (root / 'DEBIAN').mkdir(parents=True)
    depends = subprocess.check_output(['dpkg-query', '-W', '-f=${Depends}', name], text=True).strip()
    # The CLI and libraries are upgraded together, retaining Debian dependency names.
    depends = depends.replace('8.14.1-2+deb13u7', VERSION+'-1+factory1')
    control = f'Package: {name}\nSource: curl\nVersion: {VERSION}-1+factory1\nArchitecture: {arch}\nMaintainer: Factory maintainers\nSection: libs\nPriority: optional\n'
    if depends:
        control += 'Depends: '+depends+'\n'
    control += 'Description: Upstream curl security release, built for Factory\n'
    (root / 'DEBIAN/control').write_text(control)
    for origin, target in files:
        destination = root / str(target).lstrip('/')
        destination.parent.mkdir(parents=True, exist_ok=True)
        if origin.is_symlink():
            destination.symlink_to(os.readlink(origin))
        else:
            shutil.copyfile(origin, destination)
            destination.chmod(origin.stat().st_mode & 0o777)
    notice = root / f'usr/share/doc/{name}/copyright'
    notice.parent.mkdir(parents=True, exist_ok=True)
    notice.write_bytes((source/'COPYING').read_bytes())
    run('dpkg-deb', '--root-owner-group', '--build', root, output/(name+'.deb'))

for tls, lib, deb in [('OPENSSL','curl','libcurl4t64'), ('GNUTLS','curl-gnutls','libcurl3t64-gnutls')]:
    build = Path('/tmp') / ('curl-build-'+tls)
    run('cmake','-S',source,'-B',build,'-DCMAKE_BUILD_TYPE=Release',
        '-DCMAKE_INSTALL_PREFIX=/usr', '-DCMAKE_INSTALL_LIBDIR=lib/'+triplet,
        '-DBUILD_SHARED_LIBS=ON','-DBUILD_STATIC_LIBS=OFF','-DBUILD_TESTING=OFF',
        '-DCURL_USE_OPENSSL='+('ON' if tls=='OPENSSL' else 'OFF'),
        '-DCURL_USE_GNUTLS='+('ON' if tls=='GNUTLS' else 'OFF'),
        '-DCURL_LIBCURL_VERSIONED_SYMBOLS=ON','-DLIBCURL_OUTPUT_NAME=lib'+lib,
        '-DCURL_USE_LIBSSH2=ON','-DCURL_USE_GSSAPI=ON','-DCURL_ZSTD=ON',
        '-DCURL_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt','-DCURL_CA_PATH=/etc/ssl/certs')
    run('cmake','--build',build,'--parallel','2')
    stage = Path('/tmp') / ('curl-stage-'+tls)
    subprocess.run(['cmake','--install',str(build)], env={**env,'DESTDIR':str(stage)}, check=True)
    libdir = stage / 'usr/lib' / triplet
    libraries = [(p,Path('usr/lib')/triplet/p.name) for p in libdir.glob('lib'+lib+'.so*')]
    assert libraries
    package(deb,libraries)
    if tls=='OPENSSL':
        package('curl',[(stage/'usr/bin/curl',Path('usr/bin/curl'))])
