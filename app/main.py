from dotenv import load_dotenv
load_dotenv()  # MUST be first

from fastapi import FastAPI, UploadFile, File, Form
import tempfile, shutil, os
from pathlib import Path
from typing import Optional, List
from pydantic import BaseModel
from pdf_parser import JEEParser
from supabase_client import SupabaseJEE

class ParseResult(BaseModel):
    inserted_questions: int
    crop_count: int
    errors: List[str] = []

app = FastAPI(title="JEE PDF Parser")

@app.get("/")
def root():
    return {"status": "JEE Parser Ready! 🚀", "version": "1.0"}

@app.get("/questions/{exam_id}")
def get_questions(exam_id: str):
    supabase = SupabaseJEE()
    res = supabase.client.table("questions")\
        .select("id, question_text, question_image_url, format_type")\
        .eq("exam_id", exam_id)\
        .eq("is_active", True)\
        .limit(10).execute()
    return {"count": len(res.data), "questions": res.data}

@app.post("/parse-jee-pdf")
async def parse_pdf(
    file: UploadFile = File(...),
    exam_id: str = Form(...),
    subject_id: str = Form(...),
    chapter_id: Optional[str] = Form(None)
):
    pdf_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            shutil.copyfileobj(file.file, tmp)
            pdf_path = Path(tmp.name)
        
        parser = JEEParser()
        questions = parser.parse_pdf(str(pdf_path), exam_id, subject_id, chapter_id)
        
        print(f"✅ Parsed {len(questions)} JEE questions!")
        crop_count = sum(1 for q in questions if q.question_image_url)
        print(f"📸 Questions with images: {crop_count}")
        
        # Save to Supabase
        supabase = SupabaseJEE()
        saved = supabase.save_questions(questions)
        print(f"🗄️ Supabase: {saved} questions saved!")
        
        return ParseResult(
            inserted_questions=len(questions),
            crop_count=crop_count,
            errors=[]
        )
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback; traceback.print_exc()
        raise
    finally:
        if pdf_path and pdf_path.exists():
            try:
                pdf_path.unlink(missing_ok=True)
            except:
                pass

print("🚀 Server starting... Visit http://127.0.0.1:8000")
