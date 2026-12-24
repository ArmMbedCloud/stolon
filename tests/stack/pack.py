"""Pack root file systems into one docker-archive: pack.py <out.tar> <rootfs>=<image name>..."""
import hashlib
import io
import json
import os
import sys
import tarfile

ENV = ['PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/usr/lib/postgresql/12/bin', 'LANG=en_US.utf8', 'PG_MAJOR=12']


def add(tar, name, data):
    info = tarfile.TarInfo(name)
    info.size = len(data)
    tar.addfile(info, io.BytesIO(data))


def main(out, pairs):
    manifest = []
    with tarfile.open(out, 'w') as archive:
        for pair in pairs:
            root, name = pair.split('=', 1)
            layer = f'/tmp/{hashlib.sha256(name.encode()).hexdigest()}.tar'
            with tarfile.open(layer, 'w') as tar:
                for entry in sorted(os.listdir(root)):
                    if entry not in ('proc', 'sys', 'dev'):
                        tar.add(os.path.join(root, entry), arcname=entry)
            with open(layer, 'rb') as f:
                digest = hashlib.file_digest(f, 'sha256').hexdigest()
            config = {'architecture': 'amd64', 'os': 'linux', 'rootfs': {'type': 'layers', 'diff_ids': [f'sha256:{digest}']},
                      'config': {'Env': ENV}}
            if os.path.exists(os.path.join(root, 'pause')):
                config['config'] = {'Entrypoint': ['/pause']}
            blob = json.dumps(config).encode()
            config_name = hashlib.sha256(blob).hexdigest() + '.json'
            add(archive, config_name, blob)
            archive.add(layer, arcname=f'{digest}/layer.tar')
            os.unlink(layer)
            manifest.append({'Config': config_name, 'RepoTags': [name], 'Layers': [f'{digest}/layer.tar']})
        add(archive, 'manifest.json', json.dumps(manifest).encode())


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2:])
