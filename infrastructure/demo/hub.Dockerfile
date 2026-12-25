# Hub web per la demo locale (L13). Non e un'immagine di produzione: serve la build con `vite preview`, che inoltra /api
# all'API. Base fissata per digest, dipendenze dal lockfile senza script di installazione, utente non privilegiato.
FROM node:22.23.5-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json frontend/.npmrc ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY packages /src/packages
COPY frontend/index.html frontend/tsconfig.json frontend/vite.config.ts ./
COPY frontend/src ./src
RUN npx vite build
USER node
EXPOSE 8090
CMD ["node_modules/.bin/vite", "preview", "--configLoader", "runner", "--host", "0.0.0.0", "--port", "8090", "--strictPort"]
