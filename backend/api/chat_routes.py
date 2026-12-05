"""Conversational RAG endpoints powered by Adaption Labs primary inference."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from ai_models.adaption_model import AdaptionProviderError
from configuration.security import AuthenticatedUser, get_current_user, limiter
from configuration.settings import Settings, get_settings
from request_schemas.chat_schema import ChatRequest, ChatResponse
from services.conversation_service import ConversationService

router = APIRouter(tags=["Chat"])


@router.post("/chat", response_model=ChatResponse)
@limiter.limit("30/minute")
async def chat_with_memory(
    request: Request,
    body: ChatRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> ChatResponse:
    service = ConversationService(settings)
    try:
        return await service.handle_chat(user=user, request=body)
    except AdaptionProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
