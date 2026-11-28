FROM node:24-bookworm-slim
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY app/ app/
COPY tsconfig.json postcss.config.mjs ./
RUN npm run build
CMD ["npm", "run", "start"]
