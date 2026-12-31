from fastapi import APIRouter, Depends
from core.dependencies import get_current_user
from models.orm import User
from models.schemas import ChatMessage, ChatResponse
from services.rag_service import ask_rag

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/", response_model=ChatResponse)
def chat(
    body: ChatMessage,
    _: User = Depends(get_current_user),
):
    """POST /chat — RAG over mitigation playbook, carrier contracts, notification templates."""
    return ask_rag(body.question, body.document)
