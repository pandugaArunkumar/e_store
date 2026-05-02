from PIL import Image, UnidentifiedImageError
import os
from io import BytesIO

ALLOWED_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.avif', '.bmp'}
THUMBNAIL_SIZE = (300, 300)


def _ext_ok(filename):
    _, ext = os.path.splitext(filename.lower())
    return ext in ALLOWED_EXTENSIONS


def validate_and_save_image(file_storage, upload_folder, filename):
    """Validate uploaded image and save original + thumbnail.

    - file_storage: Werkzeug FileStorage
    - upload_folder: absolute path to folder where images are stored
    - filename: desired filename to save (should be secure_filename)

    Returns (saved_filename, thumbnail_filename) on success, or (None, None) on failure.
    """
    try:
        if not _ext_ok(filename):
            return (None, None)

        # Ensure upload folder exists
        os.makedirs(upload_folder, exist_ok=True)

        # Read into Pillow image to validate
        file_storage.stream.seek(0)
        img = Image.open(file_storage.stream)
        img.verify()  # verify does not load full image but checks integrity

        # Re-open to perform operations (verify() leaves file unusable)
        file_storage.stream.seek(0)
        img = Image.open(file_storage.stream).convert('RGB')

        # Normalize saved main image to JPEG regardless of uploaded extension
        name, _ = os.path.splitext(filename)
        saved_name = f"{name}.jpg"
        save_path = os.path.join(upload_folder, saved_name)
        img.save(save_path, format='JPEG', quality=90)

        # Create thumbnail and save into a generated/ subfolder
        generated_dir = os.path.join(upload_folder, 'generated')
        os.makedirs(generated_dir, exist_ok=True)

        thumb = img.copy()
        thumb.thumbnail(THUMBNAIL_SIZE)
        thumb_name = f"thumb_{name}.jpg"
        thumb_path = os.path.join(generated_dir, thumb_name)
        thumb.save(thumb_path, format='JPEG', quality=85)
        # Return saved filename and thumbnail path relative to images folder
        return (saved_name, os.path.join('generated', thumb_name))
    except UnidentifiedImageError:
        return (None, None)
    except Exception:
        return (None, None)
