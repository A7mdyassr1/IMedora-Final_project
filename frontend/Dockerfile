# IMedora web app. Build context: this folder (docker-compose.yml, service `frontend`):
#     docker build -t imedora-frontend frontend
#
# Stage 1 builds the static files; stage 2 serves them with nginx as a non-root user. No setting or secret is built
# in: VITE_API_BASE_URL stays empty, so the app calls /api on its own address and nginx.conf forwards it.
#
# STATUS: written without a Docker engine on the authoring machine - not yet built or run (docs/deployment/README.md).
FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY . .
RUN npm run build

# uid 101, writes only to /tmp: works with the read-only root file system set in compose.
FROM nginxinc/nginx-unprivileged:stable-alpine AS runtime
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:3000/index.html"]
