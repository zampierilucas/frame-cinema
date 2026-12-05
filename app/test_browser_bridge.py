import time
import unittest
from unittest.mock import patch
from pathlib import Path
import tempfile
from urllib.parse import urlencode
from browser_bridge import connect_jellyfin, developer_hooks, dispatch, keep_page_focused
import jellyfin_server


class DeveloperHookTests(unittest.TestCase):
    def test_page_screenshots_are_off_unless_asked_for(self):
        self.assertFalse(developer_hooks({}))
        self.assertFalse(developer_hooks({'FRAME_CINEMA_DEVELOPER': '0'}))
        self.assertTrue(developer_hooks({'FRAME_CINEMA_DEVELOPER': '1'}))


class FocusTests(unittest.TestCase):
    class Browser:
        def __init__(self, error=None):
            self.calls, self.error = [], error

        def request(self, method, params=None, session=None, timeout=4):
            self.calls.append((method, params, session))
            if self.error:
                raise self.error
            return {}

    def test_page_session_keeps_focus_through_window_focus_churn(self):
        browser = self.Browser()
        self.assertTrue(keep_page_focused(browser, 'page-session'))
        self.assertEqual(browser.calls, [('Emulation.setFocusEmulationEnabled', {'enabled': True}, 'page-session')])

    def test_a_browser_without_focus_emulation_still_runs_the_service(self):
        for error in (RuntimeError('unsupported'), TimeoutError()):
            self.assertFalse(keep_page_focused(self.Browser(error), 'page-session'))


class CommandTests(unittest.TestCase):
    def command(self, **overrides):
        return dict({'id': 12, 'op': 'toggle_play', 'created': time.time()}, **overrides)

    def test_rejects_bad_or_expired_commands_without_page_execution(self):
        with patch('browser_bridge.operation') as operation:
            for command in [[], {}, self.command(op='arbitrary_script'), self.command(created=0),
                            self.command(created='invalid'), self.command(id=True)]:
                self.assertFalse(dispatch(None, None, command)['ok'])
            operation.assert_not_called()

    def test_preserves_request_id_when_page_refuses_command(self):
        with patch('browser_bridge.operation', return_value={'ok': False, 'reason': 'not_seekable'}):
            self.assertEqual(dispatch(None, None, self.command()), {'id': 12, 'ok': False, 'reason': 'not_seekable'})

    def test_errors_are_generic_and_do_not_lose_acknowledgement(self):
        with patch('browser_bridge.operation', side_effect=RuntimeError('page detail must not leak')):
            self.assertEqual(dispatch(None, None, self.command()), {'id': 12, 'ok': False, 'reason': 'unavailable'})

    def test_accepts_only_explicit_success_and_known_reason(self):
        with patch('browser_bridge.operation', return_value={'ok': True, 'reason': 'unexpected page detail'}):
            self.assertEqual(dispatch(None, None, self.command()), {'id': 12, 'ok': True, 'reason': ''})


class JellyfinConnectTests(unittest.TestCase):
    class Browser:
        def __init__(self, url):
            self.url, self.calls = url, []

        def request(self, method, params=None, session=None, timeout=4):
            self.calls.append((method, params, session))
            return {'targetInfo': {'url': self.url}} if method == 'Target.getTargetInfo' else {}

    def submit(self, typed):
        page = jellyfin_server.CONNECT_PAGE.as_uri()
        browser = self.Browser(page if typed is None else page + '?' + urlencode({'server': typed}))
        with tempfile.TemporaryDirectory() as temp:
            settings = Path(temp) / 'FrameCinema/jellyfin.json'
            handled = connect_jellyfin(browser, 'connect-session', 'tab', settings)
            saved = jellyfin_server.load(settings)
        return handled, saved, [call for call in browser.calls if call[0] == 'Page.navigate']

    def test_a_valid_address_is_saved_and_its_web_client_opened(self):
        handled, saved, navigations = self.submit(' 192.168.1.20:8096 ')
        self.assertTrue(handled)
        self.assertEqual(saved, 'http://192.168.1.20:8096')
        self.assertEqual(navigations, [('Page.navigate', {'url': 'http://192.168.1.20:8096/web/'}, 'connect-session')])

    def test_an_invalid_address_returns_to_the_page_without_saving(self):
        handled, saved, navigations = self.submit('ftp://user@server')
        self.assertTrue(handled)
        self.assertIsNone(saved)
        url = navigations[0][1]['url']
        self.assertTrue(jellyfin_server.connect_page(url) and url.endswith('&error=1'))

    def test_the_page_before_submission_is_left_alone(self):
        self.assertEqual(self.submit(None), (False, None, []))


if __name__ == '__main__':
    unittest.main()
