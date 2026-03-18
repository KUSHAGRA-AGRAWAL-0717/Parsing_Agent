from pydantic import BaseModel
from typing import Optional, List
from uuid import UUID

class QuestionCreate(BaseModel):
    exam_id: str
    subject_id: str
    chapter_id: Optional[str] = None  # Fixed: default AFTER non-defaults
    difficulty_level: int = 3
    format_type: str = "mcq_single"
    question_text: str
    question_image_url: Optional[str] = None
    solution: Optional[str] = None

class QuestionOption(BaseModel):
    question_id: UUID
    option_label: str
    option_text: str
    is_correct: bool = False
    option_image_url: Optional[str] = None

class ParseResult(BaseModel):
    inserted_questions: int
    crop_count: int
    errors: List[str] = []  # Fixed syntax
