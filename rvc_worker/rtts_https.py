"""Verified HTTPS for RPTTS and the RVC model setup process."""

import ssl
import sys
import urllib.request


def urlopen(request, *, timeout):
    if sys.platform == "win32" and request.type == "https":
        import truststore

        # Windows builds and verifies the chain, including issuers it retrieves on demand.
        context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.set_alpn_protocols(["http/1.1"])
        return urllib.request.urlopen(request, timeout=timeout, context=context)
    return urllib.request.urlopen(request, timeout=timeout)
