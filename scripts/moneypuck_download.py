"""Descarga de MoneyPuck con diagnóstico de errores HTTP."""

import html
import re
import urllib.error
import urllib.request


def open_moneypuck(url, timeout=90):
    try:
        response = urllib.request.urlopen(url, timeout=timeout)
    except urllib.error.HTTPError as error:
        print(
            f"MoneyPuck rechazó la descarga: HTTP {error.code}",
            flush=True,
        )
        print(f"URL de respuesta: {error.geturl()}", flush=True)

        for name in (
            "Content-Type", "Server", "Via", "X-Cache", "Retry-After"
        ):
            value = error.headers.get(name)
            if value:
                print(f"{name}: {value}", flush=True)

        try:
            body = error.read(4096).decode("utf-8", errors="replace")
            body = re.sub(
                r"<(script|style)\b[^>]*>.*?</\1>",
                " ", body, flags=re.I | re.S,
            )
            body = html.unescape(re.sub(r"<[^>]+>", " ", body))
            message = " ".join(body.split())[:800]
            print(
                f"Mensaje del servidor: {message or '(sin texto)'}",
                flush=True,
            )
        except OSError:
            print("No se pudo leer el mensaje del servidor.", flush=True)
        finally:
            error.close()
        raise

    print(
        f"MoneyPuck: HTTP {response.status}; URL: {response.geturl()}",
        flush=True,
    )
    print(
        f"Content-Type: {response.headers.get('Content-Type')}",
        flush=True,
    )
    return response
