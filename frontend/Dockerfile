# Local development Vite container (used by docker-compose.yml `web` service).
# Production builds use the root multi-stage Dockerfile instead.
FROM node:22-alpine

WORKDIR /app

COPY package*.json ./
RUN npm ci

COPY . .

EXPOSE 5173

CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--port", "5173"]
