FROM python:3.11-slim

ENV ECHOGROUP_ENV=production \
    PYTHONUNBUFFERED=1

RUN useradd --system --home /var/lib/echogroup --shell /usr/sbin/nologin echogroup \
    && mkdir -p /opt/echogroup/app /var/lib/echogroup /var/log/echogroup /etc/echogroup \
    && chown -R echogroup:echogroup /var/lib/echogroup /var/log/echogroup /etc/echogroup

WORKDIR /opt/echogroup/app
COPY . .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir .

USER echogroup
CMD ["echogroup", "run"]
