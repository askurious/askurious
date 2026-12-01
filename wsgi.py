"""Entry point of a server: gunicorn in the Docker containers loads wsgi:application (deploy/docker), and so does
any other WSGI server that runs the app without Docker."""
from app import create_app

application = create_app(server=True)  # a server: PUBLIC_BASE_URL must be in its .env (CFG-01)
