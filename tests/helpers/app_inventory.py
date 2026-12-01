"""What an app built by create_app holds, as JSON on stdout (tests/platform/test_participant_side.py; architecture
review 2026-11-29, E8): run in a process of its own, since modules and their listeners are global to a process.

    python -m tests.helpers.app_inventory <folder> [participant|interviewer]
"""
import json
import os
import sys


def inventory(app):
    from sqlalchemy.event import registry

    listeners = set()
    for key, collections in list(registry._key_to_collection.items()):
        identifier = key[1]
        for listen_ref in collections.values():
            fn = listen_ref()
            if fn is not None:
                listeners.add(f"{getattr(fn, '__module__', '?')}.{getattr(fn, '__qualname__', '?')} {identifier}")
    from app import background_jobs

    def names(functions):
        return sorted(f"{getattr(f, '__module__', '?')}.{getattr(f, '__qualname__', '?')}" for f in functions)

    return {
        "modules": sorted(m for m in sys.modules if m == "app" or m.startswith("app.")),
        "listeners": sorted(listeners),
        "jobs": sorted(getattr(background_jobs, "_KINDS", getattr(background_jobs, "KINDS", {}))),
        "globals": sorted(app.jinja_env.globals),
        "filters": sorted(app.jinja_env.filters),
        "tests": sorted(app.jinja_env.tests),
        "context": names(app.template_context_processors[None]),
        "before": names(app.before_request_funcs.get(None, [])),
        "after": names(app.after_request_funcs.get(None, [])),
        "teardown": names(app.teardown_request_funcs.get(None, [])),
        "errors": sorted(f"{code} {cls.__name__}" for code, handlers in app.error_handler_spec[None].items()
                         for cls in handlers),
        "rules": sorted([r.rule, r.endpoint, sorted(r.methods - {"HEAD", "OPTIONS"}), r.defaults or {},
                         r.strict_slashes, r.redirect_to if isinstance(r.redirect_to, str) else None]
                        for r in app.url_map.iter_rules()),
        "blueprints": sorted(app.blueprints),
        # the pages a browser with an interviewer link may ask (hosts.link_page)
        "link_pages": sorted(e for e, view in app.view_functions.items() if getattr(view, "link_page", False)),
    }


def main(folder, side=""):
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    from config import Config
    from app import create_app

    class InventoryConfig(Config):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{os.path.join(folder, 'inventory.db')}"
        UPLOAD_FOLDER = os.path.join(folder, "uploads")
        AI_PRICES_FILE = os.path.join(folder, "ai_prices.json")
        SECRET_KEY = "inventory-Q7wRt5zK9pL2mN8bV4cX6jH3gF1dS0aYx8Lp2Mn4"
        INSTANCE_OVERLAY = ""
        CONSTRUCTS_SOURCE = "off"
        TSA_URL = ""
        SIDE = side
        PARTICIPANT_BASE_URL = "https://ask.example.org" if side else ""
        PUBLIC_BASE_URL = "https://www.example.org" if side == "interviewer" else Config.PUBLIC_BASE_URL
        INTERVIEWER_BASE_URL = "https://interview.example.org" if side == "interviewer" else ""

    app = create_app(InventoryConfig)
    print(json.dumps(inventory(app)))


if __name__ == "__main__":
    main(*sys.argv[1:])
