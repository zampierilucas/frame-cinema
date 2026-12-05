"""Fixed service launch destinations; never accept a URL or profile from IPC."""
import json
from pathlib import Path
import jellyfin_server
SERVICES = {item['id']: item for item in json.loads(Path(__file__).with_name('services.json').read_text())}


def service(identifier):
    if not isinstance(identifier, str) or identifier not in SERVICES:
        raise ValueError('Unknown viewing service')
    return SERVICES[identifier]


def destination(identifier):
    """The page a service opens on. A user-hosted server (Jellyfin) opens the bundled
    connect page, prefilled with the saved address; its form is the only way to set one."""
    selected = service(identifier)
    if selected.get('server') == 'user':
        return jellyfin_server.connect_url(jellyfin_server.load())
    return selected['url']
