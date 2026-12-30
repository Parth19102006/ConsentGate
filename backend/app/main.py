from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel


class Health(BaseModel):
    status: Literal["ok"] = "ok"


app = FastAPI(title="ConsentGate", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/api/health")
def health() -> Health:
    """Process liveness only."""
    return Health()
