"""Update RC files on a WebTiles account for a set of games and servers."""

import argparse
import asyncio
import getpass
import logging
import os
import os.path
import re
import sys

from urllib.parse import urlparse

from .client import WebTilesClient, SERVERS
from .error import WebTilesError, WebTilesLoginError

_log = logging.getLogger(__name__)
_log.setLevel(logging.INFO)
_log.addHandler(logging.StreamHandler())

class RCUpdater(WebTilesClient):

    def __init__(self, websocket_url, username, password, update_games,
            rc_text, *args, **kwargs):

        super().__init__(websocket_url, username=username, password=password,
                reconnect_wait=0, **kwargs)

        self.update_games = update_games
        self.matching_games = None
        self.rc_text = rc_text

    def log_info(self, message, *, debug=False, **kwargs):
        super().log_info(message, debug=debug, logger=_log, **kwargs)

    def log_error(self, message, *, trace=False, **kwargs):
        super().log_error(message, trace=trace, logger=_log, **kwargs)

    async def do_rc_updates(self):
        for game in self.matching_games:
            await self.send_set_rc(game, self.rc_text)
            await asyncio.sleep(0.5)
            # Check that our update was successful.
            current_rc = await self.get_rc(game)
            if current_rc != self.rc_text:
                raise WebTilesError("RC data did not match after update for"
                        " game {game}")

        self.stop()

    async def handle_pre_read(self):
        await super().handle_pre_read()

        if not (self.logged_in
                and self.available_games
                and self.update_games
                and not self.matching_games):
            return

        self.matching_games = []
        for game in self.update_games:
            matching_game = self.search_games(game)

            if not matching_game:
                raise WebTilesError(f"Game {game} not found on server")

            self.matching_games.append(matching_game)

        asyncio.ensure_future(self.do_rc_updates())


    async def handle_message(self, message):

        try:
            await super().handle_message(message)

        except WebTilesLoginError:
            self.log_error(f"Login failed for user {self.username}")
            sys.exit(1)

async def run_updates(urls, username, password, update_games, rc_text):
    """Handle the update to each server."""

    for url in urls:
        hostname = urlparse(url).hostname
        updater = RCUpdater(url, username, password, update_games, rc_text)
        _log.info(f"Updating server {hostname}")

        await updater.start()

    _log.info("Updates complete.")


def main():
    server_codes = ", ".join(sorted(SERVERS.keys()))

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("servers", nargs='+',
                        metavar=("<server-name|url>"),
                        help=("Servers to update, each a websocket URL or one "
                            f"of the following server names: {server_codes}"))
    parser.add_argument("-f", dest="rc_file", metavar="<rc-file>",
                        default=None, help="The rc file to use.")
    parser.add_argument("-u", dest="username", metavar="<username>",
                        help="The account username.", default=None)
    parser.add_argument("-p", dest="password", metavar="<password>",
                        help="The account password.", default=None)
    parser.add_argument("-g", dest="games", metavar="<game1>[,<game2>,...]",
                        help="Comma-seperated list of games to update "
                        "(default: %(default)s).", default="trunk")
    args = parser.parse_args()

    rc_file = args.rc_file
    if rc_file is None:
        if os.path.isfile(os.environ["HOME"] + "/.crawl/init.txt"):
            rc_file = os.environ["HOME"] + "/.crawl/init.txt"
        elif os.path.isfile(os.environ["HOME"] + "/.crawlrc"):
            rc_file = os.environ["HOME"] + "/.crawlrc"
        else:
            _log.error("No Crawl RC found and none given with -f")
            sys.exit(1)

    update_urls = []
    for server in args.servers:
        match = re.match("(wss?://.+)", server, re.I)
        if match:
            update_urls.append(match.group(1))
        elif server.lower() in SERVERS:
            update_urls.append(SERVERS[server.lower()])
        else:
            _log.error(f"Unrecognized server: {server}")
            sys.exit(1)

    update_games = args.games.split(",")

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

    rc_fh = open(rc_file)
    rc_text = rc_fh.read()
    _log.info(f"Read {len(rc_text)} bytes from file {rc_file}")

    _log.info(f"Updating RC of user {username} for game(s):"
            " {}".format(", ".join(update_games)))
    ioloop = asyncio.get_event_loop()
    ioloop.run_until_complete(run_updates(update_urls, username, password,
                                          update_games, rc_text))
