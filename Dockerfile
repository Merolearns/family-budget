FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV FAMILY_BUDGET_DB=/data/family_budget.db
RUN mkdir -p /data

EXPOSE 5005

CMD ["gunicorn", "app:create_app()", "--bind", "0.0.0.0:5005", "--workers", "1", "--threads", "4", "--timeout", "120"]
