from supabase import create_client
import os
from typing import List
from pathlib import Path


class SupabaseJEE:
    def __init__(self):
        url = os.getenv("SUPABASE_URL")
        key = os.getenv("SUPABASE_SERVICE_KEY")
        if not url or not key:
            raise ValueError("❌ SUPABASE_URL or SUPABASE_SERVICE_KEY missing in .env!")
        self.client = create_client(url, key)
        self.bucket = "jee-crops"

    def upload_crop(self, image_path: str, filename: str) -> str:
        with open(image_path, "rb") as f:
            self.client.storage.from_(self.bucket).upload(
                filename, f, {"content-type": "image/png"}
            )
        return self.client.storage.from_(self.bucket).get_public_url(filename)

    def save_questions(self, questions: List) -> int:
        if not questions:
            return 0

        data_list = []
        for q in questions:
            # Upload crop image to Supabase Storage
            img_url = q.question_image_url
            if img_url and Path(img_url).exists():
                try:
                    filename = Path(img_url).name
                    img_url = self.upload_crop(img_url, filename)
                    print(f"☁️ Uploaded: {filename}")
                except Exception as e:
                    print(f"⚠️ Upload failed ({Path(img_url).name}): {e}")
                    img_url = None

            data_list.append({
                "exam_id": q.exam_id,
                "subject_id": q.subject_id,
                "chapter_id": q.chapter_id,
                "question_text": q.question_text,
                "question_image_url": img_url,
                "source_type": "PYQ",    # ✅ FIXED
                "format_type": "MCQ",    # ✅ FIXED
                "difficulty_level": 3,
                "is_active": True
            })

        # Batch insert in chunks of 100
        saved = 0
        for i in range(0, len(data_list), 100):
            chunk = data_list[i:i+100]
            res = self.client.table("questions").insert(chunk).execute()
            saved += len(res.data)
            print(f"✅ Chunk {i//100 + 1}: {saved}/{len(data_list)} saved")

        return saved
