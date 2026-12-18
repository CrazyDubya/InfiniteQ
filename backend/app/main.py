"""
FastAPI application for InfiniteQ planning harness.
"""
import os
import logging
from contextlib import asynccontextmanager
from typing import Optional
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from dotenv import load_dotenv
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.api.rate_limit import limiter
from app.services.vultr_client import VultrClient
from app.services.model_registry import ModelRegistry
from app.services.session_manager import SessionManager
from app.services.question_engine import QuestionEngine
from app.services.plan_reducer import PlanReducer
from app.services.plan_synthesizer import PlanSynthesizer
from app.services.reflection_service import ReflectionService
from app.api.routes import router, init_routes

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Global services (populated by the lifespan handler on startup)
vultr_client: Optional[VultrClient] = None
model_registry: Optional[ModelRegistry] = None
session_manager: Optional[SessionManager] = None
question_engine: Optional[QuestionEngine] = None
plan_reducer: Optional[PlanReducer] = None
plan_synthesizer: Optional[PlanSynthesizer] = None
reflection_service: Optional[ReflectionService] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan manager.
    Initializes services on startup.
    """
    global vultr_client, model_registry, session_manager
    global question_engine, plan_reducer, plan_synthesizer, reflection_service

    logger.info("Starting InfiniteQ application...")

    try:
        # Initialize Vultr client
        api_key = os.environ.get("VULTR_INFERENCE_API_KEY")
        if not api_key:
            logger.error("VULTR_INFERENCE_API_KEY not set!")
            raise ValueError("VULTR_INFERENCE_API_KEY environment variable required")

        vultr_client = VultrClient(api_key=api_key)
        logger.info("Vultr client initialized")

        # Initialize model registry and discover models
        model_registry = ModelRegistry(vultr_client)
        models = model_registry.discover_models()
        logger.info(f"Discovered {len(models)} models")

        # Initialize services
        session_manager = SessionManager(vultr_client, model_registry)
        question_engine = QuestionEngine(vultr_client, model_registry)
        plan_reducer = PlanReducer(vultr_client, model_registry)
        plan_synthesizer = PlanSynthesizer(vultr_client, model_registry)
        reflection_service = ReflectionService(vultr_client, model_registry)
        logger.info("Reflection service initialized")

        # Initialize routes
        init_routes(
            session_manager=session_manager,
            question_engine=question_engine,
            plan_reducer=plan_reducer,
            plan_synthesizer=plan_synthesizer,
            reflection_service=reflection_service
        )

        logger.info("All services initialized successfully")

        yield

        logger.info("Shutting down InfiniteQ application...")

    except Exception as e:
        logger.error(f"Failed to initialize application: {e}", exc_info=True)
        raise


# Create FastAPI app
app = FastAPI(
    title="InfiniteQ Planning Harness",
    description="AI-powered project planning via multi-model interview",
    version="1.0.0",
    lifespan=lifespan
)

# Add rate limiter to app state and exception handler
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# CORS configuration - use environment variable for allowed origins
ALLOWED_ORIGINS = os.environ.get(
    "ALLOWED_ORIGINS",
    "http://localhost:3000,http://localhost:5173,http://127.0.0.1:3000,http://127.0.0.1:5173"
).split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in ALLOWED_ORIGINS],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
)

# Plans, bundles and exports are large JSON/Markdown bodies that compress well.
app.add_middleware(GZipMiddleware, minimum_size=1024)

# Include routes
app.include_router(router, prefix="/api/v1", tags=["planning"])


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "name": "InfiniteQ Planning Harness",
        "version": "1.0.0",
        "status": "running"
    }


@app.get("/health")
async def health():
    """
    Health check endpoint.

    ``model_discovery_error`` is reported so a bad API key shows up here
    instead of looking healthy while every inference call fails.
    """
    return {
        "status": "healthy" if model_registry and not model_registry.discovery_error else "degraded",
        "models_available": len(model_registry.get_all_models()) if model_registry else 0,
        "model_discovery_error": model_registry.discovery_error if model_registry else None
    }


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    debug_mode = os.environ.get("DEBUG", "false").lower() == "true"

    # SSL/HTTPS configuration
    ssl_keyfile = os.environ.get("SSL_KEYFILE")
    ssl_certfile = os.environ.get("SSL_CERTFILE")
    ssl_keyfile_password = os.environ.get("SSL_KEYFILE_PASSWORD")

    uvicorn_config = {
        "app": "app.main:app",
        "host": "0.0.0.0",
        "port": port,
        "reload": debug_mode,  # Only enable reload in debug mode
        "log_level": "debug" if debug_mode else "info",
    }

    # Add SSL configuration if certificates are provided
    if ssl_certfile and ssl_keyfile:
        uvicorn_config["ssl_keyfile"] = ssl_keyfile
        uvicorn_config["ssl_certfile"] = ssl_certfile
        if ssl_keyfile_password:
            uvicorn_config["ssl_keyfile_password"] = ssl_keyfile_password
        logger.info(f"Starting with HTTPS on port {port}")
    else:
        logger.info(f"Starting with HTTP on port {port} (no SSL certificates configured)")

    uvicorn.run(**uvicorn_config)
