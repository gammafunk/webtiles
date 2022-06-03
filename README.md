webtiles
========

A simple client library for the WebTiles server protocol of the game [Dungeon
Crawl: Stone Soup](http://crawl.develz.org/). The library has enough
functionality to support the [beem](https://github.com/gammafunk/beem),
[Cerebot](https://github.com/gammafunk/cerebot), and
[LomLobot](https://github.com/gammafunk/lomlobot) projects. It handles the
basics of connecting, authentication, reading/sending JSON messages, getting
game types, updating RC files, updating lobby data, watching and playing games.

Dependencies
------------

* Python 3.8 or later
* websockets module (8.1 tested)

Installation
------------

The *websockets* module is available in PyPI. You can install the *webtiles*
package directly from its repository with pip3. For example:

    pip3 install --user git+https://github.com/gammafunk/webtiles.git

Documentation
-------------

See the pydoc for [connection.py](webtiles/connection.py) and
[client.py](webtiles/client.py). Also see the RC update script in
[updaterc.py](webtiles/updaterc.py), which is installed by `pip3`
`update-dcss-rc`, as well as [gameclient.py](webtiles/gameclient.py), which is
installed as `webtiles-client`.

The `WebTilesClient` class provides a basic WebTiles client. It uses the
`WebTilesConnection` class handle details of the WebTiles websocket and JSON
protocol.
