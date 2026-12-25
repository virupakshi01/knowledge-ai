# syntax=docker/dockerfile:1
# Stage 1 builds the React app into static files; stage 2 serves them with nginx.

# ---------- stage 1: build ----------
FROM node:22-alpine AS build
WORKDIR /src
# Install packages first (cached until package-lock.json changes), then build.
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Never ship mock mode, whatever .env.local says (it's excluded by .dockerignore anyway).
ENV VITE_MOCK_API=false
RUN npm run build

# ---------- stage 2: serve ----------
# The "unprivileged" nginx image runs as a normal user and listens on 8080.
FROM nginxinc/nginx-unprivileged:1.29-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/dist /usr/share/nginx/html
EXPOSE 8080
