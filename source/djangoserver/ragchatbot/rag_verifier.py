"""
Phase 5: Document-Based RAG Verification and Hallucination Prevention

This module implements strict document grounding verification to prevent hallucinations.
It ensures that LLM responses are always supported by retrieved document evidence.

Key functions:
- verify_answer_grounding(): Validates that answer is supported by context
- format_safe_response(): Returns fallback message if grounding fails
- validate_citations(): Ensures citations match retrieved evidence
"""

import re
import logging
from typing import Optional, List, Dict
from langchain_core.documents import Document

logger = logging.getLogger(__name__)

NOT_FOUND_MESSAGE = "The requested information was not found in the uploaded document."


def verify_answer_grounding(
    answer: str,
    context_docs: List[Document],
    question: str,
    min_context_length: int = 50,
    is_summary: bool = False,
) -> Dict[str, bool]:
    """
    Verify that answer is supported by retrieved document context.
    
    Args:
        answer: LLM generated answer
        context_docs: Retrieved documents
        question: Original user question
        min_context_length: Minimum retrieved context length to attempt answering
        is_summary: Allow paraphrasing/synthesis for document summary/overview queries
    
    Returns:
        Dict with:
        - has_context: Whether sufficient context was retrieved
        - answer_has_evidence: Whether answer appears grounded in context
        - is_grounded: Overall grounding verdict
    """
    result = {
        "has_context": False,
        "answer_has_evidence": False,
        "is_grounded": False,
        "context_length": 0,
        "reasoning": ""
    }
    
    # Check if we have context
    if not context_docs:
        result["reasoning"] = "No documents retrieved for question"
        return result
    
    # Calculate total context length
    context_text = " ".join([doc.page_content for doc in context_docs])
    result["context_length"] = len(context_text)
    result["has_context"] = len(context_text) > min_context_length
    
    if not result["has_context"]:
        result["reasoning"] = f"Insufficient context (< {min_context_length} chars)"
        return result

    # If the LLM explicitly states the info is not in the document, that is grounded refusal behavior
    answer_lower = (answer or "").lower()
    refusal_markers = (
        "not found in the uploaded document",
        "not mentioned in the",
        "not in the provided document",
        "not provided in the document",
        "does not contain",
        "do not contain",
        "no information about",
        "cannot find",
        "not specified in",
        "not stated in",
    )
    if any(m in answer_lower for m in refusal_markers):
        result["answer_has_evidence"] = True
        result["is_grounded"] = True
        result["reasoning"] = "Model appropriately declined to answer from missing context"
        return result

    # Include source filenames in grounding text so citations aren't flagged as hallucinated
    source_names = " ".join(
        str(doc.metadata.get("source", "")) for doc in context_docs
    )
    check_context = f"{context_text}\n{source_names}"

    result["answer_has_evidence"] = _check_evidence_presence(
        answer, check_context, question, is_summary=is_summary
    )
    
    if result["answer_has_evidence"]:
        result["reasoning"] = "Answer supported by retrieved context"
        result["is_grounded"] = True
    else:
        result["reasoning"] = "Answer not fully supported by context"
    
    return result


def _strip_markdown_and_citations(text: str) -> str:
    """Strip markdown markers, list numbering, and citation tags before verification."""
    cleaned = text or ""
    # Strip bracketed citations like [1] or [document.pdf, p. 1]
    cleaned = re.sub(r'\[[^\]]*\]', ' ', cleaned)
    # Strip markdown bold/italic/code/headings
    cleaned = re.sub(r'[`*_#]+', ' ', cleaned)
    # Strip page references like (p. 2), p.2, page 2
    cleaned = re.sub(r'\b(?:page|pages|pp?|p\.)\s*\d+(?:\s*[-–]\s*\d+)?\b', ' ', cleaned, flags=re.IGNORECASE)
    # Strip ordered list prefixes like "1. " or "2) " at start of line
    cleaned = re.sub(r'(?m)^\s*\d+[\.\)]\s+', '', cleaned)
    # Strip bullet symbols
    cleaned = re.sub(r'(?m)^\s*[-•]\s+', '', cleaned)
    return cleaned


