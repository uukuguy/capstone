"""Direct HTTP to configured Capstone services, never to a model-selected URL."""
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # A different path or service cannot inherit the control credential.
        return None


def urlopen(target: str | Request, *, timeout: float):
    """Keep private probes and authenticated RPCs off environment proxies."""
    url = urlsplit(target.full_url if isinstance(target, Request) else target)
    if (url.scheme not in {"http", "https"} or not url.hostname
            or url.username is not None or url.password is not None or url.fragment):
        raise URLError("invalid internal service address")
    # A per-call opener leaves the process-wide model and data transports alone.
    return build_opener(ProxyHandler({}), _NoRedirect()).open(target, timeout=timeout)
