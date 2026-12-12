from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.integrations.mcp_server import handle_mcp_jsonrpc, verify_mcp_bearer

router = APIRouter(tags=["mcp"])


@router.post("/mcp")
async def mcp_endpoint(request: Request, db: Session = Depends(get_db)):
    if not verify_mcp_bearer(request.headers.get("authorization")):
        return JSONResponse(
            status_code=401,
            content={"error": "Invalid or missing Bearer token for AI HOT MCP Server"},
            headers={"WWW-Authenticate": 'Bearer realm="aihot-mcp"', "Cache-Control": "no-store"},
        )

    try:
        payload = await request.json()
    except Exception:
        return JSONResponse(
            status_code=400,
            content={"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}},
            headers={"Cache-Control": "no-store"},
        )

    status_code, body = handle_mcp_jsonrpc(db, payload)
    if body is None:
        return Response(status_code=status_code, headers={"Cache-Control": "no-store"})
    return JSONResponse(status_code=status_code, content=body, headers={"Cache-Control": "no-store"})


@router.get("/mcp")
def mcp_method_not_allowed_get():
    return Response(status_code=405, headers={"Allow": "POST", "Cache-Control": "no-store"})


@router.delete("/mcp")
def mcp_method_not_allowed_delete():
    return Response(status_code=405, headers={"Allow": "POST", "Cache-Control": "no-store"})
