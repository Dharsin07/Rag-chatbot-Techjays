import os
import logging
import traceback
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django.core.files.storage import default_storage
from django.conf import settings

from .models import KnowledgeFile, LLMSettings
from .embeddings_factory import get_embeddings_for_user
from .embedding_backends import get_embeddings_for_backend
from .rag_store import get_vectorstore_for_backend
from .document_processor import DocumentProcessor

logger = logging.getLogger(__name__)

MAX_BYTES = 50 * 1024 * 1024
ALLOWED_EXT = {".pdf", ".txt", ".md"}


def load_file_to_docs(file_path: str, original_name: str):
    """
    Load a file and return a list of LangChain Document objects.
    """
    from langchain_core.documents import Document
    
    try:
        processor = DocumentProcessor()
        chunks, error = processor.process_file(file_path, original_name, user_id=0)
        
        if error:
            logger.warning(f"Failed to process {original_name}: {error}")
            return []
        return chunks
    except Exception as e:
        logger.warning(f"Error loading file {original_name}: {e}")
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            if content:
                return [Document(
                    page_content=content,
                    metadata={"source": original_name, "page": 0}
                )]
        except Exception as e2:
            logger.warning(f"Fallback loading failed: {e2}")
        return []


@login_required
@require_POST
def upload_and_ingest(request):
    """
    Upload and process documents for RAG.
    
    Returns JSON with:
    - ok: True if all files processed successfully
    - files: List of processed files with chunk counts
    - error: Error message if processing failed
    """
    try:
        files = request.FILES.getlist("files")
        if not files:
            return JsonResponse({"error": "No files uploaded"}, status=400)

        # Validate all files before processing
        for f in files:
            if f.size > MAX_BYTES:
                return JsonResponse(
                    {"error": f"{f.name} exceeds 50MB limit"},
                    status=400
                )
            ext = os.path.splitext(f.name.lower())[1]
            if ext not in ALLOWED_EXT:
                return JsonResponse(
                    {"error": f"{f.name}: unsupported type {ext}"},
                    status=400
                )

        cfg, _ = LLMSettings.objects.get_or_create(user=request.user)
        embedding_backend = getattr(cfg, 'embedding_backend', 'huggingface')

        embeddings = get_embeddings_for_backend(request.user, embedding_backend)
        vs = get_vectorstore_for_backend(request.user.id, embedding_backend, embeddings)
        
        # Use enhanced document processor
        processor = DocumentProcessor(
            chunk_size=1000,
            chunk_overlap=150,
            min_chunk_size=50,
        )

        ingested = []
        errors = []
        
        for f in files:
            try:
                # Save file
                saved_path = default_storage.save(
                    f"uploads/{request.user.id}/{f.name}",
                    f
                )
                abs_path = default_storage.path(saved_path)

                # Process document with enhanced processor
                chunks, error = processor.process_file(
                    abs_path,
                    f.name,
                    request.user.id
                )
                
                if error:
                    logger.warning(f"Failed to process {f.name}: {error}")
                    errors.append({"file": f.name, "error": error})
                    continue
                
                if not chunks:
                    logger.warning(f"No chunks from {f.name}")
                    errors.append({"file": f.name, "error": "No readable content"})
                    continue
                
                # Validate chunks
                is_valid, validation_error = processor.validate_chunks(chunks)
                if not is_valid:
                    logger.warning(f"Validation failed for {f.name}: {validation_error}")
                    errors.append({"file": f.name, "error": validation_error})
                    continue
                
                # Add to vector store
                vs.add_documents(chunks)
                
                # Create database record
                # Note: chunks_count and is_processing are not yet in DB schema
                KnowledgeFile.objects.create(
                    user=request.user,
                    file=saved_path,
                    original_name=f.name,
                    size_bytes=f.size,
                    backend=embedding_backend,
                )
                
                logger.info(
                    f"Successfully ingested {f.name}: "
                    f"{len(chunks)} chunks"
                )
                
                ingested.append({
                    "name": f.name,
                    "chunks": len(chunks),
                    "size_bytes": f.size,
                })
                
            except Exception as e:
                logger.exception(f"Error processing file {f.name}")
                errors.append({
                    "file": f.name,
                    "error": f"Server error: {str(e)}"
                })

        # Return results
        response = {
            "ok": len(errors) == 0,
            "files": ingested,
        }
        
        if errors:
            response["errors"] = errors
            response["partial"] = len(ingested) > 0
        
        status_code = 200 if ingested else 400
        return JsonResponse(response, status=status_code)

    except Exception as e:
        logger.exception("Error in upload_and_ingest")
        payload = {"error": "Server error while processing files"}
        if getattr(settings, "DEBUG", False):
            payload["detail"] = str(e)
            payload["trace"] = traceback.format_exc()
        return JsonResponse(payload, status=500)
