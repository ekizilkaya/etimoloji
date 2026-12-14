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


def project_into_3d(
    ref_vectors: np.ndarray,
    ref_coords: np.ndarray,
    new_vectors: np.ndarray,
    k: int = 15,
    temp: float = 0.03,
    sigma: float = 14.0,
    jitter: float = 0.35,
    seed: int = 42,
    log=print,
) -> np.ndarray:
    """Yeni vektörleri var olan 3B uzaya yerleştirir; referans noktaları oynamaz.

    4096 boyutlu kosinüs uzayında her yeni sözcüğün en yakın `k` referans
    komşusu bulunur. Komşular 3B uzayda birden fazla öbeğe dağılmışsa basit
    ortalama noktayı aradaki ilgisiz boşluğa çekeceğinden, en yoğun ve en
    benzer yerel öbek (Gauss çekirdeğiyle mod) seçilir ve koordinat o öbeğin
    içinden hesaplanır. Böylece ana etimoloji haritasının geometrisi hiç
    değişmez.
    """
    if len(new_vectors) == 0:
        return np.zeros((0, 3), dtype=np.float32)

    ref = ref_vectors.astype(np.float32, copy=True)
    ref /= np.linalg.norm(ref, axis=1, keepdims=True) + 1e-9
    new = new_vectors.astype(np.float32, copy=True)
    new /= np.linalg.norm(new, axis=1, keepdims=True) + 1e-9

    coords_ref = ref_coords.astype(np.float32)
    out = np.empty((len(new), 3), dtype=np.float32)
    inv2s2 = 1.0 / (2.0 * sigma * sigma)
    log(f"Mevcut 3B uzaya izdüşüm ({ref.shape[1]}B kosinüs, k={k}) ...")

    chunk = 1024
    for start in range(0, len(new), chunk):
        end = min(start + chunk, len(new))
        sims = new[start:end] @ ref.T
        part = np.argpartition(-sims, k, axis=1)[:, :k]
        s = np.take_along_axis(sims, part, axis=1)
        c = coords_ref[part]
        w = np.exp((s - s.max(axis=1, keepdims=True)) / temp)
        diff = c[:, :, None, :] - c[:, None, :, :]
        d2 = (diff * diff).sum(axis=-1)
        kmat = np.exp(-d2 * inv2s2)
        dens = np.einsum("bij,bj->bi", kmat, w)
        best = np.argmax(dens, axis=1)
        ker = kmat[np.arange(end - start), best]
        u = w * ker
        u /= u.sum(axis=1, keepdims=True) + 1e-9
        out[start:end] = np.einsum("bj,bjd->bd", u, c)

    if jitter > 0:
        rng = np.random.default_rng(seed)
        out += rng.normal(0.0, jitter, size=out.shape).astype(np.float32)
    return out