def _check_evidence_presence(
    answer: str,
    context: str,
    question: str,
    min_tokens: int = 3,
    is_summary: bool = False,
) -> bool:
    """
    Check if answer contains evidence from context using:
    1. Key-term overlap (allowing paraphrasing/summarization)
    2. Factual numeric anchor check (years, multi-digit numbers, statistics)
    """
    cleaned_answer = _strip_markdown_and_citations(answer)
    context_lower = context.lower()
    # Normalized digits-only context for numeric checks (handles commas like 1,453 vs 1453)
    context_no_commas = context_lower.replace(",", "")
    
    phrases = _extract_key_phrases(cleaned_answer, min_length=4)
    if not phrases:
        return False

    # Filter out generic meta/filler words that aren't document facts
    filler = {
        "document", "documents", "uploaded", "provided", "context", "based", "according",
        "shows", "states", "mentions", "explains", "describes", "outlines", "covers",
        "contains", "includes", "summary", "overview", "main", "points", "topic",
        "section", "details", "information", "about", "this", "that", "these", "those",
        "with", "from", "into", "over", "under", "between", "through", "during", "after",
        "before", "also", "such", "more", "most", "some", "many", "several", "other",
        "both", "each", "their", "there", "they", "them", "were", "have", "been", "being",
        "which", "what", "when", "where", "while", "whose", "following", "key", "here",
    }
    content_phrases = [p for p in phrases if p not in filler] or phrases

    # Match exact substring OR shared 5-char stem (handles plural/tense/paraphrase)
    def _term_in_context(term: str) -> bool:
        if term in context_lower:
            return True
        if len(term) >= 6 and term[:5] in context_lower:
            return True
        return False

    matches = sum(1 for phrase in content_phrases if _term_in_context(phrase))
    coverage = matches / len(content_phrases) if content_phrases else 0.0

    # Check factual numbers (4-digit years and numbers >= 10, ignoring list/page markers)
    factual_numbers = _extract_factual_numbers(cleaned_answer)
    if factual_numbers:
        num_matches = sum(
            1 for n in factual_numbers
            if n in context_no_commas
        )
        num_coverage = num_matches / len(factual_numbers)
        if num_coverage < 0.8 and len(factual_numbers) >= 1:
            # Allow a single minor unmatched count (e.g. "3 main topics") if strong term overlap
            missing = [n for n in factual_numbers if n not in context_no_commas]
            has_unmatched_year = any(len(n) == 4 and n.isdigit() and 1000 <= int(n) <= 2100 for n in missing)
            if has_unmatched_year or num_coverage < 0.5:
                logger.warning(f"Grounding check failed on numbers: missing={missing}, coverage={coverage:.2f}")
                return False

    min_coverage = 0.20 if is_summary else 0.30
    if coverage >= min_coverage:
        return True

    logger.warning(f"Grounding check failed on coverage: {coverage:.2f} < {min_coverage:.2f} (matches={matches}/{len(content_phrases)})")
    return False


def _extract_factual_numbers(text: str) -> List[str]:
    """Extract factual numeric values (years, multi-digit numbers), excluding trivial list markers."""
    cleaned = text.replace(",", "")
    nums = re.findall(r'\b\d{2,}\b', cleaned)
    return list(set(nums))


def _extract_key_phrases(text: str, min_length: int = 4) -> List[str]:
    """Extract key phrases (words/phrases > min_length) from text."""
    # Simple extraction: split by common delimiters and filter
    phrases = []
    
    # Split by common punctuation but preserve meaningful phrases
    sentences = re.split(r'[.!?,;:\n]', text)
    
    for sentence in sentences:
        # Extract longer words and simple phrases
        words = sentence.split()
        for word in words:
            # Remove punctuation
            clean_word = re.sub(r'[^\w\s\-]', '', word.lower())
            if len(clean_word) >= min_length:
                phrases.append(clean_word)
    
    return list(set(phrases))  # Deduplicate


