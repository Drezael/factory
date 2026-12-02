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
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from release_inventory_contract import validate_inventory, add_scope_arguments, scope_arguments, read_json


NPM_TAR_FILES={'/usr/local/lib/node_modules/npm/node_modules/tar/dist/esm/index.min.js': '5c929a70c35121a90db961afff60f3da273dcb2b47c785bbc33b51116a5c3dc6', '/usr/local/lib/node_modules/npm/node_modules/tar/dist/esm/unpack.js': '492180cc8b977b05f1158644f3d4551f7d0d7486a8cdf9388bbefa5fe58094ca', '/usr/local/lib/node_modules/npm/node_modules/tar/dist/commonjs/index.min.js': '092bf348a9c9ba841c10e849621e458b34f3cf160ccee0404235584293e3dafe', '/usr/local/lib/node_modules/npm/node_modules/tar/dist/commonjs/unpack.js': '902c3606570dbbf673ec5288fa5b2187df0d93ab58f6718e20fa4cd7fb8583ce', '/usr/local/lib/node_modules/npm/node_modules/tar/package.json': '30c369f523bed4f6cdda59dc6911afa9b0f8b104b05ab9dc545d5cd6ebb94532'}
NPM_TAR_UPSTREAM_SHA256='ca00656ea0740019b7e9ea3c547508c91fe3eac6decdd526c0cebf60d8302ac6'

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
    actual = json.loads(command('docker','run','--rm','--pull','never','--network','none','--entrypoint',executable,
                                image,'-c' if python else '-e',script))
    if actual != files:
        raise ValueError('Remediation file hashes changed for '+image)


class VerificationFailure(ValueError):
    def __init__(self,message,images):
        super().__init__(message)
        self.images=images


class SecurityFindingsFailure(VerificationFailure):
    def __init__(self,images,findings):
        super().__init__('Unresolved prioritized matches: '+json.dumps(findings),images)
        self.findings=findings


