FROM python:3.11-slim

WORKDIR /app
# torch solo CPU: ~200 MB en vez de ~2 GB con CUDA
RUN pip install --no-cache-dir torch==2.13.0 --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# el modelo (~2,7 GB) va dentro de la imagen: arranque sin internet y sin descargas
RUN python -c "from transformers import pipeline; pipeline('token-classification', model='openai/privacy-filter')"
ENV HF_HUB_OFFLINE=1

COPY app.py pii_es.py ./
COPY static ./static

EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
