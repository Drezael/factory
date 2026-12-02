"""Map the published image IDs to clean-install and migrated Compose runtimes."""
import argparse
import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from release_inventory_contract import validate_inventory,SERVICE_COMPONENTS,expected_images


BUILT_SERVICES = {service:expected_images()[component] for service,component in SERVICE_COMPONENTS.items()}

LEGACY_SETTINGS = {
    'FACTORY_CODEX_VERSION': 'latest',
    'FACTORY_CLAUDE_VERSION': 'latest',
    'FACTORY_GEMINI_VERSION': 'latest',
    'N8N_IMAGE': 'docker.n8n.io/n8nio/n8n:2.48.5',
    'POSTGRES_IMAGE': 'postgres:17-alpine@sha256:266d3c257594e195b309ae9d1805e54c788f1d7b375f56bf6c367aac6c917e7b',
}
RELEASE_SETTINGS = {
    'FACTORY_N8N_IMAGE': BUILT_SERVICES['n8n'],
    'FACTORY_POSTGRES_IMAGE': BUILT_SERVICES['postgres'],
    'FACTORY_AGENT_IMAGE_PREFIX': 'factory-audit',
    'FACTORY_AGENT_IMAGE_TAG': 'locked',
    'FACTORY_AGENT_MANAGER_IMAGE': BUILT_SERVICES['agent-manager'],
    'FACTORY_GITHUB_REGISTRY_IMAGE': BUILT_SERVICES['github-registry'],
}


def compose_services(directory, env):
    config = subprocess.check_output(
        ['docker', 'compose', '--env-file', '.env', '--profile', 'agent-images',
         'config', '--format', 'json'], cwd=directory, env=env)
    return json.loads(config)['services']


def configured_images(services):
    if set(services)!=set(SERVICE_COMPONENTS):raise ValueError('Incomplete Compose release service scope')
    images = {name: service['image'] for name, service in services.items()}
    manager_env = services['agent-manager']['environment']
    for provider in ('codex', 'claude', 'gemini'):
        worker = f"{manager_env['FACTORY_AGENT_IMAGE_PREFIX']}-{provider}:{manager_env['FACTORY_AGENT_IMAGE_TAG']}"
        if images[f'image-{provider}'] != worker:
            raise ValueError(f'Manager and Compose resolve different images for {provider}')
    return images


def runtime_configs(root):
    with tempfile.TemporaryDirectory(prefix='factory-release-config-') as temp:
        directory = Path(temp)
        for name in ('factory.sh', '.env.example', 'compose.yaml'):
            shutil.copyfile(root / name, directory / name)
        settings = dict(line.split('=', 1) for line in (directory / '.env.example').read_text().splitlines()
                        if line and line[0].isupper() and '=' in line and not line.startswith('#'))
        env = {key: value for key, value in os.environ.items() if key not in settings}
        env['COMPOSE_DISABLE_ENV_FILE'] = '1'
        subprocess.run(['bash', 'factory.sh', 'init'], cwd=directory, env=env, check=True,
                       stdout=subprocess.DEVNULL)
        clean = configured_images(compose_services(directory, env))
        clean_release = configured_images(compose_services(directory, env | RELEASE_SETTINGS))
        env_file = directory / '.env'
        lines = env_file.read_text().splitlines()
        env_file.write_text('\n'.join(
            f'{line.split("=", 1)[0]}={LEGACY_SETTINGS[line.split("=", 1)[0]]}'
            if line.split('=', 1)[0] in LEGACY_SETTINGS else line for line in lines) + '\n')
        subprocess.run(['bash', 'factory.sh', 'repair-env'], cwd=directory, env=env, check=True,
                       stdout=subprocess.DEVNULL)
        upgraded = configured_images(compose_services(directory, env))
        upgraded_release = configured_images(compose_services(directory, env | RELEASE_SETTINGS))
    if clean != upgraded or clean_release != upgraded_release:
        raise ValueError('Clean-install and migrated Compose runtime image mappings differ')
    return clean, upgraded, clean_release


def verify_runtime(root, inventory):
    validate_inventory(root)
    with (root / 'runtime-images.tsv').open(newline='', encoding='utf-8') as file:
        rows=list(csv.DictReader(file,delimiter='\t'))
    expected={row['service']:row['release_reference'] for row in rows}
    if len(rows)!=len(expected) or expected!=BUILT_SERVICES:
        raise ValueError('Incomplete or inconsistent runtime service inventory')
    for row in rows:
        image=inventory[row['release_reference']]
        if (row['image_id'],row['platform'])!=(image['image_id'],image['platform']):
            raise ValueError('Runtime and image inventories disagree')
    actual = configured_images(json.load(sys.stdin)['services'])
    if actual != expected:
        raise ValueError('Compose does not select the recorded release images')
    for reference in sorted(set(actual.values())):
        inspect_image(reference, inventory[reference])
    subprocess.run([sys.executable, str(Path(__file__).with_name("release-security.py")),
                    str(root), "--verify", "--scope", "full"],check=True,stdout=subprocess.DEVNULL)


def inspect_image(reference, row):
    identity = subprocess.check_output(
        ['docker', 'image', 'inspect', '--format', '{{.Id}} {{.Os}}/{{.Architecture}}', reference],
        text=True).strip()
    if identity != f"{row['image_id']} {row['platform']}":
        raise ValueError(f'Loaded image identity or platform changed for {reference}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inventory', type=Path)
    parser.add_argument('--check-runtime', action='store_true', help='verify Compose JSON from stdin')
    parser.add_argument('--scope',choices=('full',),default='full')
    args = parser.parse_args()
    rows,_=validate_inventory(args.inventory)
    images={row['image']:row for row in rows}
    if args.check_runtime:
        verify_runtime(args.inventory, images)
        return

    clean, upgraded, release = runtime_configs(Path(__file__).resolve().parent)
    writer = csv.writer(sys.stdout, delimiter='\t', lineterminator='\n')
    writer.writerow(('service', 'runtime_reference', 'migrated_reference', 'release_reference', 'image_id', 'platform'))
    for service, reference in sorted(clean.items()):
        selected = release[service]
        row = images[selected]
        inspect_image(selected, row)
        writer.writerow((service, reference, upgraded[service], selected, row['image_id'], row['platform']))


if __name__ == '__main__':
    main()
