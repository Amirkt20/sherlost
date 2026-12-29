FROM node:22-alpine AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.30-alpine
# Lets the image fill in the address of the container network's own name server.
ENV NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1 API_HOST=api:8000 VISITOR_RATE=40r/s TRUSTED_PROXY=127.0.0.1
RUN mkdir -p /var/cache/nginx/img && chown nginx:nginx /var/cache/nginx/img
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
