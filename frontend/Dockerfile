# ==========================================================
# OMNILIFE frontend — build with Node, serve static with nginx.
# nginx proxies /api and /health to the backend service, so the
# browser talks to a single same-origin host (no CORS needed).
# ==========================================================
FROM node:22-alpine AS build

WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm install
COPY . .
RUN npm run build

# ---- serve ----
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
