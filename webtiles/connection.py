""" A WebTiles library for python"""

import asyncio
import html
import json
import logging
import re
import time
import websockets
import zlib

from .error import WebTilesError
from .keyboard import convert_input_string, CrawlKeyCode

_log = logging.getLogger(__name__)

class WebTilesConnection():
    """A connection to a WebTiles server. Inherit from this and extend
    `handle_message()` to handle additional message types or process those that
    `WebTilesConnection` already handles. This class handles the basics of the
    WebTiles JSON protocol, including logging in, handling lobby and game data,
    getting/settig RCs, watching players, and playing a game.

    It doesn't client behaviour such as running a processing loop and logging.
    See WebTilesClient for that functionality.

    The `websocket` property holds the websocket instance of the current
    connection. When logged in through either `connect()` or `send_login()`,
    the `logged_in` property will be true, and `username` will hold the current
    username. The game list is only received after login, and is a dict in the
    `games` property with each key a descriptive name and each value a game
    type id. The game id is used when playing and setting the rc file.

    For lobby data, lobby entries are available in `lobby_entries` and can be
    retrieved by game username and game id with `get_lobby_entry()`. Each entry
    is a dictionary with keys 'username', 'game_id', 'id' (a unique game
    identifier used by the server), 'idle_time', and 'spectator_count'.
    Additionally we add the key 'time_last_update' with the time of the last
    update to the entry.

    `lobby_complete` will be True when the server indicates that it's sent a
    complete set of entries.

    The set `spectators` holds a set spectators, excluding the username of
    `username`.

    Failed login creditials raise `WebTilesLoginError`, and other
    WebTiles-specific errrors raise `WebTilesError`."""

    def reset(self):
        """Reset our state to the default."""

        self.websocket = None
        """The websocket object."""

        self.logged_in = False
        self.username = None

        self.rcfile_contents = None
        self.available_games = []
        self.lobby_entries = []
        self.lobby_complete = None

        self.player = None
        self.game = None
        self.watching = False
        self.playing = False

        self.spectators = set()

    def reset_game_end(self):
        self.ended_reason = None
        self.ended_message = None
        self.ended_dump_url = None

    def __init__(self, *args, **kwargs):

        self.decomp = zlib.decompressobj(-zlib.MAX_WBITS)
        self.reset()
        self.reset_game_end()

    async def disconnect(self):
        """Close the websocket if it's open and reset the connection state."""

        if self.websocket and self.websocket.open:
            await self.websocket.close()

        self.reset()

    async def send(self, message):
        """Send a message dictionary to the server. The message should be a
        dict with a 'msg' key having a webtiles message type."""

        if 'msg' not in message:
            raise WebTilesError("Message dict must contain a 'msg' key.")
        elif not self.websocket:
            raise WebTilesError("Attempt to send when not connected.")

        await self.websocket.send(json.dumps(message))

    async def send_login(self, username, password):
        """Send the login message. This is usually called by `connect()`, but
        the `send_login()` method can be used to authenticate after connecting
        without credentials. The `logged_in` property will only be True after
        the server responds with a 'login_complete' message."""

        msg = {'msg'      : 'login',
               'username' : username,
               'password' : password}
        # XXX We don't yet support cookie login. This isn't useful for any
        # project using the library right now, but may be in the future.
        await self.send(msg)
        self.username = username

    async def connect(self, websocket_url, *args, username=None, password=None,
            **kwargs):
        """Connect to the given websocket URL with optional credentials.
        Additional arguments are passed to `webscokets.connect()`."""

        if username and not password:
            raise WebTilesError("Username given but no password given.")

        self.websocket = await websockets.connect(websocket_url,
                *args,
                # WebTiles servers use a custom ping/pong JSON message instead
                # of using the WebSocket protocol ping/pong control frames.
                # Hence we disable ping_timeout, which uses the control frame
                # protocol, implement the JSON pong response, and let the
                # WebTiles server close the connection if it sees a timeout.
                # Any such closure will lead to an exception being raised.
                ping_timeout=None,
                open_timeout=None,
                **kwargs)

        if username:
            await self.send_login(username, password)

    async def read(self):
        """Read a WebSocket message, returning a list of message dictionaries.
        Each dict will have a 'msg' component with the type of message along
        with any other message-specific details. Returns None if we can't parse
        the JSON, since some older game versions send bad messages we need to
        ignore."""

        if not self.websocket:
            raise WebTilesError("Attempt to read when stopped.")

        comp_data = await self.websocket.recv()
        comp_data += bytes([0, 0, 255, 255])
        json_message = self.decomp.decompress(comp_data)
        json_message = json_message.decode('utf-8')

        try:
            message = json.loads(json_message)

        except ValueError as e:
            # Invalid JSON happens with data sent from older games (0.11 and
            # below), so don't spam the log with these. XXX can we ignore only
            # those messages and log other parsing errors?
            _log.debug(f"Ignoring unparseable JSON (error: {e.args[0]}): "
                    f"{json_message}")
            return

        if 'msgs' in message:
            messages = message['msgs']
        elif 'msg' in message:
            messages = [message]
        else:
            raise WebTilesError("JSON doesn't define either 'msg' or 'msgs'")

        return messages

    async def handle_message(self, message):
        """Given a response message dictionary, handle the message. This method
        can be extended in derived classes to handle other message types or to
        additional handling, but this base method must be called to properly
        manage connection state."""

        if message['msg'] == 'ping':
            await self.send({'msg' : 'pong'})

        if message['msg'] == 'close':
            await self.disconnect()

        if message['msg'] == 'login_success':
            self.logged_in = True

        if message['msg'] == 'lobby_entry':
            self.update_lobby_entries([message])

        if message['msg'] == 'lobby_remove':
            self.remove_lobby_entry(message['id'])

        if message['msg'] == 'lobby_complete':
            self.lobby_complete = True

        if message['msg'] == 'set_game_links':
            game_pattern = r'<a href="#play-([^"]+)">'
            self.available_games = []
            for m in re.finditer(game_pattern, message['content']):
                game_id = m.group(1)
                self.available_games.append(game_id)

        if message['msg'] == 'lobby_clear':
            self.lobby_entries = []
            self.lobby_complete = False

        if message['msg'] == 'rcfile_contents':
            self.log_info(f"Got RC contents: {message['contents']}",
                    debug=True)
            self.rcfile_contents = message['contents']

        if message['msg'] == 'watching_started':
            self.player = message['username']
            self.watching = True
            self.playing = False

            self.reset_game_end()

        if message['msg'] == 'update_spectators':
            self.parse_spectator_message(message)

        if message['msg'] == 'game_started':
            self.player = self.username
            self.playing = True
            self.watching = False

            self.reset_game_end()

        if (message['msg'] == 'game_ended'
                or message['msg'] == 'go_lobby'
                or message['msg'] == 'reload_url'):
            self.player = None
            self.game = None

            self.watching = False
            self.playing = False

            if message['msg'] == 'game_ended':
                self.ended_reason = message['reason']
                self.ended_message = message['message']
                self.ended_dump_url = message['dump']

    async def send_set_rc(self, game_id, rc_text):
        """Update the user's RC file on the server. If the connection isn't
        logged in, raise an exception."""

        if not self.logged_in:
            raise WebTilesError(
                "Attempted to send RC update when not logged in")

        await self.send({'msg'      : 'set_rc',
                         'game_id'  : game_id,
                         'contents' : rc_text})

    async def send_get_rc(self, game_id):
        """Send the 'get_rc' message to retrieve the users RC file for the
        given game. Raises WebTilesError if not logged in."""

        if not self.logged_in:
            raise WebTilesError("Attempted to get RC when not logged in.")

        self.rcfile_contents = None
        await self.send({'msg' : 'get_rc', 'game_id' : game_id})

    def get_lobby_entry(self, username, game_id=None):
        """Get the lobby entry of a game by player and optionally by game id.
        If `game_id` is not supplied, a list of entries is returned."""

        entries = []
        for entry in self.lobby_entries:
            if entry['username'] == username:
                if game_id is None:
                    entries.append(entry)
                elif entry['game_id'] == game_id:
                    return entry

        return entries

    def remove_lobby_entry(self, process_id):
        """Remove a lobby entry with the given process id. This id is included
        in a 'lobby_remove' message."""

        for entry in self.lobby_entries:
            if entry['id'] == process_id:
                self.lobby_entries.remove(entry)
                break

        _log.debug('Unknown lobby id %s', process_id)

    def update_lobby_entries(self, entries):
        current_time = time.time()
        for entry in entries:
            entry['time_last_update'] = current_time
            cur_entry = self.get_lobby_entry(entry['username'],
                                             entry['game_id'])
            if cur_entry:
                cur_entry.update(entry)
            else:
                self.lobby_entries.append(entry)

    def parse_spectator_message(self, message):
        # Strip of html tags from names
        names = re.sub(r'</?(a|span)[^>]*>', '', message['names'])
        # Ignore the Anons.
        names = re.sub(r'( and )?\d+ Anon', '', names, 1)
        self.spectators = set()
        # Exclude ourself from this list.
        for n in names.split(', '):
            if n != self.username:
                self.spectators.add(n)

    def parse_chat_message(self, message):
        """Parse a game chat message, returning a tuple with the sender's
        username and the chat text. HTML entities in the text are decoded."""

        # Remove html formatting
        msg_pattern = r'<span[^>]+>([^<]+)</span>: <span[^>]+>([^<]+)</span>'
        match = re.match(msg_pattern, message['content'])
        if not match:
            raise WebTilesError("Unable to parse chat message: "
                    f"{message['content']}")

        sender = match.group(1)
        chat_text = match.group(2)

        return (sender, html.unescape(chat_text))

    async def send_chat(self, chat_text):
        """Send a WebTiles chat message. Here `chat_text` should be a simple
        string."""

        if not self.watching and not self.playing:
            raise WebTilesError("Attempted to send chat message when not"
                    " watching or playing a game.")

        elif not self.logged_in:
            raise WebTilesError(
                "Attempted to send chat message when not logged in.")

        await self.send({'msg' : 'chat_msg', 'text' : chat_text})

    async def send_watch_player(self, username):
        """Attempt to watch the given user. After calling this method, the
        connection won't be in a 'watching' state until it receives a watch
        acknowledgement from the WebTiles server."""

        await self.send({'msg'      : 'watch',
                         'username' : username})
        self.player = username

    async def send_stop_watching(self):
        """Send a message telling the server to stop watching this game."""

        if not self.watching:
            raise WebTilesError("Attempted to stop watching when no player"
                    " is being watched.")

        await self.send({'msg' : 'go_lobby'})
        self.player = None

    async def send_play_game(self, game_id):
        """Send a request to play the given game, which should be a valid game
        id for the current server."""

        if not self.logged_in:
            raise WebTilesError("Attempted play a game when not logged in.")

        elif self.playing:
            raise WebTilesError("Attempted play a game while already playing.")

        await self.send({'msg' : 'play', 'game_id' : game_id})
        self.player = self.username
        self.game = game_id

    async def send_keycode(self, keycode):
        """Send a keycode game input message. Must be currently playing a
        game."""

        if not self.playing:
            raise WebTilesError("Attempted to send game keycode when not"
                    " playing.")

        await self.send({'msg' : 'key', 'keycode' : keycode})

    async def send_input(self, text):
        """Send a non-keycode game input message. Must be currently playing a
        game."""

        if not self.playing:
            raise WebTilesError("Attempted to send game input when not"
                    " playing.")

        await self.send({'msg' : 'input', 'text' : text})

    async def send_input_string(self, input_string):
        """Convert an input string as expected by
        `keyboard.convert_input_string` into a series of inputs that are sent
        to WebTiles while playing a game."""

        if not self.playing:
            raise WebTilesError("Attempted to send game input when not"
                    " playing.")

        for k in convert_input_string(input_string):
            if isinstance(k, CrawlKeyCode):
                await self.send_keycode(k)
            else:
                await self.send_input(k)

