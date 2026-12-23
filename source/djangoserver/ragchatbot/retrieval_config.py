"""
Phase 5: Retrieval Configuration and Calibration

Provides configurable relevance thresholds and retrieval strategies.
Thresholds are calibrated based on actual distance scores from ChromaDB.

For cosine distance (what ChromaDB HNSW uses):
- 0.0 = identical (best match)
- 0.5 = perpendicular
- 1.0 = opposite (worst match)

Thresholds calibrated empirically:
- 0.3: Very similar (highly relevant)
- 0.5: Similar (relevant, but may include some noise)
- 0.7: Somewhat similar (borderline, may be irrelevant)
- 0.9: Very dissimilar (not relevant, should reject)
"""

import logging
from typing import List, Optional
from langchain_core.documents import Document

logger = logging.getLogger(__name__)

# Default configuration
DEFAULT_CONFIG = {
    "max_distance": 0.62,       # Calibrated for all-MiniLM-L6-v2 cosine distance
    "k_per_backend": 15,        # Oversample before deduplication so unique chunks survive
    "k_total": 8,               # Keep best 8 distinct chunks total
    "min_docs_required": 1,     # Minimum chunks to attempt answering
    "distance_metric": "cosine",  # ChromaDB default
}

# Strict config (fewer false positives, may miss some info)
STRICT_CONFIG = {
    "max_distance": 0.50,
    "k_per_backend": 10,
    "k_total": 5,
    "min_docs_required": 1,
}

# Lenient config (more results, may include noise)
LENIENT_CONFIG = {
    "max_distance": 0.78,
    "k_per_backend": 20,
    "k_total": 12,
    "min_docs_required": 0,
}


class RetrievalConfig:
    """
    Manages retrieval configuration and threshold calibration.
    """
    
    def __init__(self, config_dict: Optional[dict] = None):
        """
        Initialize with a configuration dict.
        
        Args:
            config_dict: Override default config, or None for defaults
        """
        self.config = DEFAULT_CONFIG.copy()
        if config_dict:
            self.config.update(config_dict)
    
    @property
    def max_distance(self) -> float:
        return self.config["max_distance"]
    
    @property
    def k_per_backend(self) -> int:
        return self.config["k_per_backend"]
    
    @property
    def k_total(self) -> int:
        return self.config["k_total"]
    
    @property
    def min_docs_required(self) -> int:
        return self.config["min_docs_required"]
    
    def set_max_distance(self, threshold: float):
        """Update max distance threshold."""
        if not 0 <= threshold <= 1:
            raise ValueError("Distance must be between 0 and 1")
        self.config["max_distance"] = threshold
        logger.info(f"Updated max_distance threshold to {threshold}")
    
    def filter_by_distance(
        self,
        docs_with_scores: List[tuple],
    ) -> List[Document]:
        """
        Filter documents by distance threshold.
        
        Args:
            docs_with_scores: List of (Document, score) tuples
        
        Returns:
            List of documents passing threshold
        """
        filtered = []
        for doc, score in docs_with_scores:
            score = float(score)
            
            if score <= self.max_distance:
                # Store score in metadata for later verification
                doc.metadata["retrieval_score"] = score
                filtered.append(doc)
        
        return filtered
    
    def should_answer(self, retrieved_docs: List[Document]) -> bool:
        """
        Determine if retrieved docs are sufficient to attempt answering.
        
        Args:
            retrieved_docs: Documents after distance filtering
        
        Returns:
            True if should attempt answer, False if return fallback
        """
        if len(retrieved_docs) < self.min_docs_required:
            logger.debug(
                f"Insufficient docs: {len(retrieved_docs)} < {self.min_docs_required}"
            )
            return False
        
        # Additional check: average relevance
        if retrieved_docs:
            scores = [
                doc.metadata.get("retrieval_score", 1.0)
                for doc in retrieved_docs
            ]
            avg_score = sum(scores) / len(scores)
            
            # If average score is very high (dissimilar), don't answer
            if avg_score > 0.8:
                logger.debug(
                    f"Low average relevance: {avg_score:.3f} > 0.8"
                )
                return False
        
        return True


def calibrate_threshold(
    test_queries: List[dict],
) -> float:
    """
    Calibrate distance threshold using test queries.
    
    Test queries should have:
    - "query": The question
    - "expected_relevant": True/False (is there relevant info?)
    - "document": The document being tested against
    
    This is a placeholder - in production, you would:
    1. Run retrieval on test set
    2. Calculate scores for relevant vs irrelevant queries
    3. Find optimal threshold that minimizes false positives/negatives
    
    Args:
        test_queries: List of test cases
    
    Returns:
        Recommended threshold (0.0-1.0)
    """
    if not test_queries:
        logger.warning("No test queries provided, using default threshold")
        return DEFAULT_CONFIG["max_distance"]
    
    logger.info(
        f"Calibration with {len(test_queries)} queries. "
        f"Recommended threshold: {DEFAULT_CONFIG['max_distance']} (default)"
    )
    
    # TODO: Implement actual calibration logic with real retrieval
    return DEFAULT_CONFIG["max_distance"]


def get_config_for_strictness(strictness: str = "default") -> RetrievalConfig:
    """
    Get retrieval config for given strictness level.
    
    Args:
        strictness: "strict", "default", or "lenient"
    
    Returns:
        RetrievalConfig instance
    """
    if strictness == "strict":
        return RetrievalConfig(STRICT_CONFIG)
    elif strictness == "lenient":
        return RetrievalConfig(LENIENT_CONFIG)
    else:
        return RetrievalConfig(DEFAULT_CONFIG)


# Guidance thresholds for different scenarios
THRESHOLD_GUIDANCE = {
    "very_strict": 0.3,      # Only perfect matches
    "strict": 0.4,           # High confidence matches
    "default": 0.5,          # Balanced (current default)
    "moderate": 0.6,         # Accept some ambiguity
    "lenient": 0.7,          # Many results, some noise
}
