import io
import os
import shutil
import uuid
from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session
from app.models.attachment import Attachment

try:
    from PIL import Image, ImageOps
except ImportError:
    Image = None
    ImageOps = None

UPLOAD_DIR = "/app/uploads"

# Ensure directory exists on startup
os.makedirs(UPLOAD_DIR, exist_ok=True)

ALLOWED_ATTACHMENT_TAGS = {
    "analysis", "entry", "management", "sl", "tp", "exit", "post_trade", "other"
}


def normalize_tag(tag: str | None) -> str | None:
    if not tag or not tag.strip():
        return None
    clean = tag.strip().lower().replace("-", "_").replace(" ", "_")
    if clean not in ALLOWED_ATTACHMENT_TAGS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid attachment tag '{tag}'. Allowed: {', '.join(sorted(ALLOWED_ATTACHMENT_TAGS))}",
        )
    return clean


def save_attachment(
    db: Session,
    file: UploadFile,
    user_id: int,
    owner_type: str,
    owner_id: int,
    tag: str | None = None,
    caption: str | None = None,
) -> Attachment:
    clean_tag = normalize_tag(tag) if owner_type == "trade" else None
    clean_caption = caption.strip() if caption and caption.strip() else None

    ext = os.path.splitext(file.filename or "")[1]
    content_type = file.content_type

    if owner_type == "avatar" and Image is not None:
        unique_filename = f"{uuid.uuid4().hex}.webp"
        file_path = os.path.join(UPLOAD_DIR, unique_filename)
        try:
            raw_bytes = file.file.read()
            with Image.open(io.BytesIO(raw_bytes)) as img:
                img = ImageOps.exif_transpose(img).convert("RGBA")
                img = ImageOps.fit(img, (256, 256), method=Image.Resampling.LANCZOS)
                img.save(file_path, format="WEBP", quality=82, method=4)
            content_type = "image/webp"
        except Exception:
            # Fallback to raw save if file is non-standard image format
            unique_filename = f"{uuid.uuid4().hex}{ext}"
            file_path = os.path.join(UPLOAD_DIR, unique_filename)
            with open(file_path, "wb") as buffer:
                buffer.write(raw_bytes)
    else:
        unique_filename = f"{uuid.uuid4().hex}{ext}"
        file_path = os.path.join(UPLOAD_DIR, unique_filename)
        try:
            with open(file_path, "wb") as buffer:
                shutil.copyfileobj(file.file, buffer)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Could not save file to disk: {e}")

    db_attachment = Attachment(
        user_id=user_id,
        owner_type=owner_type,
        owner_id=owner_id,
        path=unique_filename,
        mime=content_type,
        size=os.path.getsize(file_path),
        tag=clean_tag,
        caption=clean_caption,
    )

    db.add(db_attachment)
    db.commit()
    db.refresh(db_attachment)

    return db_attachment


def update_attachment(db: Session, attachment: Attachment, tag: str | None, caption: str | None) -> Attachment:
    if tag is not None:
        attachment.tag = normalize_tag(tag)
    if caption is not None:
        attachment.caption = caption.strip() or None
    db.commit()
    db.refresh(attachment)
    return attachment


def delete_attachment(db: Session, attachment: Attachment):
    # Remove physical file
    file_path = os.path.join(UPLOAD_DIR, attachment.path)
    if os.path.exists(file_path):
        os.remove(file_path)

    # Remove DB record
    db.delete(attachment)
    db.commit()


def delete_all_for_owner(db: Session, owner_type: str, owner_id: int):
    """Deletes all DB records and physical files for a specific owner."""
    attachments = db.query(Attachment).filter(
        Attachment.owner_type == owner_type,
        Attachment.owner_id == owner_id
    ).all()

    for att in attachments:
        file_path = os.path.join(UPLOAD_DIR, att.path)
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except Exception as e:
                print(f"Warning: Could not delete file {file_path}: {e}")
        db.delete(att)
