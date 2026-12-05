"""The one Jellyfin server the wearer typed on the bundled connect page.

Jellyfin has no hosted web app: each server serves its own client at <server>/web/.
The address is entered on jellyfin_connect.html, checked here and saved in Frame
Cinema's settings folder. Chrome runs in Flatpak without access to the app folder,
so the page is copied into Chrome's own data folder before it opens. Only that server's web client counts as a Jellyfin page;
IPC never supplies an address.
"""
import ipaddress
import json
import os
from pathlib import Path
import re
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit
ROOT = Path(__file__).resolve().parent
SOURCE_PAGE = ROOT / 'jellyfin_connect.html'
# Frame Cinema's control folder in Chrome's Flatpak data, at the same path inside the sandbox.
CONNECT_PAGE = Path.home() / '.var/app/com.google.Chrome/config/frame-cinema-control/jellyfin_connect.html'
MAX_LENGTH = 512
DEFAULT_PORTS = {'http': 80, 'https': 443}
HOST_NAME = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*')
BASE_SEGMENT = re.compile(r'[A-Za-z0-9_~-][A-Za-z0-9._~-]*')
# Jellyfin Web's own sign-in and setup routes (hash router, 10.7 to 10.10).
# They are treated like other services' sign-in pages: no media control.
SIGN_IN_ROUTE = re.compile(r'!?/(?:login|forgotpassword|forgotpasswordpin|selectserver|addserver|wizard|startup)(?:[./?]|$)')


def settings_path(environ=None):
    environ = os.environ if environ is None else environ
    data = (environ.get('FRAME_CINEMA_PREVIEW_GODOT_DATA') or environ.get('XDG_DATA_HOME')
            or str(Path.home() / '.local/share'))
    return Path(data) / 'FrameCinema' / 'jellyfin.json'


def normalize(text):
    """'scheme://host[:port][/base]' for a typed address, or ValueError.
    A bare host gets http://, and a pasted client address loses its /web/... part."""
    if not isinstance(text, str):
        raise ValueError('Enter a server address')
    text = text.strip()
    if not text or len(text) > MAX_LENGTH or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in text):
        raise ValueError('Enter a server address')
    if '://' not in text:
        text = 'http://' + text
    parts = urlsplit(text)
    scheme = parts.scheme.lower()
    if scheme not in DEFAULT_PORTS or parts.username is not None or parts.password is not None:
        raise ValueError('Use an http:// or https:// address without a user name')
    if parts.query or parts.fragment or '?' in text or '#' in text:
        raise ValueError('Leave out ? and # parts')
    host = (parts.hostname or '').rstrip('.')
    port = parts.port  # ValueError when out of range or not a number.
    if port == 0:
        raise ValueError('Invalid port')
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if not HOST_NAME.fullmatch(host) or len(host) > 253:
            raise ValueError('Invalid server name') from None
        netloc = host
    else:
        netloc = f'[{address.compressed}]' if address.version == 6 else address.compressed
    if port is not None and port != DEFAULT_PORTS[scheme]:
        netloc += f':{port}'
    segments = [segment for segment in parts.path.split('/') if segment]
    if 'web' in segments:
        segments = segments[:segments.index('web')]
    if any(not BASE_SEGMENT.fullmatch(segment) or segment in ('.', '..') for segment in segments):
        raise ValueError('Invalid server path')
    return f'{scheme}://{netloc}' + ''.join('/' + segment for segment in segments)


def _split(server):
    parts = urlsplit(server)
    return parts.scheme + '://' + parts.netloc, parts.path


def client_url(server):
    return normalize(server) + '/web/'


def load(path=None):
    """The saved server, or None when there is none or it is no longer valid."""
    try:
        value = json.loads((path or settings_path()).read_text(encoding='utf-8'))
        return normalize(value.get('server')) if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def save(server, path=None):
    server = normalize(server)
    path = path or settings_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps({'server': server}) + '\n', encoding='utf-8')
    temporary.chmod(0o600)
    temporary.replace(path)
    return server


def is_client_url(url, server):
    """A page of this server's web client, other than its sign-in and setup routes."""
    if not server:
        return False
    try:
        origin, base = _split(normalize(server))
        parts = urlsplit(url)
        if parts.username is not None or parts.password is not None or parts.scheme not in DEFAULT_PORTS:
            return False
        page = normalize(parts.scheme + '://' + parts.netloc)
    except ValueError:
        return False
    if page != origin or not (parts.path == base + '/web' or parts.path.startswith(base + '/web/')):
        return False
    return not SIGN_IN_ROUTE.match(parts.fragment)


def script_value(server):
    """The server as the page scripts compare it with location.origin and pathname."""
    try:
        origin, base = _split(normalize(server))
    except ValueError:
        return None
    return {'origin': origin, 'base': base}


def connect_url(server=None, error=False):
    """The bundled connect page; a saved or rejected address is only a prefill."""
    values = {}
    if isinstance(server, str) and server:
        values['server'] = server[:MAX_LENGTH]
    if error:
        values['error'] = '1'
    return CONNECT_PAGE.as_uri() + ('#' + urlencode(values, quote_via=quote) if values else '')


def stage_connect_page(target=None):
    """Copy the bundled connect page to where Flatpak Chrome can open it."""
    target = target or CONNECT_PAGE
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = target.with_suffix('.tmp')
    temporary.write_bytes(SOURCE_PAGE.read_bytes())
    temporary.chmod(0o600)
    temporary.replace(target)
    return target


def connect_page(url):
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme == 'file' and parts.netloc in ('', 'localhost') and unquote(parts.path) == CONNECT_PAGE.as_posix()


def submission(url):
    """The address typed on the connect page (its form submits ?server=), or None."""
    if not connect_page(url):
        return None
    values = parse_qs(urlsplit(url).query, keep_blank_values=True, max_num_fields=4).get('server')
    return values[0][:MAX_LENGTH + 1] if values else None
