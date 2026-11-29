"""Report distinct high-priority advisories and packages requiring license review."""

import argparse
import csv
import gzip
import json
from collections import defaultdict
from pathlib import Path
import re
import sys


UNKNOWN_LICENSES = {None, '', 'NOASSERTION', 'NONE'}
DEBIAN_SOURCE = {
    'libcurl3-gnutls': 'curl', 'libcurl4': 'curl',
    'libcurl3t64-gnutls': 'curl', 'libcurl4t64': 'curl',
    'libc-bin': 'glibc', 'libc-dev-bin': 'glibc', 'libc6': 'glibc', 'libc6-dev': 'glibc',
    'libsqlite3-0': 'sqlite3',
    'libpam-modules': 'pam', 'libpam-modules-bin': 'pam', 'libpam-runtime': 'pam', 'libpam0g': 'pam',
}
ALPINE_SOURCE = {'libcrypto3': 'openssl', 'libssl3': 'openssl', 'krb5-libs': 'krb5'}
UPSTREAM_LICENSES = {
    ('github.com/moby/sys/user', 'v0.4.1'): 'upstream/moby-sys-user-0.4.1.LICENSE',
    ('github.com/tianon/gosu', 'v1.20.0'): 'upstream/gosu-1.20.LICENSE',
    ('golang.org/x/sys', 'v0.1.0'): 'upstream/golang-sys-0.1.0.LICENSE',
    ('postgresql', '17.12'): 'upstream/postgresql-17.12.COPYRIGHT',
    ('@n8n/sandbox-client', '0.1.1'): 'upstream/n8n-sandbox-client-0.1.1.LICENSE.md',
    ('js-nacl', '1.4.0'): 'upstream/js-nacl-1.4.0.NOTICE.md',
}
MISSING_VERSION_NOTICES = {
    ('@getzep/zep-cloud', '1.0.6'): 'https://github.com/getzep/zep-js/tree/v1.0.6',
    ('@getzep/zep-js', '2.0.2'): 'https://github.com/getzep/zep-js/tree/v2.0.2',
    ('dreamopt', '0.8.0'): 'https://github.com/andreyvit/dreamopt.js/tree/v0.8.0',
}
NPM_ROOT = re.compile(r'/node_modules/((?:@[^/]+/)?[^/]+)')


def report(root, image, kind):
    digest = image['image_id'].removeprefix('sha256:')
    with gzip.open(root / f'{digest}.{kind}.json.gz', 'rt', encoding='utf-8') as file:
        return json.load(file)


def source_component(namespace, package):
    if namespace.startswith('debian:'):
        return DEBIAN_SOURCE.get(package, package)
    if namespace.startswith('alpine:'):
        return ALPINE_SOURCE.get(package, package)
    return package


def advisory_rows(root, images):
    groups = defaultdict(lambda: {'copies': set(), 'fixes': set()})
    for image in images:
        for match in report(root, image, 'vulnerabilities')['matches']:
            advisory, package = match['vulnerability'], match['artifact']
            severity, fix = advisory['severity'], advisory.get('fix', {})
            if severity != 'Critical' and (severity != 'High' or fix.get('state') != 'fixed'):
                continue
            namespace = advisory['namespace']
            component = source_component(namespace, package['name'])
            key = (severity, namespace, advisory['id'], component, package['version'],
                   fix.get('state') or 'unspecified')
            group = groups[key]
            group['source'] = (f"https://pkg.go.dev/vuln/{advisory['id']}"
                               if namespace.startswith('govulndb:') else advisory['dataSource'])
            group['copies'].add(f"{image['image']}={package['name']}")
            group['fixes'].update(fix.get('versions', []))
    for key, group in sorted(groups.items()):
        yield (*key, ', '.join(sorted(group['fixes'])), group['source'], ', '.join(sorted(group['copies'])))


