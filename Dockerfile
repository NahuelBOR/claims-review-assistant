FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
RUN useradd --create-home claims
COPY claims ./claims
COPY samples ./samples
USER claims
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "claims.app:app", "--host", "0.0.0.0", "--port", "8000"]
