import asyncio
import logging
import sys
import time
import traceback
from websockets.exceptions import ConnectionClosed

from .error import WebTilesError, WebTilesLoginError, WebTilesTimeout
from .connection import WebTilesConnection

# Websocket urls for the official servers.
SERVERS = {
    'cao'  : 'wss://crawl.akrasiac.org:8443/socket',
    'cbr2' : 'wss://cbro.berotato.org:8443/socket',
    'cdi'  : 'wss://crawl.dcss.io/socket',
    'cnc'  : 'wss://crawl.nemelex.cards:443/socket',
    'cpo'  : 'wss://crawl.project357.org/socket',
    'cue'  : 'wss://underhound.eu:8080/socket',
    'cxc'  : 'wss://crawl.xtahua.com/socket',
    'lld'  : 'ws://lazy-life.ddo.jp:8080/socket',
}

_log = logging.getLogger(__name__)

class WebTilesClient(WebTilesConnection):
    """This class provides a basic client with a continuous read/response task
    loop."""

    def reset(self):
        """Reset any temporary state. Cached data set by instantiation such as
        `websocket_url` is not reset."""

        super().reset()

        self.wait_task = None

        self.login_request_time = None
        self.watch_request_time = None
        self.play_request_time = None

    def __init__(self, websocket_url, *args, username=None, password=None,
            watch_player=None, play_game=None, stop_on_error=True,
            reconnect_wait=10, request_timeout=60, read_wait=0.1, **kwargs):

        super().__init__(*args, **kwargs)

        self.reset()
        self.stopping = False

        self.websocket_url = websocket_url
        self.request_username = username
        self.password = password
        self.read_wait = read_wait

        if watch_player and play_game:
            raise WebTilesError("Can't request to both watch and play.")

        self.request_player = watch_player
        self.request_game = play_game

        self.stop_on_error = stop_on_error
        self.reconnect_wait = reconnect_wait
        self.request_timeout = request_timeout

    def log_info(self, message, *, debug=False, logger=None):
        """Log an informational message."""

        if not logger:
            logger = _log

        if debug:
            logger.debug(message)
        else:
            logger.info(message)

    def log_error(self, message, *, trace=False, logger=None):
        """Log an error message to the webtiles logger. If `trace` is True,
        also log the traceback."""

        if not logger:
            logger = _log

        logger.error(message)

        if trace:
            exc_type, exc_value, exc_tb = sys.exc_info()
            logger.error("".join(
                traceback.format_exception(exc_type, exc_value, exc_tb)))

    async def connect(self, websocket_url=None, *args, username=None,
            password=None, **kwargs):

        if websocket_url:
            self.websocket_url = websocket_url

        elif not self.websocket_url:
            raise WebTilesError("No websocket URL provided.")

        if username:
            self.request_username = username
        if password:
            self.password = password

        await super().connect(self.websocket_url, *args,
                username=self.request_username, password=self.password,
                **kwargs)

        if self.request_username:
            self.login_request_time = time.time()

    async def maybe_wait(self):
        """Start and save a wait task if `reconnect_wait` is greater than 0."""

        if self.reconnect_wait > 0:
            self.wait_task = asyncio.ensure_future(
                    asyncio.sleep(self.reconnect_wait))
            await self.wait_task
            self.wait_task = None

    async def disconnect(self):

        try:
            await super().disconnect()

        except asyncio.CancelledError:
            raise

        except Exception as e:
            self.log_error(f"Error while disconnecting: {e.args[0]}",
                    debug=True, trace=True)

    def stop(self):
        """Trigger shutdown Disconnect the WebSocket and reset the client
        state."""

        self.log_info("Stopping.", debug=True)

        self.stopping = True
        asyncio.ensure_future(self.disconnect())

        if self.wait_task and not self.wait_task.done():
            self.wait_task.cancel()

    async def send(self, message):
        self.log_info(f"Sending message: {message}", debug=True)
        await super().send(message)

    async def get_rc(self, game_id):
        """Fetch and return the user's RC file for the given game."""

        await self.send_get_rc(game_id)

        while self.rcfile_contents is None:
            await asyncio.sleep(0.5)

        return self.rcfile_contents

    async def send_watch_player(self, username=None):

        if username:
            self.request_player = username
        elif not self.request_player:
            raise WebTilesError("No watch username provided.")

        await super().send_watch_player(self.request_player)

        self.request_game = None
        self.watch_request_time = time.time()

    def search_games(self, query):
        """Search for a matching game in the set of games provided by the
        server. Matches are case-insenstive, and partial matches are allowed.
        The terms 'git' and 'trunk' seen as equivalent to each other."""

        lquery = query.lower()
        matching_game = None
        search_git = lquery == 'git'
        search_trunk = lquery == 'trunk'
        for game in self.games:
            lgame = game.lower()
            # Exact match, takes priority over substring match
            if (lquery == lgame
                    or search_git and lgame == 'trunk'
                    or search_trunk and lgame == 'git'):
                matching_game = game
                break
            # Substring match, only the first substring match is used.
            elif (not matching_game
                    and (lquery in lgame
                        or search_git and 'trunk' in lgame
                        or search_trunk and 'git' in lgame)):
                matching_game = game

        return matching_game

    async def send_play_game(self, game_id):

        if game_id:
            self.request_game = game_id
        elif not self.request_game:
            raise WebTilesError("No game provided.")

        await super().send_play_game(game_id)

        self.request_player = None
        self.request_game = game_id
        self.play_request_time = time.time()

    async def handle_pre_read(self):

        ctime = time.time()

        if (not self.logged_in
                and self.login_request_time
                and ctime - self.login_request_time >= self.request_timeout):
            raise WebTilesTimeout("Login request timed out.")

        if self.request_player and not self.watching:
            # We can watch without logging in, but don't attempt to watch if
            # we're in the process of logging in.
            if not self.login_request_time and not self.watch_request_time:
                await self.send_watch_player()
                self.watch_request_time = ctime
            elif (self.watch_request_time
                and ctime - self.watch_request_time >= self.request_timeout):
                raise WebTilesTimeout("Watch request timed out.")

        if self.logged_in and self.request_game and not self.playing:
            if not self.play_request_time:
                await self.send_play_game(self.request_game)
                self.play_request_time = ctime
            elif (self.play_request_time
                    and ctime - self.play_request_time >= self.request_timeout):
                raise WebTilesTimeout("Play request timed out.")

    async def handle_message(self, message):

        await super().handle_message(message)

        if message['msg'] == 'login_success':
            self.login_request_time = None

        elif message["msg"] == "login_fail":
            raise WebTilesLoginError("Login failed")

        elif message['msg'] == 'watching_started':
            self.watch_request_time = None

        elif message['msg'] == 'game_started':
            self.play_request_time = None

    async def start(self):

        self.stopping = False

        while True:

            if self.stopping:
                break

            if not self.websocket:
                self.log_info("Connecting.", debug=True)

                try:
                    await self.connect()

                except asyncio.CancelledError:
                    raise

                except Exception as e:
                    if self.stopping:
                        break

                    self.log_error(f"Unable to connect: {e}", trace=True)

                    if self.stop_on_error:
                        self.stop()

                    await self.maybe_wait()
                    continue

            try:
                await self.handle_pre_read()

            except asyncio.CancelledError:
                raise

            except WebTilesTimeout as e:
                if self.stopping:
                    break

                self.log_error(f"Connection timeout: {e.args[0]}")

                if self.stop_on_error:
                    self.stop()
                    break

            except Exception as e:
                self.log_error(f"Connection error: {e.args[0]}",
                               trace=True)

                if self.stop_on_error:
                    self.stop()
                    break

            if self.stopping:
                break

            messages = None
            try:
                messages = await self.read()

            except asyncio.CancelledError:
                raise

            except ConnectionClosed:
                if self.stopping:
                    break

                self.log_error("Unable to read WebSocket: connection closed.")

                if self.stop_on_error:
                    self.stop()
                    break
                else:
                    self.reset()

            except Exception as e:
                self.log_error(f"Unable to read WebSocket: {e.args[0]}", trace=True)

                if self.stop_on_error:
                    self.stop()
                    break

            if not messages:
                continue

            for message in messages:

                if self.stopping:
                    break

                try:
                    await self.handle_message(message)

                except asyncio.CancelledError:
                    raise

                except Exception as e:
                    self.log_error(f"Unable to handle WebSocket message: "
                                   "{e.args[0]}", trace=True)

                    if self.stop_on_error:
                        self.stop()
                        break

            await asyncio.sleep(self.read_wait)

        await asyncio.sleep(0)
