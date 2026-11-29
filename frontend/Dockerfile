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
RUN node scripts/validate-release-config.mjs && npm run build \
    && for file in dist/assets/*.wasm dist/assets/*.js dist/assets/*.css; do \
         gzip -9 -k "$file"; \
       done

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
