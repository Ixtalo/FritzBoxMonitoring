# Deployment (Quick Setup)

Minimal step-by-step setup: **host cronjob** for data collection (`fbmon run`) + **Podman Quadlet** for the Streamlit web app.

Prerequisites: `git`, `python >= 3.11`, `poetry`, `podman`, `openssl` (optional: `moreutils` for `chronic`).

## 1. Install & Configure (Host)

```bash
git clone <repo-url> /opt/FritzBoxMonitoring && cd /opt/FritzBoxMonitoring
poetry install --only main
cp env.template .env
```

Edit `.env` and set at least `FB_ADDRESS`, `FB_USER`, and `FB_PASS`.

Export the FRITZ!Box TLS certificate and run one initial collection to verify:

```bash
echo -n | openssl s_client -connect fritz.box:443 -servername fritz.box \
  | sed -ne '/-BEGIN CERTIFICATE-/,/-END CERTIFICATE-/p' > fritz_box_certificate.pem
.venv/bin/fbmon run --force
```

## 2. Cronjob (Daily Collection)

Add via `crontab -e`:

```cron
10 12 * * * chronic /opt/FritzBoxMonitoring/.venv/bin/fbmon run
```

> `chronic` suppresses output unless the command fails (omit if `moreutils` is not installed). `.env` and relative paths are resolved against `/opt/FritzBoxMonitoring`.

## 3. Podman Quadlet (Web App)

Build the image:

```bash
podman build -t localhost/fritzboxmonitoring:latest -f /opt/FritzBoxMonitoring/Containerfile /opt/FritzBoxMonitoring
```

Create `~/.config/containers/systemd/fbmon-web.container` (rootless; for system-wide use `/etc/containers/systemd/fbmon-web.container` and drop `--user`):

```ini
[Unit]
Description=FritzBox Monitoring web app
After=network-online.target

[Container]
Image=localhost/fritzboxmonitoring:latest
ContainerName=fbmon-web
PublishPort=127.0.0.1:8501:8501
Volume=/opt/FritzBoxMonitoring/output:/data:ro
Tmpfs=/cache:rw,size=256m
# Uncomment when serving under a subpath (e.g. https://example.com/fbmon/):
# Environment=STREAMLIT_SERVER_BASE_URL_PATH=fbmon

[Service]
Restart=on-failure

[Install]
WantedBy=default.target
```

> On SELinux hosts (Fedora/RHEL), append `,z` to the volume (`:ro,z`).

Start the service and enable boot persistence for rootless Quadlets:

```bash
systemctl --user daemon-reload && systemctl --user start fbmon-web.service
loginctl enable-linger "$USER"
```

The web app is now reachable at `http://127.0.0.1:8501`.

## 4. Optional: Nginx Reverse Proxy (Subpath `/fbmon/`)

Uncomment `Environment=STREAMLIT_SERVER_BASE_URL_PATH=fbmon` in the Quadlet unit, reload (`systemctl --user daemon-reload && systemctl --user restart fbmon-web.service`), and add:

```nginx
location = /fbmon { return 301 $scheme://$http_host/fbmon/; }

location /fbmon/ {
    proxy_pass http://127.0.0.1:8501;
    proxy_http_version 1.1;
    proxy_set_header Host $http_host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_read_timeout 86400;
    proxy_buffering off;
}
```

## Update

```bash
cd /opt/FritzBoxMonitoring && git pull && poetry install --only main
podman build -t localhost/fritzboxmonitoring:latest -f Containerfile . && systemctl --user restart fbmon-web.service
```
