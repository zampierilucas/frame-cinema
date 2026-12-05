"""Jellyfin server address checks and settings; no server or network access."""
from pathlib import Path
import stat
import tempfile
import unittest
from urllib.parse import urlencode
import jellyfin_server as jellyfin


class AddressTests(unittest.TestCase):
    def test_typed_addresses_become_one_canonical_server(self):
        for typed, server in [('192.168.1.20:8096', 'http://192.168.1.20:8096'),
                              ('  HTTP://Jellyfin.LOCAL:8096/  ', 'http://jellyfin.local:8096'),
                              ('http://192.168.1.20:8096/web/index.html', 'http://192.168.1.20:8096'),
                              ('https://media.example.com:443/jellyfin/web/#', None),
                              ('https://media.example.com:443/jellyfin/web/', 'https://media.example.com/jellyfin'),
                              ('http://[FE80::1]:8096', 'http://[fe80::1]:8096'),
                              ('localhost:8096', 'http://localhost:8096')]:
            with self.subTest(typed=typed):
                if server is None:
                    with self.assertRaises(ValueError):
                        jellyfin.normalize(typed)
                else:
                    self.assertEqual(jellyfin.normalize(typed), server)

    def test_unusable_addresses_are_refused(self):
        for typed in ('', '   ', None, 42, 'ftp://server', 'file:///etc/passwd', 'javascript:alert(1)',
                      'http://user:pass@server:8096', 'http://user@server', 'http://server:8096/?token=x',
                      'http://server:8096/#/home', 'http://server:99999', 'http://server:0', 'http://ser ver',
                      'http://server_name:8096', 'http://server:8096/../admin', 'http://:8096',
                      'http://' + 'a' * 600, 'http://server\n:8096'):
            with self.subTest(typed=typed), self.assertRaises(ValueError):
                jellyfin.normalize(typed)

    def test_client_url_is_the_servers_web_folder(self):
        self.assertEqual(jellyfin.client_url('192.168.1.20:8096'), 'http://192.168.1.20:8096/web/')
        self.assertEqual(jellyfin.client_url('https://media.example.com/jellyfin'),
                         'https://media.example.com/jellyfin/web/')

    def test_a_base_path_limits_client_pages_to_that_path(self):
        server = 'https://media.example.com/jellyfin'
        self.assertTrue(jellyfin.is_client_url('https://media.example.com/jellyfin/web/#/home', server))
        self.assertTrue(jellyfin.is_client_url('https://media.example.com:443/jellyfin/web/', server))
        self.assertFalse(jellyfin.is_client_url('https://media.example.com/web/', server))
        self.assertFalse(jellyfin.is_client_url('https://media.example.com/jellyfinx/web/', server))
        self.assertFalse(jellyfin.is_client_url('https://media.example.com/jellyfin/web/', None))


class SettingsTests(unittest.TestCase):
    def test_saved_server_round_trips_privately(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'FrameCinema/jellyfin.json'
            self.assertIsNone(jellyfin.load(path))
            self.assertEqual(jellyfin.save(' 192.168.1.20:8096/ ', path), 'http://192.168.1.20:8096')
            self.assertEqual(jellyfin.load(path), 'http://192.168.1.20:8096')
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            with self.assertRaises(ValueError):
                jellyfin.save('ftp://server', path)
            self.assertEqual(jellyfin.load(path), 'http://192.168.1.20:8096')
            path.write_text('{"server": "javascript:alert(1)"}')
            self.assertIsNone(jellyfin.load(path))
            path.write_text('not json')
            self.assertIsNone(jellyfin.load(path))

    def test_settings_live_in_frame_cinemas_own_data_folder(self):
        self.assertEqual(jellyfin.settings_path({'XDG_DATA_HOME': '/data'}), Path('/data/FrameCinema/jellyfin.json'))
        self.assertEqual(jellyfin.settings_path({'FRAME_CINEMA_PREVIEW_GODOT_DATA': '/godot', 'XDG_DATA_HOME': '/data'}),
                         Path('/godot/FrameCinema/jellyfin.json'))
        self.assertEqual(jellyfin.settings_path({}), Path.home() / '.local/share/FrameCinema/jellyfin.json')


class ConnectPageTests(unittest.TestCase):
    def test_launch_url_is_the_bundled_page_with_only_a_prefill(self):
        page = jellyfin.CONNECT_PAGE.as_uri()
        self.assertEqual(jellyfin.connect_url(), page)
        self.assertEqual(jellyfin.connect_url('http://192.168.1.20:8096'), page + '#server=http%3A%2F%2F192.168.1.20%3A8096')
        self.assertEqual(jellyfin.connect_url('bad value', error=True), page + '#server=bad%20value&error=1')
        self.assertTrue(jellyfin.connect_page(jellyfin.connect_url('x', error=True)))

    def test_page_is_staged_in_chromes_flatpak_data_folder(self):
        self.assertEqual(jellyfin.CONNECT_PAGE.parent,
                         Path.home() / '.var/app/com.google.Chrome/config/frame-cinema-control')
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / 'control/jellyfin_connect.html'
            self.assertEqual(jellyfin.stage_connect_page(target), target)
            self.assertEqual(target.read_bytes(), jellyfin.SOURCE_PAGE.read_bytes())
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(target.parent.stat().st_mode), 0o700)

    def test_only_the_bundled_page_can_submit_an_address(self):
        page = jellyfin.CONNECT_PAGE.as_uri()
        self.assertEqual(jellyfin.submission(page + '?' + urlencode({'server': 'http://a:8096'})), 'http://a:8096')
        self.assertEqual(jellyfin.submission(page + '?server='), '')
        self.assertIsNone(jellyfin.submission(page))
        self.assertIsNone(jellyfin.submission(page + '#server=http://a:8096'))
        for url in ('file:///tmp/jellyfin_connect.html?server=x', 'https://evil.test' + jellyfin.CONNECT_PAGE.as_posix() + '?server=x',
                    'file://remote' + jellyfin.CONNECT_PAGE.as_posix() + '?server=x', 'not a url'):
            with self.subTest(url=url):
                self.assertIsNone(jellyfin.submission(url))


if __name__ == '__main__':
    unittest.main()
