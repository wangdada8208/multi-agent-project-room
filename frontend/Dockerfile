FROM node:22-alpine AS deps
WORKDIR /app
COPY package*.json ./
RUN npm ci

FROM deps AS build
COPY . .
ARG VITE_XMTP_WORKER_ADDRESS
ARG VITE_XMTP_ENV=production
ARG VITE_GOOGLE_CLIENT_ID=""
ENV VITE_XMTP_WORKER_ADDRESS=$VITE_XMTP_WORKER_ADDRESS
ENV VITE_XMTP_ENV=$VITE_XMTP_ENV
ENV VITE_GOOGLE_CLIENT_ID=$VITE_GOOGLE_CLIENT_ID
RUN node scripts/validate-release-config.mjs && npm run build

FROM alpine:3.22
RUN apk add --no-cache nginx nginx-mod-http-brotli
COPY nginx.conf /etc/nginx/http.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
RUN mkdir -p /tmp/nginx-test-httpd \
    && cp /etc/nginx/nginx.conf /tmp/nginx-test.conf \
    && sed -i 's|/etc/nginx/http\.d/\*\.conf|/tmp/nginx-test-httpd/*.conf|' /tmp/nginx-test.conf \
    && cp /etc/nginx/http.d/default.conf /tmp/nginx-test-httpd/default.conf \
    && sed -i 's|http://backend:8000|http://127.0.0.1:8000|g; s|listen       80;|listen       8080;|; /listen  \[::\]:80;/d' /tmp/nginx-test-httpd/default.conf \
    && nginx -t -c /tmp/nginx-test.conf \
    && rm -rf /tmp/nginx-test.conf /tmp/nginx-test-httpd
EXPOSE 80
STOPSIGNAL SIGQUIT
CMD ["nginx", "-g", "daemon off;"]
