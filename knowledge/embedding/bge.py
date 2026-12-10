"""
In-process bge-m3 embeddings via sentence-transformers.

Used by kb_build (and later the index worker). It runs on the GPU when one is
available and on the CPU otherwise. Load it once per process: the model needs
about 2.3 GB of RAM or VRAM.

Half precision is opt-in (KB_EMBED_FP16): it only pays off on GPUs with tensor
cores. On a Quadro T2000 (TU117) fp16 matmuls run 5x slower than fp32.
"""
import threading

from django.conf import settings


class SentenceTransformerEmbedder:
    def __init__(self, model_name, device='auto', batch_size=8, max_length=1024, fp16=False):
        import torch
        from sentence_transformers import SentenceTransformer

        if device == 'auto':
            device = 'cuda' if torch.cuda.is_available() else 'cpu'
        self.model = SentenceTransformer(model_name, device=device)
        if fp16 and device == 'cuda':
            self.model.half()
        self.model.max_seq_length = max_length
        self.model_name = model_name
        self.device = device
        self.batch_size = batch_size
        self.dim = self.model.get_embedding_dimension()

    def embed_documents(self, texts):
        if not texts:
            return []
        vectors = self.model.encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return vectors.astype('float32').tolist()

    def embed_query(self, text):
        return self.embed_documents([text])[0]


_lock = threading.Lock()
_embedder = None


def get_embedder():
    global _embedder
    with _lock:
        if _embedder is None:
            config = settings.KNOWLEDGE
            _embedder = SentenceTransformerEmbedder(
                config['EMBED_MODEL'],
                device=config['EMBED_DEVICE'],
                batch_size=config['EMBED_BATCH_SIZE'],
                max_length=config['EMBED_MAX_LENGTH'],
                fp16=config['EMBED_FP16'],
            )
    return _embedder
