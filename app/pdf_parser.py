from email.mime import image

import re
from pathlib import Path
from typing import Dict, List, Optional  # ← ADD Optional HERE

import fitz
import torch
from PIL import Image
from transformers import AutoImageProcessor, AutoModelForObjectDetection

from models import QuestionCreate

# Global model (load once) - SAFE now
processor = AutoImageProcessor.from_pretrained("cmarkea/detr-layout-detection")
model = AutoModelForObjectDetection.from_pretrained("cmarkea/detr-layout-detection")


class JEEParser:
    def __init__(self):
        self.QUESTION_PAT = re.compile(r"^\s*(Q\.?\s*(\d+)|(\d+)\.?)", re.MULTILINE)
        self.OPTION_PAT = re.compile(r"^\s*(\(?[A-D]\)?)")

    def extract_page_data(self, pdf_path: str, page_idx: int) -> Dict:
        doc = fitz.open(pdf_path)
        page = doc[page_idx]

        pix = page.get_pixmap(dpi=300)
        page_image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

        blocks = page.get_text("dict")["blocks"]
        text_blocks = []
        for block in blocks:
            if "lines" in block:
                for line in block["lines"]:
                    bbox = line["bbox"]
                    text = "".join(span["text"] for span in line["spans"])
                    if text.strip():
                        text_blocks.append({"bbox": bbox, "text": text.strip()})

        # FIXED: Pass pdf_path + page_idx
        picture_boxes = self.detect_pictures(pdf_path, page_idx)

        return {
            "page_image": page_image,
            "text_blocks": text_blocks,
            "picture_boxes": picture_boxes,
            "page_height": pix.height,
        }

    def detect_pictures(self, pdf_path: str, page_idx: int) -> List[Dict]:
        """Use PyMuPDF native image detection - works on ALL PDFs"""
        doc = fitz.open(pdf_path)
        page = doc[page_idx]

        pictures = []

        # Method 1: Embedded raster images
        for img in page.get_images(full=True):
            xref = img[0]
            bbox = page.get_image_bbox(img)
            if bbox and bbox.width > 30 and bbox.height > 30:  # Filter tiny icons
                pictures.append(
                    {
                        "bbox": [bbox.x0, bbox.y0, bbox.x1, bbox.y1],
                        "confidence": 1.0,
                        "label": "Picture",
                    }
                )

        # Method 2: Drawing blocks (vector diagrams like JEE geometry)
        drawings = page.get_drawings()
        if drawings:
            # Group nearby drawings into one bbox
            all_x0 = [d["rect"].x0 for d in drawings]
            all_y0 = [d["rect"].y0 for d in drawings]
            all_x1 = [d["rect"].x1 for d in drawings]
            all_y1 = [d["rect"].y1 for d in drawings]

            if all_x0:
                pictures.append(
                    {
                        "bbox": [min(all_x0), min(all_y0), max(all_x1), max(all_y1)],
                        "confidence": 0.9,
                        "label": "Drawing",
                    }
                )

        print(f"📷 Detected {len(pictures)} picture regions (page {page_idx + 1})")
        return pictures

    def segment_questions(self, text_blocks: List[Dict]) -> List[Dict]:
        """JEE-specific question parsing"""
        questions = []
        current_q = None

        for block in sorted(text_blocks, key=lambda b: b["bbox"][1]):
            text = block["text"]

            # Question start
            q_match = self.QUESTION_PAT.search(text)
            if q_match:
                if current_q:
                    questions.append(current_q)
                q_num = q_match.group(2) or q_match.group(3) or "unknown"
                current_q = {
                    "q_num": q_num,
                    "stem": [text],
                    "options": {},
                    "text_blocks": [block],
                }
                continue

            # Options
            opt_match = self.OPTION_PAT.search(text)
            if current_q and opt_match:
                opt_label = opt_match.group(1).upper()
                current_q["options"][opt_label] = text
                current_q["text_blocks"].append(block)
                continue

            # Stem continuation
            if current_q:
                current_q["stem"].append(text)
                current_q["text_blocks"].append(block)

        if current_q:
            questions.append(current_q)
        return questions

    def associate_images(
        self, questions: List[Dict], picture_boxes: List[Dict], page_height: int
    ) -> List[Dict]:
        """Link images to questions + merge multiples"""
        for q in questions:
            # Question vertical range (+ margin)
            blocks = q["text_blocks"]
            y_min = min(b["bbox"][1] for b in blocks) - page_height * 0.05
            y_max = max(b["bbox"][3] for b in blocks) + page_height * 0.05

            # Find overlapping images
            q_images = [
                p
                for p in picture_boxes
                if y_min < p["bbox"][1] < y_max or y_min < p["bbox"][3] < y_max
            ]

            if q_images:
                # MERGE all images for this question
                bboxes = [p["bbox"] for p in q_images]
                merged_bbox = [
                    min(b[0] for b in bboxes),
                    min(b[1] for b in bboxes),
                    max(b[2] for b in bboxes),
                    max(b[3] for b in bboxes),
                ]
                q["merged_image_bbox"] = merged_bbox
                q["image_count"] = len(q_images)

        return questions

    def parse_pdf(
        self,
        pdf_path: str,
        exam_id: str,
        subject_id: str,
        chapter_id: Optional[str] = None,
        output_dir: Path = None,
    ) -> List[QuestionCreate]:
        """Full pipeline"""
        questions = []
        doc = fitz.open(pdf_path)

        for page_idx in range(len(doc)):
            page_data = self.extract_page_data(pdf_path, page_idx)

            # Segment
            page_questions = self.segment_questions(page_data["text_blocks"])

            # Associate images
            page_questions = self.associate_images(
                page_questions, page_data["picture_boxes"], page_data["page_height"]
            )

            # 🖼️ CROP IMAGES
            crops_dir = Path("crops") if output_dir is None else output_dir
            crops_dir.mkdir(exist_ok=True)

            for q in page_questions:
                if "merged_image_bbox" in q:
                    bbox = [int(coord) for coord in q["merged_image_bbox"]]
                    crop = page_data["page_image"].crop(bbox)
                    crop_filename = f"page{page_idx+1}_q{q['q_num']}.png"
                    crop_path = crops_dir / crop_filename
                    crop.save(crop_path)
                    q["question_image_url"] = str(crop_path)
                    print(f"✂️ Saved: {crop_filename}")

            # Convert to schema
            for q in page_questions:
                q_text = " ".join(q["stem"])

                question = QuestionCreate(
                    exam_id=exam_id,
                    subject_id=subject_id,
                    chapter_id=chapter_id,
                    question_text=q_text,
                    question_image_url=None,  # Will be set after cropping
                )

                if "merged_image_bbox" in q:
                    question.question_image_url = f"pending_crop_q{q['q_num']}"

                questions.append(question)

        return questions
