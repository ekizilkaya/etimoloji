"""4096 boyutlu vektörleri 3 boyuta indirger."""

from __future__ import annotations

import numpy as np


def reduce_3d(
    vectors: np.ndarray,
    n_neighbors: int = 18,
    min_dist: float = 0.08,
    seed: int = 42,
    log=print,
) -> np.ndarray:
    """UMAP ile 3 boyuta indirger; UMAP yoksa PCA'ya düşer.

    Kosinüs metriği kullanılıyor: embedding modelleri yönü anlamlı,
    büyüklüğü büyük ölçüde anlamsız vektörler üretir.
    """
    # Önce PCA ile 50 boyuta inip gürültüyü atmak UMAP'i hem hızlandırıyor
    # hem de komşuluk yapısını istikrarlı kılıyor.
    from sklearn.decomposition import PCA

    x = vectors.astype(np.float32)
    x /= np.linalg.norm(x, axis=1, keepdims=True) + 1e-9

    n_pca = min(50, x.shape[1], x.shape[0] - 1)
    log(f"PCA {x.shape[1]} -> {n_pca} ...")
    x50 = PCA(n_components=n_pca, random_state=seed).fit_transform(x)

    try:
        import umap  # type: ignore
    except ImportError:
        log("[uyarı] umap-learn yok, PCA-3 kullanılıyor (yapı daha zayıf olur)")
        return PCA(n_components=3, random_state=seed).fit_transform(x).astype(np.float32)

    log(f"UMAP 3B (n_neighbors={n_neighbors}, min_dist={min_dist}) ...")
    reducer = umap.UMAP(
        n_components=3,
        n_neighbors=n_neighbors,
        min_dist=min_dist,
        metric="cosine",
        random_state=seed,
        verbose=False,
    )
    return reducer.fit_transform(x50).astype(np.float32)


def normalize(coords: np.ndarray, scale: float = 100.0) -> np.ndarray:
    """Koordinatları merkeze alıp küresel olarak ölçekler."""
    c = coords - coords.mean(axis=0)
    radius = np.percentile(np.linalg.norm(c, axis=1), 99.0)
    return (c / max(radius, 1e-9) * scale).astype(np.float32)
