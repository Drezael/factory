"""Trusted Factory release scope, manifest and scanner identity contract."""
import argparse
import csv
import gzip
import json
from pathlib import Path
import re

COMPONENTS=('manager','registry','codex','claude','gemini','n8n','postgres')
SERVICE_COMPONENTS={'n8n':'n8n','workflow-sync':'n8n','postgres':'postgres',
    'database-setup':'registry','github-registry':'registry','agent-manager':'manager',
    'image-codex':'codex','image-claude':'claude','image-gemini':'gemini'}
IMAGE_ID=re.compile(r'sha256:[a-f0-9]{64}')
REFERENCE=re.compile(r'[a-z0-9]+(?:[._-]+[a-z0-9]+)*(?::[0-9]{1,5})?(?:/[a-z0-9]+(?:[._-]+[a-z0-9]+)*)*(?::[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}|@sha256:[a-f0-9]{64})?')
PLATFORM=re.compile(r'linux/(?:amd64|arm64)')
MAX_REPORT_BYTES=256*1024*1024


def expected_images(prefix='factory-audit'):
    if not re.fullmatch(r'[a-z0-9][a-z0-9._-]*',prefix):raise ValueError('Invalid release image prefix')
    return {component:f'{prefix}-{component}:locked' for component in COMPONENTS}


def read_json(path, *, compressed=False):
    try:
        if not Path(path).is_file():raise ValueError('Inventory report is not a regular file')
        opener=gzip.open if compressed else open
        with opener(path,'rb') as stream:data=stream.read(MAX_REPORT_BYTES+1)
        if len(data)>MAX_REPORT_BYTES:raise ValueError('report exceeds size limit')
        def invalid(value):raise ValueError('invalid JSON numeric constant')
        def unique(items):
            result={}
            for key,value in items:
                if key in result:raise ValueError('duplicate inventory JSON field')
                result[key]=value
            return result
        return json.loads(data,parse_constant=invalid,object_pairs_hook=unique)
    except (OSError,ValueError,TypeError,RecursionError,EOFError) as error:
        raise ValueError(f'Invalid or missing inventory report: {Path(path).name}') from error


def manifest(root, *, components=None, image_prefix='factory-audit'):
    expected=expected_images(image_prefix) if components is None else components
    if (type(expected) is not dict or not expected or any(c not in COMPONENTS for c in expected)
            or any(not isinstance(ref,str) or len(ref)>256 or not REFERENCE.fullmatch(ref) for ref in expected.values())
            or len(set(expected.values()))!=len(expected)):
        raise ValueError('Invalid explicit inventory scope')
    try:
        if (root/'images.tsv').stat().st_size>65536:raise ValueError('Oversized image manifest')
        with (root/'images.tsv').open(newline='',encoding='utf-8') as file:
            reader=csv.DictReader(file,delimiter='\t')
            if not reader.fieldnames or len(reader.fieldnames)!=3 or set(reader.fieldnames)!={'image','image_id','platform'}:
                raise ValueError('Invalid images.tsv header')
            rows=list(reader)
    except OSError as error:raise ValueError('Missing images.tsv') from error
    if not rows or len(rows)>64:raise ValueError('Empty or oversized inventory')
    references=set();identities={}
    for row in rows:
        ref=row.get('image');identity=row.get('image_id');platform=row.get('platform')
        if (set(row)!={'image','image_id','platform'} or not isinstance(ref,str) or len(ref)>256
                or not REFERENCE.fullmatch(ref) or not isinstance(identity,str) or not IMAGE_ID.fullmatch(identity)
                or not isinstance(platform,str) or not PLATFORM.fullmatch(platform)):
            raise ValueError('Invalid inventory image entry')
        if ref in references:raise ValueError('Duplicate or contradictory image reference')
        references.add(ref)
        if identity in identities and identities[identity]!=platform:raise ValueError('Contradictory image platform')
        identities[identity]=platform
    if references!=set(expected.values()):raise ValueError('Inventory does not match the complete expected scope')
    reverse={ref:component for component,ref in expected.items()}
    return [dict(row,component=reverse[row['image']]) for row in rows]


