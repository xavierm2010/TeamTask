"""Serveur de test : expose la VRAIE Api Python en JSON/HTTP pour que jsdom puisse piloter l'interface réelle.

    python tests/js/rpc_server.py <data_dir> [--demo] [--lang fr]
Écrit « PORT <n> » sur la sortie standard quand il est prêt.
"""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from teamtask.api import Api  # noqa: E402
from teamtask.core.config import AppConfig  # noqa: E402
from teamtask.demo import seed_demo  # noqa: E402

PUBLIC = {name for name in dir(Api) if not name.startswith("_")}


def main():
    data_dir = sys.argv[1]
    lang = sys.argv[sys.argv.index("--lang") + 1] if "--lang" in sys.argv else "en"
    api = Api(AppConfig.for_data_dir(data_dir, language=lang))
    if "--demo" in sys.argv:
        seed_demo(api)
    if "--admins" in sys.argv:                           # liste d'administrateurs qui n'inclut pas l'utilisateur courant
        import os
        previous = os.environ.get("TEAMTASK_ADMIN")
        os.environ["TEAMTASK_ADMIN"] = "1"
        api.schema_apply(api.get_ui_schema()["revision"], [{"op": "set_settings", "settings": {"admins": sys.argv[sys.argv.index("--admins") + 1].split(",")}}])
        os.environ.pop("TEAMTASK_ADMIN")
        if previous is not None:
            os.environ["TEAMTASK_ADMIN"] = previous
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            method, args = body["method"], body.get("args", [])
            try:
                if method not in PUBLIC:
                    raise AttributeError(method)
                with lock:
                    result = {"ok": True, "result": getattr(api, method)(*args)}
            except Exception as e:                      # comme pywebview : l'exception remonte avec son message
                result = {"ok": False, "error": str(e), "type": type(e).__name__}
            payload = json.dumps(result).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    print(f"PORT {server.server_address[1]}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
