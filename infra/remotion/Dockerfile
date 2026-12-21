FROM avs-development:cp2
USER root
WORKDIR /opt/remotion
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund && npm cache clean --force && ln -s "$(find /ms-playwright/chromium_headless_shell-* -type f -name 'chrome-headless-shell' -print -quit)" /opt/remotion/chrome && test -x /opt/remotion/chrome
COPY index.jsx ./
ENV REMOTION_DISABLE_TELEMETRY=1
USER 65534:65534
