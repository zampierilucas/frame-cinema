"""Export the actual production page operations for the offline host DOM tests."""
import json
from unittest.mock import Mock, patch
from media_control import STATE, operation, page_prefix
# A fixed saved Jellyfin server, so the export never depends on this machine's settings.
JELLYFIN = 'http://jellyfin.test:8096'


def scripts():
    commands = {}
    with patch('jellyfin_server.load', return_value=JELLYFIN):
        for name in ('toggle_play', 'back_10', 'forward_10'):
            with patch('media_control.evaluate', return_value={'ok': False}) as evaluate:
                operation(Mock(), 'fixture', name)
                commands[name] = evaluate.call_args.args[2]
    return {'state': page_prefix(JELLYFIN) + STATE, 'commands': commands}


if __name__ == '__main__':
    print(json.dumps(scripts()))
