# HW1: Paper Trading

Piattaforma di trading basata su microservizi containerizzati.

## Prerequisiti
* **Docker** e **Docker Compose**

## Avvio

Crea il file `.env` dal template:
   ```bash
   cp .env.example .env     # è possibile modificare la password cambiando questo file
   ```

Avvia tutti i container (microservizi e database):
   ```bash
   docker compose up -d --build
   ```

## Endpoint (Swagger UI)
* **Users:** http://localhost:8001/docs
* **Market Data:** http://localhost:8002/docs
* **Portfolio:** http://localhost:8003/docs
* **Orders:** http://localhost:8004/docs

## Arresto

ferma i container mantenendo i dati:
```bash
docker compose down      
```

ferma i container e cancella i volumi:
```bash
docker compose down -v  
```