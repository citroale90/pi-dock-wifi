"""Authenticated CGI for the existing nginx/fcgiwrap dashboard. No CLI calls."""

import json
import os
import insights
import repeater
import secrets
import sys
import time

from storage import IFACE, Store, atomic, lock, read, validate, validate_repeaters


def api(store, method, data=None):
    if method == "GET":
        cfg = store.config()
        status = read(store.status, {})
        age = int(time.time()) - status.get("at", 0)
        stale = not 0 <= age <= max(105, cfg["interval"] * 2 + 30)
        status.pop("token", None)
        status["grace_left"] = max(0, status.get("grace_left", 0) - max(age, 0))
        for view in status.get("radios", {}).values():
            view["stale"] = (
                not 0
                <= int(time.time()) - view.get("at", 0)
                <= max(105, cfg["interval"] * 2 + 30)
            )
        if not stale:
            repeater.totals(store, cfg, int(time.time()), status.get("radios", {}))
        return dict(
            status,
            config=cfg,
            repeater_api=repeater.sources(store, cfg.get("repeaters", {})),
            stale=stale,
            busy=store.request.exists(),
        )
    if method != "POST" or not isinstance(data, dict):
        raise ValueError("method")
    with lock(store.mutex):
        cfg = store.config()
        status = read(store.status, {})
        action = data.get("action")
        if action in ("alias", "retention"):
            return insights.change(store, data)
        if store.request.exists() or any(
            v.get("phase") == "RECOVERING" for v in status.get("radios", {}).values()
        ):
            raise BlockingIOError
        if action == "repeaters":
            if data.get("previous") != cfg.get("repeaters", {}):
                raise BlockingIOError
            repeater.save(
                store,
                cfg.get("repeaters", {}),
                validate_repeaters(data["repeaters"]),
                data,
            )
            return {"saved": True}
        if action == "settings":
            if data.get("previous") != cfg:
                raise BlockingIOError
            settings = data["config"]
            if isinstance(settings, dict) and "repeaters" in settings:
                if settings["repeaters"] != cfg.get("repeaters", {}):
                    raise ValueError("use repeaters action")
                settings = {k: v for k, v in settings.items() if k != "repeaters"}
            atomic(store.settings, validate(settings))
            return {"saved": True}
        name = data.get("iface")
        if (
            not isinstance(name, str)
            or not IFACE.fullmatch(name)
            or action not in ("check", "recover")
        ):
            raise ValueError("action")
        radio = status.get("radios", {}).get(name)
        now = int(time.time())
        if (
            not radio
            or cfg["mode"] == "off"
            or not 0 <= now - radio.get("at", 0) <= max(90, cfg["interval"] + 30)
            or not 0 <= now - status["at"] <= max(90, cfg["interval"] + 30)
        ):
            raise BlockingIOError
        req = dict(
            id=secrets.token_hex(8),
            iface=name,
            at=now,
            action=action,
            epoch=status["epoch"],
        )
        if action == "recover":
            if (
                data.get("confirm") is not True
                or cfg["mode"] != "auto"
                or not radio["clients"]
                or data.get("clients") != radio["clients"]
                or data.get("at") != radio["at"]
                or radio["inhibit"]
                or radio["state"] != "ENABLED"
                or not radio["verifiable"]
                or not radio.get("ipv4")
                or not radio.get("complete")
            ):
                raise BlockingIOError
            req["clients"] = radio["clients"]
        atomic(store.request, req)
        return {"id": req["id"]}


def cgi(environ, body):
    method = environ.get("REQUEST_METHOD")
    if method not in ("GET", "POST"):
        return "405 Method Not Allowed", {}
    data = None
    if method == "GET" and environ.get("QUERY_STRING") == "view=router":
        from router import Control

        return "200 OK", Control(Store()).view()
    if method == "GET" and environ.get("QUERY_STRING", "").startswith("view="):
        from urllib.parse import parse_qs

        args = parse_qs(environ["QUERY_STRING"], max_num_fields=4)
        window = int(args.get("window", ["300"])[0])
        if args.get("view") != ["insights"] or window not in (300, 3600, 86400):
            raise ValueError("query")
        return "200 OK", insights.report(Store(), window, int(time.time()))
    if method == "POST":
        if environ.get("HTTP_X_DASHBOARD_REQUEST") != "1":
            return "403 Forbidden", {}
        size = int(environ.get("CONTENT_LENGTH", "0"))
        if (
            environ.get("CONTENT_TYPE", "").split(";")[0] != "application/json"
            or not 0 < size <= 4096
        ):
            return "400 Bad Request", {}
        data = json.loads(body.read(size))
        if isinstance(data, dict) and data.get("action") == "router":
            from router import Control

            return "200 OK", Control(Store()).submit(data, environ.get("HTTPS") == "on")
    return "200 OK", api(Store(), method, data)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        code, result = cgi(os.environ, sys.stdin.buffer)
    except BlockingIOError:
        code, result = "409 Conflict", {}
    except (ValueError, TypeError, KeyError):
        code, result = "400 Bad Request", {}
    except Exception:
        code, result = "503 Service Unavailable", {}
    print(
        "Status: "
        + code
        + "\r\nCache-Control: no-store\r\nContent-Type: application/json\r\n\r\n"
        + json.dumps(result)
    )
