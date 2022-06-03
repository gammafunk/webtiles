import asyncio
import logging
import sys
import time
import traceback

from .error import WebTilesError, WebTilesLoginError, WebTilesTimeout
from .connection import WebTilesConnection

# Websocket urls for the official servers (and CDI).
SERVERS = {
    'cao'  : 'ws://crawl.akrasiac.org:8080/socket',
    'cbr2' : 'wss://cbro.berotato.org:8443/socket',
    'cdi'  : 'wss://crawl.dcss.io/socket',
    'cko'  : 'wss://crawl.kelbi.org/socket',
    'cpo'  : 'wss://crawl.project357.org/socket',
    'cue'  : 'wss://underhound.eu:8080/socket',
    'cwz'  : 'ws://webzook.net:8080/socket',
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

    def __init__(self, websocket_url, *args, username=None, password=None,
            watch_player=None, stop_on_error=True, reconnect_wait=10,
            timeout=10, **kwargs):

        super().__init__(*args, **kwargs)

        self.reset()
        self.stopping = False

        self.websocket_url = websocket_url
        self.request_username = username
        self.password = password

        self.request_player = watch_player

        self.stop_on_error = stop_on_error
        self.reconnect_wait = reconnect_wait
        self.timeout = timeout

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

    async def send_watch_player(self, username=None):

        if username:
            self.request_player = username
        elif not self.request_player:
            raise WebTilesError("No watch username provided.")

        await super().send_watch_player(self.request_player)

        self.watch_request_time = time.time()

    async def handle_pre_read(self):

        ctime = time.time()

        if (not self.logged_in
                and self.login_request_time
                and ctime - self.login_request_time >= self.timeout):
            raise WebTilesTimeout("Login request timed out.")

        if self.request_player and not self.watching:
            # We can watch without logging in, but don't attempt to watch if
            # we're in the process of logging in.
            if not self.login_request_time and not self.watch_request_time:
                await self.send_watch_player()
                self.watch_request_time = ctime
            elif (self.watch_request_time
                and ctime - self.watch_request_time >= self.timeout):
                raise WebTilesTimeout("Watch request timed out.")

    async def handle_message(self, message):

        await super().handle_message(message)

        if message['msg'] == 'login_success':
            self.login_request_time = None

        elif message["msg"] == "login_fail":
            raise WebTilesLoginError("Login failed")

        elif message['msg'] == 'watching_started':
            self.watch_request_time = None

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

                    self.log_error(f"Unable to connect: {e.args[0]}")

                    await self.maybe_wait()

                    if self.stop_on_error:
                        self.stop()
                        break

            try:
                await self.handle_pre_read()

            except asyncio.CancelledError:
                raise

            except Exception as e:
                if self.stopping:
                    break

                trace = True
                if isinstance(e, WebTilesTimeout):
                    trace=False
                self.log_error(e.args[0], trace=trace)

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

            except Exception as e:
                if self.stopping:
                    break

                self.log_error(f"Unable to read WebSocket: {e.args[0]}",
                        trace=True)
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
                    if self.stopping:
                        break

                    self.log_error("Unable to handle WebSocket message: "
                            f"{e.args[0]}", trace=True)
                    if self.stop_on_error:
                        self.stop()
                        break

            await asyncio.sleep(0.5)

        await asyncio.sleep(0)
