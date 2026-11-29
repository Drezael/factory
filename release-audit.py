"""Decode published SPDX, attribution and Grype reports for a release."""
import argparse
import base64
from collections import Counter
import csv
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys


UNKNOWN_LICENSES = {None, '', 'NOASSERTION', 'NONE'}


def read_gzip_json(path):
    with gzip.open(path, 'rt', encoding='utf-8') as document:
        return json.load(document)


def file_sha256(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def audit_image(root, row):
    image_id = row['image_id']
    digest = image_id.removeprefix('sha256:')
    identity = json.loads((root / f'{digest}.identity.json').read_text())
    if (identity['image_id'], identity['platform']) != (image_id, row['platform']):
        raise ValueError(f'Identity document diverges from manifest for {image_id}')
    paths = {kind: root / f'{digest}.{kind}.json.gz'
             for kind in ('spdx', 'notices', 'vulnerabilities')}
    spdx, notices, grype = (read_gzip_json(paths[kind]) for kind in paths)
    if spdx['name'] != image_id or image_id not in grype['source']['target']['userInput']:
        raise ValueError(f'Scanner source differs from image ID {image_id}')

    for sha256, data in notices['documents_base64_by_sha256'].items():
        if hashlib.sha256(base64.b64decode(data, validate=True)).hexdigest() != sha256:
            raise ValueError(f'Invalid notice contents for {image_id}: {sha256}')
    for path, notice in notices['files'].items():
        if 'sha256' in notice and notice['sha256'] not in notices['documents_base64_by_sha256']:
            raise ValueError(f'Missing notice data for {image_id}: {path}')

    packages = spdx['packages']
    unknown_license = sum(p.get('licenseConcluded') in UNKNOWN_LICENSES
                          and p.get('licenseDeclared') in UNKNOWN_LICENSES for p in packages)
    match_counts = Counter(m['vulnerability']['severity'] for m in grype['matches'])
    fixable = Counter(m['vulnerability']['severity'] for m in grype['matches']
                      if m['vulnerability'].get('fix', {}).get('state') == 'fixed')
    critical_sources = Counter(
        (m['artifact']['type'], m['vulnerability']['namespace'])
        for m in grype['matches'] if m['vulnerability']['severity'] == 'Critical')
    results = {'image': row['image'], **identity, 'packages': len(packages),
               'packages_without_license_assertion': unknown_license, 'notice_paths': len(notices['files']),
               'vulnerability_matches': dict(match_counts), 'matches_with_vendor_fix': dict(fixable),
               'critical_matches_by_source': [
                   {'package_type': kind, 'namespace': namespace, 'matches': count}
                   for (kind, namespace), count in sorted(critical_sources.items())],
               'syft': spdx['creationInfo'], 'grype_version': grype['descriptor']['version'],
               'grype_database': grype['descriptor'].get('db', {}),
               'artifact_sha256': {kind: file_sha256(p)
                                   for kind, p in paths.items()}}
    return results


def verify_published(root, results):
    published = json.loads((root / 'audit.json').read_text())
    if published != results:
        raise ValueError('Published audit does not match the decoded reports')
    image_ids = {row['image_id'] for row in results}
    expected_reports = {
        f'{image_id.removeprefix("sha256:")}.{kind}.json.gz'
        for image_id in image_ids for kind in ('spdx', 'notices', 'vulnerabilities')
    }
    if {p.name for p in root.glob('*.json.gz')} != expected_reports:
        raise ValueError('Unexpected or missing gzip reports in the inventory')
    for row in results:
        verify_image(row['image'], row)


def verify_image(reference, row):
    document, = json.loads(subprocess.check_output(['docker', 'image', 'inspect', reference]))
    platform = f'{document["Os"]}/{document["Architecture"]}'
    if (document['Id'], platform, document['RootFS']['Layers']) != (
            row['image_id'], row['platform'], row['diff_ids']):
        raise ValueError(f'Published inventory differs from the loaded image {reference}')


def verify_rebuilt(root, results, prefix):
    expected = {row['image'].removeprefix('factory-audit-').removesuffix(':locked'): row
                for row in results if row['image'].startswith('factory-audit-')}
    with (root / 'reproducibility.tsv').open(newline='', encoding='utf-8') as manifest:
        rows = list(csv.DictReader(manifest, delimiter='\t'))
    if sorted(row['component'] for row in rows) != sorted(expected):
        raise ValueError('Reproducibility record does not cover every Factory image')
    for row in rows:
        reference = f"{prefix}-{row['component']}:locked"
        published = expected[row['component']]
        if (row['working_image_id'], row['fresh_image_id'], row['platform']) != (
                published['image_id'], published['image_id'], published['platform']):
            raise ValueError(f'Reproducibility record diverges for {reference}')
        verify_image(reference, published)


def verify_runtime(root, project):
    with (root / 'runtime-images.tsv').open(newline='', encoding='utf-8') as manifest:
        for row in csv.DictReader(manifest, delimiter='\t'):
            service = row['service']
            # Worker images are already verified as local artifacts. Compose
            # has no resident containers for its build-only worker profile.
            if service.startswith('image-'):
                continue
            containers = subprocess.check_output(
                ['docker', 'compose', 'ps', '--all', '--quiet', service],
                cwd=project, text=True).splitlines()
            if not containers:
                raise ValueError(f'No Compose container for {service}')
            for container in json.loads(subprocess.check_output(['docker', 'container', 'inspect', *containers])):
                state=container['State']
                available=(state['Running'] or (service=='database-setup' and state['Status']=='exited' and state['ExitCode']==0))
                if not available or container['Image'] != row['image_id']:
                    raise ValueError(f'Running Compose container differs from the inventory for {service}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inventory', type=Path)
    parser.add_argument('--verify', action='store_true', help='check the published report and loaded Docker images')
    parser.add_argument('--rebuilt-prefix', help='also verify independently rebuilt images using this tag prefix')
    parser.add_argument('--runtime-project', type=Path, help='also verify the containers in this Compose project')
    args = parser.parse_args()
    if (args.rebuilt_prefix or args.runtime_project) and not args.verify:
        parser.error('--rebuilt-prefix and --runtime-project require --verify')
    with (args.inventory / 'images.tsv').open(newline='', encoding='utf-8') as manifest:
        rows = list(csv.DictReader(manifest, delimiter='\t'))
    results = [audit_image(args.inventory, row) for row in rows]
    if args.verify:
        verify_published(args.inventory, results)
        subprocess.run([sys.executable, str(Path(__file__).with_name("release-security.py")),
                        str(args.inventory), "--verify"],check=True,stdout=subprocess.DEVNULL)
        if args.rebuilt_prefix:
            verify_rebuilt(args.inventory, results, args.rebuilt_prefix)
        if args.runtime_project:
            verify_runtime(args.inventory, args.runtime_project)
    else:
        print(json.dumps(results, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
