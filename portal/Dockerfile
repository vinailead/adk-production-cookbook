FROM node:22-slim AS builder
WORKDIR /workspace
COPY package.json ./
COPY schemas ./schemas
COPY catalog ./catalog
COPY cookbooks ./cookbooks
COPY scripts ./scripts
COPY portal/package.json ./portal/package.json
RUN npm --prefix portal install
COPY portal ./portal
RUN node scripts/validate-recipes.mjs && node scripts/build-content.mjs
RUN npm --prefix portal run build

FROM node:22-slim AS runtime
WORKDIR /app
ENV NODE_ENV=production \
    PORT=3000
COPY --from=builder /workspace/portal/package.json ./
COPY --from=builder /workspace/portal/node_modules ./node_modules
COPY --from=builder /workspace/portal/.next ./.next
COPY --from=builder /workspace/portal/next.config.mjs ./
EXPOSE 3000
CMD ["npm", "run", "start"]
