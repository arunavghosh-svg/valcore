FROM node:22-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM node:22-alpine AS build
WORKDIR /app
# Rewrites are resolved at build time: point /api at the backend service.
ARG VALCORE_API_URL=http://backend:8000
ENV VALCORE_API_URL=$VALCORE_API_URL NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:22-alpine AS run
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
RUN addgroup -S valcore && adduser -S valcore -G valcore
COPY --from=build --chown=valcore:valcore /app/.next/standalone ./
COPY --from=build --chown=valcore:valcore /app/.next/static ./.next/static
USER valcore
EXPOSE 3000
CMD ["node", "server.js"]
