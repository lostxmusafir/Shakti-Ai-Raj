from typing import List, Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field

class CreateChatRequest(BaseModel):
    title: Optional[str] = Field(default="New Analysis", max_length=120)

class UpdateChatRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)

class ChatSessionResponse(BaseModel):
    id: str
    user_id: str
    unit_id: Optional[str] = None
    title: str
    created_at: datetime
    updated_at: datetime

class SendMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    file_ids: List[str] = Field(default_factory=list, max_length=10)
    ai_tier: Optional[str] = "low"  # "low" -> Mistral 3B, "pro" -> Zhipu GLM-4-Flash
    skip_rewrite: bool = False

class MessageResponse(BaseModel):
    id: str
    chat_id: str
    user_id: str
    role: str
    content: str
    attachments: List[str] = Field(default_factory=list)
    analysis_id: Optional[str] = None
    created_at: datetime
    metadata: Dict[str, Any] = Field(default_factory=dict)