def reports(root,row):
    identity=row['image_id'];digest=identity[7:]
    spdx=read_json(root/(digest+'.spdx.json.gz'),compressed=True)
    report=read_json(root/(digest+'.vulnerabilities.json.gz'),compressed=True)
    if (type(spdx) is not dict or spdx.get('name')!=identity or not isinstance(spdx.get('spdxVersion'),str)
            or not spdx['spdxVersion'].startswith('SPDX-2.') or type(spdx.get('packages')) is not list):
        raise ValueError('Invalid or incorrectly bound SPDX report')
    if type(report) is not dict or type(report.get('matches')) is not list:
        raise ValueError('Invalid scanner report structure')
    source=report.get('source');target=source.get('target') if isinstance(source,dict) else None
    if not isinstance(target,dict) or source.get('type')!='image':raise ValueError('Scanner source must identify an image')
    # Grype importing canonical Syft SPDX uses DocumentRoot IDs instead of Docker IDs.
    source_id=target.get('imageID');user_input=target.get('userInput')
    canonical=(source_id==identity or source_id=='DocumentRoot-Image-'+identity.replace(':','-'))
    input_matches=(user_input==identity or isinstance(target.get('manifestDigest'),str)
                   and user_input==identity+':'+target['manifestDigest'])
    direct_image=(source_id==identity and isinstance(user_input,str) and bool(user_input))
    if not direct_image and not (canonical and input_matches):
        raise ValueError('Scanner report image identity mismatch')
    if target.get('os') or target.get('architecture'):
        if f"{target.get('os')}/{target.get('architecture')}"!=row['platform']:raise ValueError('Scanner report platform mismatch')
    severities=('Unknown','Negligible','Low','Medium','High','Critical')
    for match in report['matches']:
        if type(match) is not dict:raise ValueError('Invalid vulnerability match')
        advisory=match.get('vulnerability');artifact=match.get('artifact')
        if (type(advisory) is not dict or type(artifact) is not dict
                or not isinstance(advisory.get('id'),str) or not advisory['id']
                or advisory.get('severity') not in severities
                or any(not isinstance(artifact.get(k),str) or not artifact[k] for k in ('name','version'))):
            raise ValueError('Invalid vulnerability match fields')
        fix=advisory.get('fix',{})
        if (type(fix) is not dict or fix.get('state','') not in ('','unknown','fixed','not-fixed','wont-fix')
                or fix.get('versions') is not None and (type(fix['versions']) is not list or any(type(v) is not str for v in fix['versions']))):
            raise ValueError('Invalid vendor fix metadata')
    return report


def validate_inventory(root, *, components=None, image_prefix='factory-audit'):
    rows=manifest(root,components=components,image_prefix=image_prefix)
    # Validate *every* report before assessing vulnerabilities or running Docker.
    return rows,{row['image_id']:reports(root,row) for row in rows}


def add_scope_arguments(parser):
    parser.add_argument('--scope',choices=('full','partial'),default='full')
    parser.add_argument('--component',action='append',default=[],metavar='NAME=REFERENCE')
    parser.add_argument('--image-prefix',default='factory-audit')


def scope_arguments(parser,args):
    if args.scope=='full':
        if args.component:parser.error('Full scope cannot be restricted with --component')
        return None
    if not args.component:parser.error('Partial scope requires explicit --component NAME=REFERENCE')
    result={}
    for item in args.component:
        name,separator,reference=item.partition('=')
        if not separator or name in result:parser.error('Invalid or duplicate component scope')
        result[name]=reference
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('inventory',type=Path)
    add_scope_arguments(parser);args=parser.parse_args();components=scope_arguments(parser,args)
    rows,_=validate_inventory(args.inventory,components=components,image_prefix=args.image_prefix)
    print(json.dumps({'inventory_scope':args.scope,'components':[r['component'] for r in rows]}))
