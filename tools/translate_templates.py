"""Translate every template of the app into a folder, at the build of the image (deploy/docker/Dockerfile):
python tools/translate_templates.py <folder>. The web processes read the files instead of translating each template
at its first use (app/template_cache.py). The app needs a database to start; this one is thrown away, and nothing
of it reaches the image."""
import os
import sys
import tempfile

sys.path.insert(0, os.environ.get("APP_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main(argv):
    from app import create_app, template_cache
    from app.extensions import db
    from config import Config

    target = argv[1]
    with tempfile.TemporaryDirectory() as scratch:

        class BuildConfig(Config):
            SQLALCHEMY_DATABASE_URI = "sqlite:///" + os.path.join(scratch, "build.db")
            UPLOAD_FOLDER = os.path.join(scratch, "uploads")
            TEMPLATE_CACHE = ""  # translate anew, never from an older folder
            CONSTRUCTS_SOURCE = "off"
            LIFECYCLE_IN_REQUEST = False

        app = create_app(BuildConfig)
        done, failed = template_cache.compile_all(app, target)
        with app.app_context():
            db.engine.dispose()
    for line in failed:
        print("not translated:", line, file=sys.stderr)
    print(f"{done} templates translated into {target}")
    return 0 if done and not failed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