def _extract_entities(text: str) -> List[str]:
    """Extract potential named entities: capitalized words, numbers, dates."""
    entities = []
    
    # Extract capitalized words (potential proper nouns)
    # But filter out common stopwords and single letters
    stopwords = {'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'of', 'with', 'by', 'for', 'is', 'are', 'was', 'were'}
    
    words = text.split()
    for word in words:
        if word and word[0].isupper() and len(word) > 2:
            # Remove trailing punctuation and normalize
            clean_word = re.sub(r"[^\w\-]", '', word)
            # Handle possessives and contractions by removing trailing 's
            if clean_word.endswith("s") and len(clean_word) > 2:
                # Check if it looks like a possessive (II's, John's, etc.)
                if word.endswith("'s"):
                    clean_word = clean_word[:-1]  # Remove the 's
            
            if clean_word and clean_word.lower() not in stopwords and len(clean_word) > 1:
                entities.append(clean_word)
    
    # Extract numbers and dates
    numbers = re.findall(r'\b\d+\b', text)
    entities.extend(numbers)
    
    # Extract date patterns (1234-5678, 12/34, etc.)
    dates = re.findall(r'\b\d{1,4}[-/]\d{1,4}[-/]?\d{0,4}\b', text)
    entities.extend(dates)
    
    return entities


def _extract_important_terms(text: str, min_length: int = 5) -> List[str]:
    """Extract important terms (longer words that carry meaning)."""
    words = text.split()
    important = []
    
    for word in words:
        clean_word = re.sub(r'[^\w\-]', '', word.lower())
        if len(clean_word) >= min_length:
            important.append(clean_word)
    
    return list(set(important))


def format_safe_response(
    is_grounded: bool,
    answer: str,
    context_docs: List[Document],
    grounding_check: Optional[Dict] = None
) -> str:
    """
    Return answer if grounded, otherwise return safe fallback message.
    
    Args:
        is_grounded: Whether answer passed grounding check
        answer: Original LLM answer
        context_docs: Retrieved documents
        grounding_check: Grounding verification details
    
    Returns:
        Either the answer or fallback message
    """
    if is_grounded and context_docs:
        return answer
    else:
        logger.warning(
            f"Hallucination prevention triggered. "
            f"Grounded={is_grounded}, Context={'yes' if context_docs else 'no'}"
        )
        return NOT_FOUND_MESSAGE


def validate_citations(
    answer: str,
    context_docs: List[Document],
    allow_missing_sources: bool = False
) -> Dict[str, any]:
    """
    Validate that citations in answer match retrieved evidence.
    
    Args:
        answer: Answer with potential citations
        context_docs: Retrieved documents
        allow_missing_sources: Whether to allow answers without explicit sources
    
    Returns:
        Validation result dict
    """
    result = {
        "is_valid": False,
        "citations_found": [],
        "citations_matched": 0,
        "unmatched_citations": [],
        "issues": []
    }
    
    if not context_docs:
        result["issues"].append("No context documents provided")
        return result
    
    # Extract potential citations from answer
    # Look for patterns like "source.pdf", "page X", etc.
    citations = _extract_citations_from_answer(answer)
    result["citations_found"] = citations
    
    # Get available sources from context
    available_sources = set()
    for doc in context_docs:
        source = doc.metadata.get("source", "unknown")
        available_sources.add(source)
    
    # Validate citations
    if not citations:
        # No citations in answer - this is OK if answer is short or generic
        if len(answer) > 50:
            result["issues"].append("No citations found in detailed answer")
        result["is_valid"] = True  # Allow if no citations
        return result
    
    # Check if cited sources exist in context
    matched = 0
    for citation in citations:
        if citation in available_sources:
            matched += 1
        else:
            result["unmatched_citations"].append(citation)
    
    result["citations_matched"] = matched
    result["is_valid"] = matched > 0 or allow_missing_sources
    
    if matched < len(citations):
        result["issues"].append(
            f"Only {matched}/{len(citations)} citations verified in context"
        )
    
    return result


def _extract_citations_from_answer(answer: str) -> List[str]:
    """Extract document citations from answer text."""
    citations = []
    
    # Pattern 1: "source.pdf" or "source.txt"
    file_pattern = r'\b[\w\s]+\.(pdf|txt|md|docx|doc|xlsx?)\b'
    citations.extend(re.findall(file_pattern, answer, re.IGNORECASE))
    
    # Pattern 2: "from [document name]" or "according to [document]"
    doc_pattern = r'(?:from|according to|per|based on)\s+["\']?([^"\'.,;:]*?)(?:["\']|\.|\s(?:and|or|page))'
    citations.extend(re.findall(doc_pattern, answer, re.IGNORECASE))
    
    return list(set(citations))


def has_sufficient_evidence(
    context_docs: List[Document],
    question: str,
    min_docs: int = 1,
    min_relevance: float = 0.3
) -> bool:
    """
    Check if retrieved context has sufficient evidence for answering.
    
    Args:
        context_docs: Retrieved documents
        question: User question
        min_docs: Minimum number of relevant documents required
        min_relevance: Average relevance threshold (0-1)
    
    Returns:
        True if sufficient evidence, False otherwise
    """
    if len(context_docs) < min_docs:
        return False
    
    # Check average relevance score
    if context_docs:
        scores = [doc.metadata.get("score", 1.0) for doc in context_docs]
        avg_score = sum(scores) / len(scores) if scores else 1.0
        
        # For cosine distance, lower is better (0.0 = identical, 1.0 = opposite)
        # Invert if using similarity (which is 0-1 where 1.0 is best)
        # Assuming distance metric: lower = better
        # So we check if distance is not too high
        if avg_score > 0.8:  # Too dissimilar
            return False
    
    return True
