# Studio — React 19 + MapLibre SPA, inlined to a single index.html by Vite.
# The browser talks only to the gateway via the same-origin /api proxy below.
FROM docker.io/oven/bun:1-alpine AS builder
WORKDIR /app
COPY package.json bun.lock ./
RUN --mount=type=cache,target=/root/.bun/install/cache bun install --frozen-lockfile
COPY . .
RUN bun run build

FROM docker.io/library/nginx:1.27-alpine
COPY --from=builder /app/dist /usr/share/nginx/html

# Shared security headers included in every location block that sets add_header
# (nginx drops inherited add_header directives whenever a location defines one).
RUN mkdir -p /etc/nginx/snippets && cat <<'EOF' > /etc/nginx/snippets/security-headers.conf
add_header X-Content-Type-Options "nosniff" always;
add_header X-Frame-Options "DENY" always;
add_header Referrer-Policy "no-referrer" always;
add_header Content-Security-Policy "default-src 'self'; script-src 'self' 'unsafe-inline' blob:; worker-src blob:; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' data: ws: wss:; media-src 'self' blob:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'" always;
EOF

# Same-origin /api proxy: Studio builds API_BASE = "" so every call is /api/v1/*.
# gzip excludes text/event-stream so SSE frames flush immediately.
# /health is exposed for smoke tests; hash routing needs no server-side fallback.
RUN cat <<'EOF' > /etc/nginx/conf.d/default.conf
map $http_upgrade $connection_upgrade {
  default upgrade;
  ''      "";
}

server {
  listen 80;
  root /usr/share/nginx/html;
  index index.html;
  client_max_body_size 500m;

  gzip on;
  gzip_vary on;
  gzip_min_length 1024;
  gzip_types text/plain text/css text/javascript application/javascript application/json application/xml image/svg+xml application/wasm;

  include /etc/nginx/snippets/security-headers.conf;

  location /api/ {
    proxy_pass http://gateway:8000;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection $connection_upgrade;
    proxy_buffering off;
    proxy_cache off;
    proxy_read_timeout 3600s;
    proxy_send_timeout 3600s;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    include /etc/nginx/snippets/security-headers.conf;
    add_header X-Accel-Buffering "no" always;
  }

  location /health {
    proxy_pass http://gateway:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    include /etc/nginx/snippets/security-headers.conf;
  }

  location /assets/ {
    try_files $uri =404;
    include /etc/nginx/snippets/security-headers.conf;
    add_header Cache-Control "public, max-age=31536000, immutable" always;
  }

  location / {
    try_files $uri $uri/ /index.html;
    include /etc/nginx/snippets/security-headers.conf;
    add_header Cache-Control "no-cache" always;
  }
}
EOF

EXPOSE 80
