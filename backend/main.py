import logging
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from routes import agent, analytics, auth, generator, state
from services import app_database
from services.security import current_account


load_dotenv()

logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(_: FastAPI):
    app_database.init_db()
    if os.getenv("RENDER") and not app_database.using_postgres():
        logger.warning(
            "DATABASE_URL nao configurada: o SQLite do Render e temporario e "
            "contas e treinos serao perdidos a cada reinicio."
        )
    yield


app = FastAPI(
    lifespan=lifespan,
    title="FitSaaS API",
    version="2.0.0",
    description="Analytics de treino + integração com Hermes Agent.",
)

# Origens permitidas para chamadas cross-origin do frontend.
# Sobrescreva com a variável CORS_ORIGINS (lista separada por vírgula).
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGINS",
        (
            "http://localhost:5173,http://localhost:5174,"
            "http://127.0.0.1:5173,http://127.0.0.1:5174,"
            "https://fitsaas-frontend.onrender.com"
        ),
    ).split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=os.getenv(
        "CORS_ORIGIN_REGEX",
        r"https://fitsaas-frontend.*\.onrender\.com",
    ),
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api")
app.include_router(state.router, prefix="/api")

# Todas as demais rotas exigem sessao valida.
for router in (analytics.router, agent.router, generator.router):
    app.include_router(
        router, prefix="/api", dependencies=[Depends(current_account)]
    )


@app.get("/")
def health():
    return {
        "status": "ok",
        "service": "FitSaaS API",
        "version": "2.0.0",
    }
