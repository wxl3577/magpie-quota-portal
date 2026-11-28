#!/bin/sh
set -eu
if [ "$(id -u)" != 0 ]; then echo "Run this installer with sudo." >&2; exit 1; fi
source_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
gateway_origin=${1:?Usage: install.sh https://gateway.example.com [comma-separated-allowed-origins]}
allowed_origins=${2:-$gateway_origin}
python3 - "$source_dir" "$gateway_origin" "$allowed_origins" <<'PY'
import sys,pathlib,shutil,datetime,importlib.util
source=pathlib.Path(sys.argv[1]);spec=importlib.util.spec_from_file_location('portal_install',source/'server.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
gateway=module.upstream_url(sys.argv[2]);origins=sys.argv[3]
if any(c in origins for c in '\r\n"'):raise ValueError('Invalid allowed origins')
for origin in origins.split(','):
 p=module.urllib.parse.urlsplit(origin)
 if p.scheme not in ['http','https'] or not p.hostname or p.path or p.username or p.password or p.query or p.fragment:raise ValueError('Invalid allowed origin')
release=pathlib.Path('/opt/magpie-quota-portal/releases')/('0.1.0-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))
release.mkdir(parents=True)
shutil.copy2(source/'server.py',release/'server.py');shutil.copytree(source/'web',release/'web')
for p in [release,*release.rglob('*')]:p.chmod(0o755 if p.is_dir() else 0o644)
current=release.parent.parent/'current';link=current.with_name('current.new');link.symlink_to(release);link.replace(current)
env=pathlib.Path('/etc/magpie-quota-portal.env');env.write_text('PORTAL_GATEWAY_URL='+gateway+'\nPORTAL_ALLOWED_ORIGINS='+origins+'\nPORTAL_PORT=3480\n');env.chmod(0o600)
shutil.copy2(source/'deploy/magpie-quota-portal.service','/etc/systemd/system/magpie-quota-portal.service')
print('Installed release:',release)
PY
systemctl daemon-reload
systemctl enable --now magpie-quota-portal
systemctl restart magpie-quota-portal
echo "Backend installed on 127.0.0.1:3480. Add deploy/nginx-locations.conf to your proxy; see README."
