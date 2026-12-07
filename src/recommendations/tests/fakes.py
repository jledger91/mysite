import re
import zlib

import numpy as np

from recommendations.embeddings import EMBEDDING_DIMENSIONS


class BagOfWordsEmbedder:
    """
    A fast, deterministic stand-in for a real embedding model: each word is
    hashed into a bucket, so texts sharing words get similar vectors.
    """

    name = "test-bag-of-words"

    def embed(self, texts: list[str]) -> np.ndarray:
        vectors = np.zeros((len(texts), EMBEDDING_DIMENSIONS), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in re.findall(r"[a-z]+", text.lower()):
                vectors[row, zlib.crc32(word.encode()) % EMBEDDING_DIMENSIONS] += 1
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors / np.where(norms == 0, 1, norms)