def notice_evidence(root, package, notices, image):
    name, version = package['name'], package.get('versionInfo', '')
    location = package.get('sourceInfo') or ''
    if name.startswith('sha256:') or name in ('.python-rundeps', '.postgresql-rundeps'):
        return 'inventory_metadata', ''
    if name.startswith('factory-') and '/opt/factory-deps/package.json' in location:
        return 'project_license', '../LICENSE'
    upstream = UPSTREAM_LICENSES.get((name, version))
    if name == 'github.com/tianon/gosu' and version == 'UNKNOWN':
        build = json.loads((root / 'gosu-build.json').read_text())
        if build['image_id'] != image['image_id'] or build['source_version'] != '1.20':
            raise ValueError('Unversioned gosu module lacks exact build/source attribution')
        upstream = 'upstream/gosu-1.20.LICENSE'
    if name == 'Simple Launcher' and '/pip/_vendor/distlib/' in location:
        upstream = 'upstream/distlib-0.3.9.LICENSE'
    if name == 'pagent':
        ssh2_version = re.search(r'/ssh2@(1\.15\.0|1\.16\.0)/node_modules/ssh2/util/pagent.exe$', location)
        if ssh2_version:
            upstream = f'upstream/ssh2-{ssh2_version[1]}.LICENSE'
    if upstream:
        if not (root / upstream).is_file():
            raise ValueError(f'Missing attribution {upstream}')
        return 'upstream_notice', upstream
    paths = {
        'python': 'usr/local/lib/python3.12/LICENSE.txt',
        'node': 'usr/local/LICENSE',
        'setuptools': 'usr/share/doc/python3-setuptools/copyright',
    }
    if name in paths and paths[name] in notices:
        return 'image_notice', paths[name]
    # SPDX often indexes a nested package.json independently. Look for the
    # notice distributed at the root of its installed npm package.
    path_location = location.split(': ', 1)[-1]
    candidates = list(NPM_ROOT.finditer(path_location))
    if candidates:
        directory = path_location[:candidates[-1].end()].lstrip('/')
        evidence = sorted(path for path in notices if path.rpartition('/')[0] == directory)
        if evidence and name != 'pagent':
            return 'containing_npm_package_notice', ', '.join(evidence)
    missing = MISSING_VERSION_NOTICES.get((name, version))
    if missing:
        return 'version_notice_unavailable', missing
    return 'manual_attribution', ''


def license_rows(root, images):
    for image in images:
        notices = report(root, image, 'notices')['files']
        for package in report(root, image, 'spdx')['packages']:
            if any(package.get(field) not in UNKNOWN_LICENSES for field in ('licenseDeclared', 'licenseConcluded')):
                continue
            status, evidence = notice_evidence(root, package, notices, image)
            yield (image['image'], package['name'], package.get('versionInfo', ''),
                   package['SPDXID'], package.get('sourceInfo', ''), status, evidence or '-')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inventory', type=Path)
    parser.add_argument('report', choices=('advisories', 'license-gaps', 'assessments'))
    args = parser.parse_args()
    with (args.inventory / 'images.tsv').open(newline='', encoding='utf-8') as file:
        images = list(csv.DictReader(file, delimiter='\t'))
    writer = csv.writer(sys.stdout, delimiter='\t', lineterminator='\n')
    if args.report == 'assessments':
        # Assessments are reviewed, version-bound release decisions. Never invent
        # a reachability conclusion from an ecosystem or package name.
        with (args.inventory / 'assessments.tsv').open(newline='', encoding='utf-8') as file:
            reader = csv.DictReader(file, delimiter='\t')
            fields = reader.fieldnames
            decisions = list(reader)
        required = {'severity', 'namespace', 'advisory', 'component', 'installed_version',
                    'assessment', 'reachability', 'measure', 'advisory_condition', 'evidence'}
        if not fields or not required.issubset(fields):
            raise ValueError('Incomplete assessment schema')
        def key(row):
            return tuple(row[field] for field in
                         ('severity', 'namespace', 'advisory', 'component', 'installed_version'))
        expected = {tuple(row[:5]) for row in advisory_rows(args.inventory, images)}
        actual = [key(row) for row in decisions]
        if len(set(actual)) != len(actual) or set(actual) != expected:
            raise ValueError('Assessments must cover exactly the current advisory/package versions')
        if any(not row[field].strip() for row in decisions for field in required):
            raise ValueError('Assessment lacks a condition, evidence, decision or measure')
        writer.writerow(fields)
        writer.writerows(tuple(row[field] for field in fields) for row in decisions)
    elif args.report == 'advisories':
        writer.writerow(('severity', 'namespace', 'advisory', 'source_component', 'installed_version',
                         'scanner_fix_state', 'fix_versions', 'advisory_source', 'image_packages'))
        writer.writerows(advisory_rows(args.inventory, images))
    else:
        writer.writerow(('image', 'package', 'version', 'spdx_id', 'catalogued_from', 'status', 'evidence'))
        writer.writerows(license_rows(args.inventory, images))


if __name__ == '__main__':
    main()
