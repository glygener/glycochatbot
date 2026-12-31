FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.31-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template

# Fills in NGINX_LOCAL_RESOLVERS (Docker's DNS server) for the template.
ENV NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1
# The backend, as seen from this container.
ENV GLYGEN_CHATBOT_API_URL=http://backend:8000
# INTERFACE_TOKEN of .env; empty if the backend does not ask for one.
ENV INTERFACE_TOKEN=""
# Sites that may show the widget, besides this one (CSP frame-ancestors syntax).
ENV WIDGET_ALLOWED_SITES="https://glygen.org https://*.glygen.org http://localhost:*"

# Not root: nginx fills in its settings and keeps temporary files in folders of its own user.
# (Docker lets every user open port 80 inside a container.)
RUN sed -i -e '/^user /d' -e 's#^pid .*#pid /tmp/nginx.pid;#' /etc/nginx/nginx.conf \
    && chown -R nginx:nginx /etc/nginx/conf.d /var/cache/nginx
USER nginx

EXPOSE 80
