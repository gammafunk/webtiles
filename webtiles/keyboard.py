import enum
import re

from .error import WebTilesError

class CrawlKeyCode(enum.IntEnum):
    """This class represents non-alphanumeric keys sent to the crawl process
    via the WebTiles 'keycode' message."""

    # CK_TAB isn't defined in the KEYS but it seems reasonable to make one.
    TAB = ord('\t')
    ENTER = ord('\r')
    BKSP = 8
    ESCAPE = ord('\x1b')

    # Numpad keys
    DELETE = -255
    UP = enum.auto()
    DOWN = enum.auto()
    LEFT = enum.auto()
    RIGHT = enum.auto()

    INSERT = enum.auto()

    HOME = enum.auto()
    END = enum.auto()
    CLEAR = enum.auto()

    PGUP = enum.auto()
    PGDN = enum.auto()

    # unused
    TAB_TILE = enum.auto()

    SHIFT_UP = enum.auto()
    SHIFT_DOWN = enum.auto()
    SHIFT_LEFT = enum.auto()
    SHIFT_RIGHT = enum.auto()

    SHIFT_INSERT = enum.auto()
    SHIFT_HOME = enum.auto()
    SHIFT_END = enum.auto()
    SHIFT_CLEAR = enum.auto()

    SHIFT_PGUP = enum.auto()
    SHIFT_PGDN = enum.auto()
    SHIFT_TAB = enum.auto()

    CTRL_UP = enum.auto()
    CTRL_DOWN = enum.auto()
    CTRL_LEFT = enum.auto()
    CTRL_RIGHT = enum.auto()

    CTRL_INSERT = enum.auto()

    CTRL_HOME = enum.auto()
    CTRL_END = enum.auto()
    CTRL_CLEAR = enum.auto()

    CTRL_PGUP = enum.auto()
    CTRL_PGDN = enum.auto()
    CTRL_TAB = enum.auto()

    # Function keys for 0.27+
    F1 = -265
    F2 = enum.auto()
    F3 = enum.auto()
    F4 = enum.auto()
    F5 = enum.auto()
    F6 = enum.auto()
    F7 = enum.auto()
    F8 = enum.auto()
    F9 = enum.auto()
    F10 = enum.auto()

    # Mouse codes. We currently don't handle mouse.
    MOUSE_MOVE  = -10009
    MOUSE_CMD = enum.auto()
    MOUSE_B1 = enum.auto()
    MOUSE_B2 = enum.auto()
    MOUSE_B3 = enum.auto()
    MOUSE_B4 = enum.auto()
    MOUSE_B5 = enum.auto()
    MOUSE_CLICK = enum.auto()

key_conversion = {
"""A dict for converting non-alphanumeric key identifiers to crawl keycodes."""
    'enter' : CrawlKeyCode.ENTER,
    'del'   : CrawlKeyCode.DELETE,
    'esc'   : CrawlKeyCode.ESCAPE,
    'bksp'  : CrawlKeyCode.BKSP,
    'tab'   : CrawlKeyCode.TAB,

    # N'umpad' / Arrow keys
    'ins'   : CrawlKeyCode.INSERT,
    'home'  : CrawlKeyCode.HOME,
    'end'   : CrawlKeyCode.END,
    'pgup'  : CrawlKeyCode.PGUP,
    'pgdn'  : CrawlKeyCode.PGDN,
    'up'    : CrawlKeyCode.UP,
    'down'  : CrawlKeyCode.DOWN,
    'left'  : CrawlKeyCode.LEFT,
    'right' : CrawlKeyCode.RIGHT,

    'f1'  : CrawlKeyCode.F1,
    'f2'  : CrawlKeyCode.F2,
    'f3'  : CrawlKeyCode.F3,
    'f4'  : CrawlKeyCode.F4,
    'f5'  : CrawlKeyCode.F5,
    'f6'  : CrawlKeyCode.F6,
    'f7'  : CrawlKeyCode.F7,
    'f8'  : CrawlKeyCode.F8,
    'f9'  : CrawlKeyCode.F9,
    'f10' : CrawlKeyCode.F10,
}

shift_key_conversion = {
"""A dict for converting non-alphanumeric key identifiers to the crawl keycodes
with the shift modifier key."""
    'tab' :  CrawlKeyCode.SHIFT_TAB,

    # Numpad / Arrow keys
    'ins'   :  CrawlKeyCode.SHIFT_INSERT,
    'home'  :  CrawlKeyCode.SHIFT_HOME,
    'end'   :  CrawlKeyCode.SHIFT_END,
    'pgup'  :  CrawlKeyCode.SHIFT_PGUP,
    'pgdn'  :  CrawlKeyCode.SHIFT_PGDN,
    'up'    :  CrawlKeyCode.SHIFT_UP,
    'down'  :  CrawlKeyCode.SHIFT_DOWN,
    'left'  :  CrawlKeyCode.SHIFT_LEFT,
    'right' :  CrawlKeyCode.SHIFT_RIGHT,
}

ctrl_key_conversion = {
"""A dict for converting non-alphanumeric key identifiers to the crawl keycodes
with the ctrl modifier key."""
    # Numpad / Arrow keys
    'ins'   :  CrawlKeyCode.CTRL_INSERT,
    'home'  :  CrawlKeyCode.CTRL_HOME,
    'end'   :  CrawlKeyCode.CTRL_END,
    'pgup'  :  CrawlKeyCode.CTRL_PGUP,
    'pgdn'  :  CrawlKeyCode.CTRL_PGDN,
    'up'    :  CrawlKeyCode.CTRL_UP,
    'down'  :  CrawlKeyCode.CTRL_DOWN,
    'left'  :  CrawlKeyCode.CTRL_LEFT,
    'right' :  CrawlKeyCode.CTRL_RIGHT,
}

def convert_input_string(input_string):
    """Convert an input string containing any mix of alphanumeric or symbol
    keys along with representations of "keycode" keys such as TAB, ENTER, etc.
    that are represented in square brackets `[]` according to the
    `key_conversion` dict."""

    keycode_re = re.compile(r'(shift-|ctrl-)?(.+)', re.I)

    result = []
    parts = re.split(r'\[((?:shift-|ctrl-)?[^\]]+)\]', input_string, 0, re.I)
    for i, p in enumerate(parts):
        if i % 2:
            match = keycode_re.match(p)
            modifer = match.group(1)
            if modifer:
                modifer = modifier.lower()
                if modifier == "shift-":
                    conv = shift_key_conversion
                else:
                    conv = ctrl_key_conversion
            else:
                conv = key_conversion

            keyname = match.group(2).lower()
            if keyname not in conv:
                raise WebTilesError(
                        f"Unknown keycode in input string: {keyname}")

            result.append(conv[keyname])

        else:
            for c in p:
                result.append(c)

    return result
