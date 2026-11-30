# modules

Add-on modules (app/plugins.py) go up here as wheels with a deploy: `deploy/docker/deploy-docker.sh` builds
them from the checkouts named in `MODULES_SRC` and the Dockerfile installs every `*.whl` of this folder. In the
code the folder holds only this README.
A module names the interface version it was written for as `ASKURIOUS_API = 1` in its entry point module
(app/plugins.py, `API`).
