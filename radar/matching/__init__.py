'''radar.matching: explainable, transparent-heuristic matching.'''
from .scorer import DEFAULT_WEIGHTS, score
from .store import get_match, rank, save_match
from .text import cosine, hash_vector, similarity, tokenize

__all__ = ['DEFAULT_WEIGHTS', 'cosine', 'get_match', 'hash_vector', 'rank', 'save_match', 'score', 'similarity', 'tokenize']
