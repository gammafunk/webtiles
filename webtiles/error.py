class WebTilesError(Exception):
    pass

class WebTilesLoginError(WebTilesError):
    pass

class WebTilesTimeout(WebTilesError):
    pass
