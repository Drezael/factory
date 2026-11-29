"""Fail the release on unresolved critical or fixable-high scanner matches.

Raw scanner reports are retained. A downstream source fix is accepted only
for an exact image, package version and advisory with recorded runtime hashes
and the upstream advisory/source evidence; an exposure waiver is insufficient.
"""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path
import subprocess


def version(value):
    return tuple(int(part) for part in value.split('.'))


def command(*args):
    return subprocess.check_output(args, text=True).strip()


def verify_files(image, files, python):
    # Hash the files from a fresh, offline container, never a mutable workspace.
    script = ('import hashlib,json; paths='+repr(sorted(files))+'; '
              'print(json.dumps({p:hashlib.sha256(open(p,"rb").read()).hexdigest() for p in paths},sort_keys=True))')
    executable = 'python3' if python else 'node'
    if not python:
        script = ('const fs=require("fs"),c=require("crypto");'
                  'console.log(JSON.stringify(Object.fromEntries('+json.dumps(sorted(files))+
                  '.map(p=>[p,c.createHash("sha256").update(fs.readFileSync(p)).digest("hex")]))))')
    actual = json.loads(command('docker','run','--rm','--network','none','--entrypoint',executable,
                                image,'-c' if python else '-e',script))
    if actual != files:
        raise ValueError('Remediation file hashes changed for '+image)


def evaluate(root, verify=False):
    evidence = json.loads((root/'remediation-evidence.json').read_text())
    curl = json.loads((root/'curl-advisories.json').read_text())
    with (root/'images.tsv').open() as file:
        images = list(csv.DictReader(file,delimiter='\t'))
    decisions = []
    failures = []
    for image in images:
        identity = image['image_id']
        proof = evidence['images'].get(identity,{})
        if proof:
            files = proof.get('files_sha256') or {}
            if proof.get('kind') == 'worker':
                if ('/usr/bin/curl' not in files or '/usr/local/bin/python3.12' not in files
                        or not any(p.endswith('/libcurl.so.4') for p in files)
                        or not any(p.endswith('/libcurl-gnutls.so.4') for p in files)):
                    raise ValueError('Worker proof lacks required runtime files')
            elif proof.get('kind') == 'n8n':
                if not {'/opt/factory-security/patches.json',
                        '/opt/factory-security/apply-patches.mjs',
                        '/opt/factory-security/verify-patches.mjs', '/usr/bin/gm',
                        '/usr/lib/GraphicsMagick-1.3.49/modules-Q16/coders/svg.so',
                        '/usr/lib/GraphicsMagick-1.3.49/modules-Q16/coders/wpg.so'}.issubset(files):
                    raise ValueError('n8n proof lacks required runtime files')
        if verify and proof:
            actual = command('docker','image','inspect','--format','{{.Id}}',image['image'])
            if actual != identity:
                raise ValueError('Loaded image differs from remediation evidence')
            verify_files(image['image'],proof['files_sha256'],proof['kind']=='worker')
            if proof['kind']=='worker':
                script = ("import ctypes,sys; assert sys.version_info[:3]==(3,12,16); "
                          "libs=[ctypes.CDLL(p) for p in ('libcurl.so.4','libcurl-gnutls.so.4')]; "
                          "[(setattr(lib.curl_version,'restype',ctypes.c_char_p), "
                          "None if b'libcurl/8.23.0' in lib.curl_version() else sys.exit(1)) for lib in libs]")
                command('docker','run','--rm','--network','none','--entrypoint','python3',image['image'],'-c',script)
            if proof['kind']=='n8n':
                runtime=command('docker','run','--rm','--network','none','--entrypoint','gm',image['image'],'version')
                if 'GraphicsMagick 1.3.49 ' not in runtime:
                    raise ValueError('GraphicsMagick vendor fixes missing from runtime')
                source=evidence['graphicsmagick_source']
                if not all(cve in source.get('vendor_news','') for cve in ('CVE-2026-103118','CVE-2026-56379')):
                    raise ValueError('GraphicsMagick vendor advisory evidence missing')
                command('docker','run','--rm','--network','none','--entrypoint','node',image['image'],
                        '/opt/factory-security/verify-patches.mjs')
        path = root/(identity.removeprefix('sha256:')+'.vulnerabilities.json.gz')
        with gzip.open(path,'rt') as file:
            matches = json.load(file)['matches']
        for match in matches:
            advisory,artifact=match['vulnerability'],match['artifact']
            if advisory['severity']!='Critical' and not (advisory['severity']=='High' and advisory.get('fix',{}).get('state')=='fixed'):
                continue
            identifier=advisory['id'];package=artifact['name'];installed=artifact['version']
            fixed=None
            if (package in ('curl','libcurl3t64-gnutls','libcurl4t64') and installed=='8.23.0-1+factory1'
                    and proof.get('kind')=='worker' and proof.get('curl_version')=='8.23.0'):
                document=curl.get(identifier,{}).get('document',{})
                last=document.get('database_specific',{}).get('last_affected')
                if (identifier in document.get('aliases',[]) and last and version(last)<version('8.23.0')
                        and proof.get('curl_source_sha256')=='8dadd7d2536a314f982ad05a651b713f426bf7d02cc2c76cffb9796f2218e6c5'):
                    fixed='fixed_upstream_curl_source'
            if (identifier=='GHSA-mrhx-c7xc-m3w5' and package=='zod' and installed=='3.25.76+factory.1'
                    and proof.get('kind')=='n8n' and proof.get('zod_regression')=='passed'
                    and json.loads((root/'upstream/CVE-2023-54404.json').read_text())['cveMetadata']['state']=='REJECTED'):
                fixed='rejected_cve_with_retained_zod_hardening'
            if (identifier=='CVE-2025-32460' and package=='graphicsmagick' and installed=='1.3.49-r0'
                    and proof.get('kind')=='n8n'):
                source=evidence['graphicsmagick_source']
                archive=root.parent/'security/n8n/GraphicsMagick-1.3.49.tar.xz'
                if ('pixel_format.num_channels=image->matte ? 2 : 1' in source['jxl_source_fix'] and source['source_version']=='1.3.49'
                        and source['source_sha256']=='7efa070dc31116b4315061b39f84bc7181e8b060bf61214ec9af851131af9c81'
                        and hashlib.sha256(archive.read_bytes()).hexdigest()==source['source_sha256']
                        and source['runtime_version']=='1.3.49-r0'):
                    fixed='fixed_in_distributed_graphicsmagick_source'
            row={'image':image['image'],'image_id':identity,'package':package,'version':installed,
                 'advisory':identifier,'severity':advisory['severity'],'status':fixed or 'unresolved'}
            decisions.append(row)
            if not fixed:failures.append(row)
    if failures:
        raise ValueError('Unresolved prioritized matches: '+json.dumps(failures))
    return {'policy':'Every Critical match and every High match with a vendor fix must be absent or have a verified source fix or authoritative rejected identifier with retained hardening; no accepted-risk waivers.',
            'unresolved_prioritized_matches':0,'verified_runtime_hashes':verify,'resolved_scanner_matches':decisions}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inventory',type=Path)
    parser.add_argument('--verify',action='store_true')
    args=parser.parse_args()
    print(json.dumps(evaluate(args.inventory,args.verify),indent=2,sort_keys=True))


if __name__=='__main__':main()
