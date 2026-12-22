from urllib.request import HTTPRedirectHandler
from urllib.parse import urlsplit


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def https_link(url: str) -> bool:
    if any(char.isspace() or char == "\\" or ord(char) < 32 for char in url):
        return False
    try:
        target = urlsplit(url)
        return target.scheme == "https" and bool(target.hostname) and target.username is None and target.password is None
    except ValueError:
        return False
