# nginx for compose.yaml: the stable branch with a fixed patch release (audit 2026-10-09, BT1; raised here by hand,
# BETRIEB.md "Images anheben") plus openssl, which nginx/self-signed.sh needs for a name that has no certificate yet.
# Built into the image, not installed at run time (audit 2026-10-10, B7): the container stays as built and starts
# without the network. maintenance.sh rebuilds it each week on the newest base image (build --pull).
# The static files are not in this image (2026-12-05): restart.sh publishes them from the app image into
# ~/askurious-env/static, which nginx mounts at /srv/assets, and switches with a reload. A deploy that only changed CSS
# or JavaScript therefore leaves this image as it was, and nginx is not created anew (a gap of a few seconds for
# everyone, which the maintenance page cannot cover: it comes from nginx itself).
FROM nginx:1.30.7-alpine@sha256:caf4e1e032a20f9c3c5e28fc7f25ffd768ad8677b4975c54193075997b3a97e3
RUN apk add --no-cache openssl

# the maintenance page (nginx/locations/wartung.conf)
COPY deploy/docker/nginx-image/wartung /srv/wartung
