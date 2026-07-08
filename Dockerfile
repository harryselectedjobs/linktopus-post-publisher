FROM python:3.12-slim

RUN apt-get update && apt-get install -y cron tzdata && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

ENV CRON_TZ=Europe/London
RUN echo "0 10 * * * root /usr/local/bin/python3 /app/daily_post_publisher.py >> /var/log/publisher.log 2>&1" > /etc/cron.d/publisher
RUN chmod 0644 /etc/cron.d/publisher
RUN crontab /etc/cron.d/publisher

CMD ["cron", "-f", "-l", "2"]