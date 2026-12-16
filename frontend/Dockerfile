# ═══════════════════════════════════════════════════════════════════
#  Frontend image — build with Node, serve with nginx.
#
#  The runtime stage contains no Node, no npm and no source: a static
#  bundle behind a web server. Nothing in the final image can execute
#  JavaScript server-side, because nothing needs to.
# ═══════════════════════════════════════════════════════════════════

# ── Stage 1: build ─────────────────────────────────────────────────
FROM node:20-alpine AS builder

WORKDIR /app

# Vite inlines VITE_* at BUILD time, so the API URL is a build argument
# rather than runtime configuration. Changing it needs a rebuild — the
# trade for a bundle with no runtime config fetch on first paint.
ARG VITE_API_BASE_URL=http://localhost:8000
ARG VITE_APP_NAME="AML Transaction Monitoring Copilot"
ARG VITE_APP_SHORT_NAME="AML Copilot"
ARG VITE_ORG_NAME="Demo Commercial Bank"
ARG VITE_BRAND_PRIMARY="#4338CA"
ARG VITE_CURRENCY_CODE=BDT
ARG VITE_CURRENCY_SYMBOL=৳
ARG VITE_AUTHOR_GITHUB_URL=https://github.com/shown440
ARG VITE_AUTHOR_LINKEDIN_URL=https://www.linkedin.com/in/shown440/

ENV VITE_API_BASE_URL=$VITE_API_BASE_URL \
    VITE_APP_NAME=$VITE_APP_NAME \
    VITE_APP_SHORT_NAME=$VITE_APP_SHORT_NAME \
    VITE_ORG_NAME=$VITE_ORG_NAME \
    VITE_BRAND_PRIMARY=$VITE_BRAND_PRIMARY \
    VITE_CURRENCY_CODE=$VITE_CURRENCY_CODE \
    VITE_CURRENCY_SYMBOL=$VITE_CURRENCY_SYMBOL \
    VITE_AUTHOR_GITHUB_URL=$VITE_AUTHOR_GITHUB_URL \
    VITE_AUTHOR_LINKEDIN_URL=$VITE_AUTHOR_LINKEDIN_URL

# Lockfile first, so the dependency layer caches independently of source.
COPY package.json package-lock.json* ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund

COPY . .

# `npm run build` runs tsc before vite, so a type error fails the image
# build rather than shipping.
RUN npm run build


# ── Stage 2: serve ─────────────────────────────────────────────────
FROM nginx:1.27-alpine AS runtime

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html

# Port 8080, not 80, so the server can run unprivileged: binding below
# 1024 needs root, and this process has no reason to have it.
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD wget --quiet --tries=1 --spider http://localhost:8080/healthz || exit 1

CMD ["nginx", "-g", "daemon off;"]
