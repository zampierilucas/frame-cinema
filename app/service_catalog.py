"""Fixed service launch destinations; never accept a URL or profile from IPC."""
import json
from pathlib import Path
import re
import jellyfin_server

EXTENSION_UPDATE_URL = 'https://clients2.google.com/service/update2/crx'
CHROMIUM = Path.home() / '.var/app/com.google.Chrome/data/frame-cinema-chromium/current/WidevineCdm/chrome'
CHROMIUM_ARGUMENTS = ['--class=Google-chrome', '--force-device-scale-factor=2', '--use-angle=vulkan', '--use-vulkan',
                      '--enable-features=AcceleratedVideoDecoder,Vulkan,VulkanFromANGLE,DefaultANGLEVulkan']
EXTENSIONS = Path(__file__).resolve().with_name('extensions')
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


def chrome_policy(identifier):
    extensions = service(identifier).get('force_extensions', [])
    if not all(isinstance(item, str) and re.fullmatch('[a-p]{32}', item) for item in extensions):
        raise ValueError('Invalid extension id')
    policy = {'CommandLineFlagSecurityWarningsEnabled': False}
    if extensions:
        policy['ExtensionInstallForcelist'] = [item + ';' + EXTENSION_UPDATE_URL for item in extensions]
    return json.dumps(policy)


def browser(identifier):
    if service(identifier).get('browser') == 'chromium' and CHROMIUM.is_file():
        return str(CHROMIUM.resolve())
    return ''


def browser_arguments(identifier):
    if not browser(identifier):
        return []
    names = service(identifier).get('load_extensions', [])
    if not all(isinstance(name, str) and re.fullmatch('[a-z0-9-]+', name) for name in names):
        raise ValueError('Invalid extension name')
    paths = [EXTENSIONS / name for name in names if (EXTENSIONS / name / 'manifest.json').is_file()]
    if not paths:
        return list(CHROMIUM_ARGUMENTS)
    return [*CHROMIUM_ARGUMENTS, '--load-extension=' + ','.join(str(path) for path in paths)]
