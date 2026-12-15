# Build stage
FROM node:26-alpine AS builder

WORKDIR /app

COPY package*.json ./
RUN npm ci

COPY . .
# Every build injects *_PLACEHOLDER tokens for the ENV_SCHEMA keys (vite.config.ts)
RUN npm run build

# Production stage
FROM nginx:1.30-alpine

COPY --from=builder /app/dist /usr/share/nginx/html
COPY _docker/nginx.conf /etc/nginx/conf.d/default.conf

# Replaces the placeholders with the container's environment at start (one image, two menu
# entries: each container gets its own values)
COPY _docker/docker-entrypoint.sh /docker-entrypoint.sh
COPY env.d.ts /app/env.d.ts
RUN chmod +x /docker-entrypoint.sh

EXPOSE 80

ENTRYPOINT ["/docker-entrypoint.sh"]
CMD ["nginx", "-g", "daemon off;"]
