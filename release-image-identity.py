"""Read and correlate the content identity of a Docker image archive."""
import hashlib
import json
from pathlib import Path
import sys
import tarfile


def main():
    archive_path, image_id, platform, output = sys.argv[1:]
    with tarfile.open(archive_path, 'r:') as archive:
        with archive.extractfile('manifest.json') as manifest_file:
            manifest = json.load(manifest_file)
        if len(manifest) != 1:
            raise ValueError('Expected exactly one image in the archive')
        entry = manifest[0]
        with archive.extractfile(entry['Config']) as config_file:
            raw_config = config_file.read()
    actual_id = 'sha256:' + hashlib.sha256(raw_config).hexdigest()
    config = json.loads(raw_config)
    actual_platform = f'{config["os"]}/{config["architecture"]}'
    if actual_id != image_id or actual_platform != platform:
        raise ValueError('Archive image identity differs from Docker daemon metadata')
    identity = {
        'image_id': image_id, 'platform': platform, 'created': config.get('created'),
        'diff_ids': config['rootfs']['diff_ids'],
    }
    Path(output).write_text(json.dumps(identity, indent=2, sort_keys=True) + '\n')


if __name__ == '__main__':
    main()
