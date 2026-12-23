"""
Phase 5: Enhanced Document Processing

Provides robust document processing with:
- Accurate text extraction from multiple formats
- Handling of edge cases (empty, corrupted, scanned documents)
- Optimal chunking strategies
- Metadata preservation (document name, page numbers)

Supported formats:
- PDF (with text extraction and fallback OCR detection)
- TXT (UTF-8 and other encodings)
- Markdown (MD)
"""

import os
import logging
from typing import List, Tuple, Optional
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

logger = logging.getLogger(__name__)

# Configuration
CHUNK_SIZE = 1000  # Optimal for semantic search with all-MiniLM-L6-v2
CHUNK_OVERLAP = 150  # 15% overlap for context continuity
MIN_CHUNK_SIZE = 50  # Minimum text to be worth indexing
MAX_CHUNK_SIZE = 2000  # Maximum to fit in embedding context


class DocumentProcessor:
    """
    Enhanced document processor with robust error handling and metadata preservation.
    """
    
    def __init__(
        self,
        chunk_size: int = CHUNK_SIZE,
        chunk_overlap: int = CHUNK_OVERLAP,
        min_chunk_size: int = MIN_CHUNK_SIZE,
    ):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.min_chunk_size = min_chunk_size
        
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n\n", "\n", ". ", " ", ""],
            length_function=len,
        )
    
    def process_file(
        self,
        file_path: str,
        original_name: str,
        user_id: int,
    ) -> Tuple[List[Document], Optional[str]]:
        """
        Process a file and return documents with metadata.
        
        Args:
            file_path: Path to file on disk
            original_name: Original filename as uploaded
            user_id: User ID for document isolation
        
        Returns:
            (documents_list, error_message)
            - documents_list: List of Document objects with metadata, or empty if error
            - error_message: Error message if processing failed, None if successful
        """
        try:
            # Validate file exists
            if not os.path.exists(file_path):
                return [], f"File not found: {file_path}"
            
            # Check file size (should be done in upload, but verify)
            file_size = os.path.getsize(file_path)
            if file_size == 0:
                return [], f"File is empty: {original_name}"
            
            if file_size > 100_000_000:  # 100 MB limit
                return [], f"File too large: {original_name} ({file_size} bytes)"
            
            # Determine format - check ACTUAL file extension, not just the original_name
            # This handles the case where actual file might differ from original_name
            file_ext = os.path.splitext(file_path.lower())[1]
            original_ext = os.path.splitext(original_name.lower())[1]
            
            # Try actual file extension first, then fall back to original_name
            ext_to_use = file_ext if file_ext else original_ext
            
            if ext_to_use == ".pdf":
                docs, error = self._load_pdf(file_path, original_name)
            elif ext_to_use in {".txt"}:
                docs, error = self._load_text(file_path, original_name)
            elif ext_to_use in {".md"}:
                docs, error = self._load_text(file_path, original_name)
            else:
                return [], f"Unsupported file format: {ext_to_use}"
            
            if error:
                return [], error
            
            if not docs:
                return [], f"No text extracted from {original_name}"
            
            # Check if document appears to be scanned (very short or no actual text)
            total_text = sum(len(doc.page_content) for doc in docs)
            if total_text < 100:
                logger.warning(
                    f"Document {original_name} has very little text ({total_text} chars). "
                    f"May be scanned image or corrupted."
                )
                return [], f"Document appears to be empty or scanned (no readable text)"
            
            # Add metadata to all docs BEFORE splitting
            for i, doc in enumerate(docs):
                # Preserve existing page info but add required metadata
                doc.metadata["source"] = original_name
                doc.metadata["document_name"] = original_name
                doc.metadata["user_id"] = user_id
                # Page number might already be set by loader
                if "page" not in doc.metadata:
                    doc.metadata["page"] = i  # Fallback to chunk number
                doc.metadata["chunk_index"] = i
            
            # Split into chunks (metadata will be inherited)
            chunks = self.splitter.split_documents(docs)
            
            # CRITICAL: Re-apply metadata to chunks (split_documents may lose or reset it)
            # Ensure all required fields are present
            for idx, chunk in enumerate(chunks):
                # Keep inherited metadata but ensure critical fields exist
                if "source" not in chunk.metadata:
                    chunk.metadata["source"] = original_name
                if "document_name" not in chunk.metadata:
                    chunk.metadata["document_name"] = original_name
                if "user_id" not in chunk.metadata:
                    chunk.metadata["user_id"] = user_id
                if "page" not in chunk.metadata:
                    chunk.metadata["page"] = 0
                chunk.metadata["chunk_index"] = idx
            
            if not chunks:
                return [], f"No chunks created from {original_name}"
            
            # Filter out very small chunks
            chunks = [c for c in chunks if len(c.page_content) >= self.min_chunk_size]
            
            if not chunks:
                return [], f"All chunks from {original_name} are too small"
            
            logger.info(
                f"Processed {original_name}: {len(docs)} pages → "
                f"{len(chunks)} chunks ({total_text} chars)"
            )
            
            return chunks, None
            
        except Exception as e:
            logger.exception(f"Error processing {original_name}")
            return [], f"Error processing document: {str(e)}"
    
    def _load_pdf(self, file_path: str, original_name: str) -> Tuple[List[Document], Optional[str]]:
        """
        Load PDF with error handling for corrupted files.
        """
        try:
            from langchain_community.document_loaders import PyPDFLoader
            
            # Try loading
            loader = PyPDFLoader(file_path)
            docs = loader.load()
            
            if not docs:
                # Empty PDF
                return [], f"PDF file appears to be empty: {original_name}"
            
            # Check for suspicious patterns (all pages blank or extremely short)
            avg_page_length = sum(len(d.page_content) for d in docs) / len(docs) if docs else 0
            if avg_page_length < 20:
                return [], f"PDF contains mostly blank pages or unreadable content: {original_name}"
            
            return docs, None
            
        except Exception as e:
            logger.warning(f"Failed to load PDF {original_name}: {e}")
            # Fallback: Try alternative loader or return error
            return [], f"Cannot read PDF (may be corrupted): {original_name}"
    
    def _load_text(self, file_path: str, original_name: str) -> Tuple[List[Document], Optional[str]]:
        """
        Load TXT or MD file with encoding detection.
        """
        try:
            # Try UTF-8 first
            encodings = ["utf-8", "utf-16", "latin-1", "cp1252"]
            
            content = None
            used_encoding = None
            
            for encoding in encodings:
                try:
                    with open(file_path, 'r', encoding=encoding) as f:
                        content = f.read()
                    used_encoding = encoding
                    break
                except (UnicodeDecodeError, LookupError):
                    continue
            
            if content is None:
                return [], f"Cannot read file with any supported encoding: {original_name}"
            
            if not content.strip():
                return [], f"File is empty or contains only whitespace: {original_name}"
            
            # Create single document (text files are typically not paginated)
            doc = Document(
                page_content=content,
                metadata={
                    "source": original_name,
                    "document_name": original_name,
                    "encoding": used_encoding,
                    "page": 0,  # Text files are typically single document
                }
            )
            
            return [doc], None
            
        except Exception as e:
            logger.warning(f"Failed to load text file {original_name}: {e}")
            return [], f"Cannot read file: {original_name}"
    
    def validate_chunks(
        self,
        chunks: List[Document],
        min_total_chars: int = 100,
    ) -> Tuple[bool, Optional[str]]:
        """
        Validate that chunks meet quality standards.
        
        Returns:
            (is_valid, error_message)
        """
        if not chunks:
            return False, "No chunks provided"
        
        total_chars = sum(len(c.page_content) for c in chunks)
        
        if total_chars < min_total_chars:
            return False, f"Total content too short ({total_chars} < {min_total_chars})"
        
        # Check that chunks have required metadata
        for i, chunk in enumerate(chunks):
            if "source" not in chunk.metadata:
                return False, f"Chunk {i} missing source metadata"
            if not chunk.page_content.strip():
                return False, f"Chunk {i} has empty content"
        
        return True, None
