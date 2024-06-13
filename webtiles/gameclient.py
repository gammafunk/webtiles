"""WebTiles game client."""

import argparse
import asyncio
import enum
import functools
import getpass
import logging
import os
import re
import signal
import sys
import traceback

from .client import WebTilesClient, SERVERS
from .error import WebTilesError, WebTilesLoginError
from .keyboard import convert_input_string, CrawlKeyCode

_log = logging.getLogger(__name__)

# How many seconds to wait after a game ends before attempting to start the
# game again.
_retry_start = 2

class LoopCondition(enum.IntEnum):
    NEVER        = 0
    WIN          = enum.auto()
    ALWAYS       = enum.auto()

class GameClient(WebTilesClient):
    """A simple game client."""

    def __init__(self, websocket_url, username, password, game_search,
            initial_input, loop_condition, *args, **kwargs):

        super().__init__(websocket_url, username=username, password=password,
                *args, read_wait=0, stop_on_error=False, **kwargs)

        self.game_search = game_search
        self.loop_condition = loop_condition
        self.initial_input = initial_input

        self.initial_input_sent = False

    def log_info(self, message, *, debug=False):
        """Log an informational message."""

        if debug:
            _log.debug(message)
        else:
            _log.info(message)

    async def connect(self, *args, **kwargs):

        self.log_info(f"Connecting to URL {self.websocket_url}")
        await super().connect(*args, **kwargs)

    async def play_game(self):

        current_game = self.search_games(self.game_search)

        if not current_game:
            raise WebTilesError("No match for game on server: "
                    f"{self.game_search}")

        self.log_info(f"Starting game {current_game}.")
        try:
            await self.send_play_game(current_game)

        except asyncio.CancelledError:
            return

        except Exception as e:
            self.log_error(f"Unable to send play request: {e.args[0]}",
                    trace=True)
            self.stop()

    async def handle_pre_read(self):

        await super().handle_pre_read()

        if (self.logged_in and self.games and not self.playing
                and not self.play_request_time):
            await self.play_game()

    async def handle_message(self, message):

        self.log_info(f"Handle message: {message}.", debug=True)

        play_request = False
        # If we get a lobby/reload request while playing, we'll just send a new
        # play request regardless of the cause.
        if ((message['msg'] == 'go_lobby' or message['msg'] == 'reload_url')
                and self.playing):
            self.log_error("Server requests reload while playing.")
            play_request = True

        try:
            await super().handle_message(message)

        except WebTilesLoginError:
            self.log_error(f"Login failed for user {self.username}")
            os.kill(os.getpid(), signal.SIGTERM)

        # Transfer any save.
        if (message['msg'] == 'show_dialog'
                and 'html' in message
                and "latest version" in message['html']):
            await self.send_input("T")

        elif (message['msg'] == 'game_client'
                and self.playing
                and self.initial_input
                and not self.initial_input_sent):
            self.log_info(f"Sending initial input: {self.initial_input}.")

            try:
                await self.send_input_string(self.initial_input)
                self.initial_input_sent = True

            except asyncio.CancelledError:
                return

            except Exception as e:
                self.log_error(f"Unable to send initial input: {e.args[0]}")

        elif message['msg'] == 'game_ended':
            reason = "None given"
            if self.ended_reason:
                reason = self.ended_reason
            self.log_info(f"Game finished. Reason: {reason}")
            if self.ended_message:
                self.log_info(f"Game end message: \n{self.ended_message}")
            if self.ended_dump_url:
                self.log_info(f"Game Log: {self.ended_dump_url}")

            if (self.loop_condition == LoopCondition.WIN
                    and self.ended_reason == "won"
                    or self.loop_condition == LoopCondition.NEVER):
                self.stop()
            else:
                self.reset_game_end()
                play_request = True

        if play_request:
            # Unsetting `request_game` so we do an accurate game search instead
            # of using a cached game id.
            self.request_game = None
            self.initial_input_sent = False
            await asyncio.sleep(1)

def main():
    server_codes = ", ".join(sorted(SERVERS.keys()))

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', metavar=("<server-name|url>"),
            help=("A server, either a websocket URL or one of the following"
                f" server names: {server_codes}"))
    parser.add_argument('-i', dest='initial_input', metavar="<input>",
            help="The input to send after game start.", default=None)
    parser.add_argument('-d', dest='debug_mode', default=False,
            action='store_true', help="Enable debug output.")
    parser.add_argument('-o', dest='out_file', metavar="<file>",
            help="Log all output to a file.", default=None)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('-w', dest='loop_condition', action='store_const',
            const=LoopCondition.WIN, default=LoopCondition.NEVER,
            help="Loop the game until a win occurrs.")
    group.add_argument('-l', dest='loop_condition', action='store_const',
            const=LoopCondition.ALWAYS, help="Loop the game indefinitely.")
    parser.add_argument('-u', dest='username', metavar="<username>",
            help="The account username.", default=None)
    parser.add_argument('-p', dest='password', metavar="<password>",
            help="The account password.", default=None)
    parser.add_argument('-g', dest='game', metavar="<game>",
            help="A game to play (default: %(default)s).", default='trunk')
    args = parser.parse_args()

    if args.debug_mode:
        _log.setLevel(logging.DEBUG)
    else:
        _log.setLevel(logging.INFO)

    if args.out_file:
        _log.addHandler(logging.FileHandler(args.out_file))
    else:
        _log.addHandler(logging.StreamHandler())

    if args.server.lower() in SERVERS:
        url = SERVERS[args.server.lower()]
    else:
        match = re.match(r'^(wss?://.+)', args.server, re.I)
        if match:
            url = match.group(1)
        else:
            _log.error(f"Unrecognized server: {args.server}")
            sys.exit(1)

    username = args.username
    if not username:
        while not username:
            try:
                username = input("Crawl username: ")
            except:
                sys.exit(1)

    password = args.password
    if not password:
        while not password:
            try:
                password = getpass.getpass("Crawl password: ")
            except:
                sys.exit(1)

    client = GameClient(url, username, password, args.game, args.initial_input,
            args.loop_condition)

    def do_exit(signame):
        is_error = True if signame == 'SIGTERM' else False
        msg = f"Shutting down game client due to signal: {signame}"
        if is_error:
            client.log_error(msg)
        else:
            client.log_info(msg)
        client.stop()

    loop = asyncio.get_event_loop()
    if args.debug_mode:
        loop.set_debug(True)

    for signame in ('SIGINT', 'SIGTERM'):
        loop.add_signal_handler(getattr(signal, signame),
                functools.partial(do_exit, signame))

    client.log_info(f"Starting client connection to {args.server},"
            " press Ctrl+C to interrupt.")
    try:
        loop.run_until_complete(client.start())

    except asyncio.CancelledError:
        pass

    sys.exit(0)