def evaluate(root, verify=False, *, components=None, image_prefix='factory-audit'):
    images,validated_reports=validate_inventory(root,components=components,image_prefix=image_prefix)
    evidence = read_json(root/'remediation-evidence.json')
    curl = read_json(root/'curl-advisories.json')
    if not isinstance(evidence,dict) or not isinstance(evidence.get('images'),dict) or not isinstance(curl,dict):
        raise ValueError('Invalid policy evidence structure')
    if any(not isinstance(key,str) or not __import__('re').fullmatch(r'sha256:[a-f0-9]{64}',key)
           or not isinstance(proof,dict) for key,proof in evidence['images'].items()):
        raise ValueError('Invalid remediation image mapping')
    decisions = []
    failures = []
    verifications=[]
    for row in images:
        has_proof=bool(evidence['images'].get(row['image_id']))
        verifications.append({'component':row['component'],'image':row['image'],'image_id':row['image_id'],
            'platform':row['platform'],'image_identity_verified':False,'platform_verified':False,
            'image_identity_verification':{'status':'not_run'},'platform_verification':{'status':'not_run'},
            'runtime_hash_verification':{'status':'not_run' if has_proof else 'not_applicable','verified_files':0},
            'remediation_verification':{'status':'not_run' if has_proof else 'not_applicable'},
            'security_assessment':{'status':'not_run'}})
    for index,image in enumerate(images):
        identity = image['image_id']
        proof = evidence['images'].get(identity,{})
        files={}
        if proof:
            if not isinstance(proof,dict):raise ValueError('Invalid remediation evidence')
            if proof.get('kind') not in ('worker','n8n'):raise ValueError('Unsupported remediation proof kind')
            files = proof.get('files_sha256') or {}
            if (not isinstance(files,dict) or any(not isinstance(p,str) or not p.startswith('/')
                    or not isinstance(h,str) or not __import__('re').fullmatch(r'[a-f0-9]{64}',h) for p,h in files.items())):
                raise ValueError('Invalid remediation runtime files')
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
        checked=verifications[index]
        if verify:
            try:
                checked['image_identity_verification']['status']='failed'
                documents=json.loads(command('docker','image','inspect',image['image']))
                if not isinstance(documents,list) or len(documents)!=1 or not isinstance(documents[0],dict) or documents[0].get('Id')!=identity:
                    raise ValueError('Loaded image identity mismatch')
                actual=documents[0]
                checked['image_identity_verified']=True
                checked['image_identity_verification']['status']='passed'
                checked['platform_verification']['status']='failed'
                if f"{actual.get('Os')}/{actual.get('Architecture')}"!=image['platform']:
                    raise ValueError('Loaded image platform mismatch')
                checked['platform_verified']=True;checked['platform_verification']['status']='passed'
                if proof:
                    checked['runtime_hash_verification']['status']='failed'
                    verify_files(identity,files,proof['kind']=='worker')
                    checked['runtime_hash_verification']={'status':'passed','verified_files':len(files)}
                    checked['remediation_verification']['status']='failed'
                    if proof['kind']=='worker':
                        script = ("import ctypes,sys; assert sys.version_info[:3]==(3,12,16); "
                                  "libs=[ctypes.CDLL(p) for p in ('libcurl.so.4','libcurl-gnutls.so.4')]; "
                                  "[(setattr(lib.curl_version,'restype',ctypes.c_char_p), "
                                  "None if b'libcurl/8.23.0' in lib.curl_version() else sys.exit(1)) for lib in libs]")
                        command('docker','run','--rm','--pull','never','--network','none','--entrypoint','python3',identity,'-c',script)
                        if proof.get('npm_tar_upstream_sha256'):
                            command('docker','run','--rm','--pull','never','--network','none','--tmpfs','/tmp:rw,nosuid,noexec,size=64m','--entrypoint','node',identity,'/opt/factory-security/npm-tar/test.cjs')
                    if proof['kind']=='n8n':
                        runtime=command('docker','run','--rm','--pull','never','--network','none','--entrypoint','gm',identity,'version')
                        if 'GraphicsMagick 1.3.49 ' not in runtime:
                            raise ValueError('GraphicsMagick vendor fixes missing from runtime')
                        source=evidence['graphicsmagick_source']
                        if not all(cve in source.get('vendor_news','') for cve in ('CVE-2026-103118','CVE-2026-56379')):
                            raise ValueError('GraphicsMagick vendor advisory evidence missing')
                        command('docker','run','--rm','--pull','never','--network','none','--entrypoint','node',identity,
                                '/opt/factory-security/verify-patches.mjs')
                        if proof.get('npm_tar_upstream_sha256'):
                            command('docker','run','--rm','--pull','never','--network','none','--tmpfs','/tmp:rw,nosuid,noexec,size=64m','--entrypoint','node',identity,'/opt/factory-security/npm-tar/test.cjs')

                    checked['remediation_verification']['status']='passed'
            except (ValueError,TypeError,KeyError,OSError,subprocess.SubprocessError) as error:
                raise VerificationFailure('Runtime verification failed for '+image['image'],verifications) from error
        matches=validated_reports[identity]['matches']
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
                archive=Path(__file__).resolve().parent/'security/n8n/GraphicsMagick-1.3.49.tar.xz'
                if ('pixel_format.num_channels=image->matte ? 2 : 1' in source['jxl_source_fix'] and source['source_version']=='1.3.49'
                        and source['source_sha256']=='7efa070dc31116b4315061b39f84bc7181e8b060bf61214ec9af851131af9c81'
                        and hashlib.sha256(archive.read_bytes()).hexdigest()==source['source_sha256']
                        and source['runtime_version']=='1.3.49-r0'):
                    fixed='fixed_in_distributed_graphicsmagick_source'
            if (identifier=='GHSA-25mm-r35j-6hgm' and package=='tar' and installed=='7.5.22+factory.1'
                    and proof.get('kind') in ('worker','n8n') and proof.get('npm_tar_upstream_sha256')==NPM_TAR_UPSTREAM_SHA256
                    and all(files.get(path)==digest for path,digest in NPM_TAR_FILES.items())):
                fixed='fixed_upstream_tar_sync_pending_source'
            row={'image':image['image'],'image_id':identity,'package':package,'version':installed,
                 'advisory':identifier,'severity':advisory['severity'],'status':fixed or 'unresolved'}
            decisions.append(row)
            if not fixed:failures.append(row)
        count=sum(row['image']==image['image'] for row in failures)
        checked['security_assessment']={'status':'failed' if count else 'passed','unresolved_prioritized_matches':count}
    if failures:
        raise SecurityFindingsFailure(verifications,failures)
    return {'policy':'Every Critical match and every High match with a vendor fix must be absent or have a verified source fix or authoritative rejected identifier with retained hardening; no accepted-risk waivers.',
            'unresolved_prioritized_matches':0,
            'verification_requested':verify,'inventory_scope':'full' if components is None else 'partial',
            'full_release_scope':components is None,'images':verifications,
            'verified_runtime_hashes':bool(verify and any(v['runtime_hash_verification']['verified_files'] for v in verifications)),
            'verified_files':sum(v['runtime_hash_verification']['verified_files'] for v in verifications),
            'resolved_scanner_matches':decisions}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inventory',type=Path)
    parser.add_argument('--verify',action='store_true')
    add_scope_arguments(parser)
    args=parser.parse_args();components=scope_arguments(parser,args)
    try:result=evaluate(args.inventory,args.verify,components=components,image_prefix=args.image_prefix)
    except SecurityFindingsFailure as error:
        print(json.dumps({'status':'failed','verification_requested':args.verify,'inventory_scope':args.scope,
              'images':error.images,'unresolved_prioritized_matches':len(error.findings),'findings':error.findings},indent=2))
        raise SystemExit(1) from None
    except VerificationFailure as error:
        print(json.dumps({'status':'failed','verification_requested':args.verify,'inventory_scope':args.scope,'images':error.images},indent=2))
        raise SystemExit(1) from None
    except ValueError:
        print(json.dumps({'status':'failed','verification_requested':args.verify,'inventory_scope':args.scope,
                          'reason':'invalid_inventory_or_policy_evidence'}))
        raise SystemExit(1) from None
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__=='__main__':main()
