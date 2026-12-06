#!/usr/bin/env bash
set -Eeuo pipefail

cd /opt/pretix
old='pretix_checkout_assistant-0.1.4.dev0-py3-none-any.whl'
wheel='pretix_checkout_assistant-0.1.5.dev0-py3-none-any.whl'
release='0de72e8d4cbea463f01bf3a2c6b20b518f0919d1'
wheel_sha='a66123cc72ee8c8cc01b90a1dc855a0c92d6132c2bb5da96cb3d5a44bbb0fbd9'
wheel_dir='plugins/pretix-checkout-assistant-2026.9.3'
shop='https://ticket.spotstone.de/tempelnacht-20270130/'

test -f docker-compose.yml
test -f Dockerfile
test -f "$wheel_dir/$old"
grep -Fq "$wheel_dir/$old" Dockerfile || {
    echo 'Der Dockerfile bindet das bisherige Wheel über einen anderen Pfad ein. Installation abgebrochen.' >&2
    exit 1
}
compose=(docker compose -f docker-compose.yml)
container=$("${compose[@]}" ps -q pretix)
test -n "$container"
previous=$(docker inspect --format '{{.Image}}' "$container")
current=$("${compose[@]}" exec -T pretix python -c 'from importlib.metadata import version; print(version("pretix-checkout-assistant"))')
test "$current" = '0.1.4.dev0' || {
    printf 'Erwartet wurde 0.1.4.dev0, installiert ist %s. Installation abgebrochen.\n' "$current" >&2
    exit 1
}
image=$("${compose[@]}" config --format json | python3 -c '
import json, sys
config = json.load(sys.stdin)
service = config["services"]["pretix"]
assert service.get("build"), "Compose hat keinen Build für den Dienst pretix"
print(service.get("image") or config["name"] + "-pretix")
')
test "$(docker inspect --format '{{.Config.Image}}' "$container")" = "$image"
stamp=$(date -u +%Y%m%dT%H%M%SZ)
backup=$(mktemp -d "/opt/pretix/booking-layout-backup-${stamp}.XXXXXXXX")
rollback_image="pretix-booking-rollback:$stamp"
docker image tag "$previous" "$rollback_image"
cp -p Dockerfile "$backup/Dockerfile"
if [[ -f .dockerignore ]]; then cp -p .dockerignore "$backup/.dockerignore"; fi
printf 'Sicherung: %s\nVorheriges Image: %s\nCompose-Image: %s\n' "$backup" "$rollback_image" "$image"

curl --fail --silent --show-error --location --retry 2 \
    "https://raw.githubusercontent.com/ingofleckenstein/pretix-checkout-assistant/$release/releases/$wheel" \
    -o "$backup/$wheel"
printf '%s  %s\n' "$wheel_sha" "$backup/$wheel" | sha256sum --check
install -m 0644 "$backup/$wheel" "$wheel_dir/$wheel"

started=0
rollback() {
    rc=$?
    trap - EXIT
    if (( rc != 0 )); then
        set +e
        cp -p "$backup/Dockerfile" Dockerfile
        if [[ -f "$backup/.dockerignore" ]]; then cp -p "$backup/.dockerignore" .dockerignore; fi
        docker image tag "$rollback_image" "$image"
        if (( started )); then
            "${compose[@]}" up -d --no-deps --force-recreate --no-build --pull never --wait --wait-timeout 90 pretix
        fi
        printf 'Update fehlgeschlagen. Sicherung: %s\n' "$backup" >&2
    fi
    exit "$rc"
}
trap rollback EXIT

python3 - "$old" "$wheel" <<'PY'
from pathlib import Path
import sys

old, new = (arg.encode("ascii") for arg in sys.argv[1:])
for path in map(Path, ("Dockerfile", ".dockerignore")):
    if path.is_file():
        source = path.read_bytes()
        updated = source.replace(old, new)
        if updated != source:
            path.write_bytes(updated)
PY

"${compose[@]}" build pretix
docker run --rm --network none --entrypoint python "$image" -c \
    'from importlib.metadata import version; assert version("pretix-checkout-assistant") == "0.1.5.dev0"'
started=1
"${compose[@]}" up -d --no-deps --force-recreate --no-build --pull never --wait --wait-timeout 90 pretix

python3 - "$shop" "$wheel_dir/$wheel" <<'PY'
from html.parser import HTMLParser
import re
import sys
import time
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from zipfile import ZipFile

shop, wheel = sys.argv[1:]
asset_path = "pretix_checkout_assistant/static/pretix_checkout_assistant/"
with ZipFile(wheel) as package:
    wanted = {ext: package.read(f"{asset_path}booking.{ext}") for ext in ("js", "css")}


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = {}

    def handle_starttag(self, tag, attrs):
        location = dict(attrs).get({"script": "src", "link": "href"}.get(tag))
        if not location:
            return
        path = urlsplit(location).path
        match = re.search(r"/pretix_checkout_assistant/booking(?:\.[a-f0-9]+)?\.(js|css)$", path)
        if match:
            self.urls[match[1]] = urljoin(shop, location)


def fetch(url):
    request = Request(url, headers={"Cache-Control": "no-cache", "User-Agent": "Pretix release verification"})
    with urlopen(request, timeout=10) as response:
        return response.read()


for attempt in range(12):
    try:
        assets = Assets()
        assets.feed(fetch(f"{shop}?booking_release={time.time_ns()}").decode())
        for ext, expected in wanted.items():
            actual = fetch(assets.urls[ext])
            if actual != expected:
                raise RuntimeError(f"booking.{ext} entspricht nicht dem Wheel")
    except (OSError, KeyError, RuntimeError) as error:
        if attempt == 11:
            raise SystemExit(f"Live-Dateien konnten nicht bestätigt werden: {error}")
        time.sleep(3)
    else:
        print("Die öffentliche Tempelnacht-Seite liefert booking.js und booking.css aus 0.1.5.dev0.")
        break
PY

trap - EXIT
printf 'Update abgeschlossen. Vorheriges Image: %s\n' "$rollback_image"
