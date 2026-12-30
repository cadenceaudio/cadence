"""
src/library_db_scores.py
Track acoustic energy, affinity, and deep-cut scoring formulas for library_db.
"""
from __future__ import annotations

import math

import popularity


def compute_acoustic_energy_score(loudness_lufs, lra_lu, original_year=None) -> float:
    """
    Computes an Era-Normalized Acoustic Energy Score in [0.0, 1.0].
    Combines Absolute ITU-R BS.1770 LUFS, Decade Normalization, and Dynamic Compression Drive.
    """
    if loudness_lufs is None:
        return 0.5
    try:
        lufs = float(loudness_lufs)
    except (ValueError, TypeError):
        return 0.5

    lra = float(lra_lu) if lra_lu is not None else 8.0
    l_abs = max(0.0, min(1.0, (lufs - (-24.0)) / (-5.0 - (-24.0))))

    yr = int(original_year) if original_year else 2000
    if yr < 1995:
        l_era = max(0.0, min(1.0, (lufs - (-26.0)) / (-9.0 - (-26.0))))
    else:
        l_era = l_abs

    c_drive = 1.0 - max(0.0, min(1.0, (lra - 3.0) / (18.0 - 3.0)))
    score = 0.45 * l_abs + 0.25 * l_era + 0.30 * c_drive
    return round(max(0.0, min(1.0, score)), 3)


def compute_affinity_score(view_count, user_rating, skip_count, last_skipped_at=0, now_epoch=None) -> float:
    """Computes an Effective Affinity Score combining positive engagement and Bayesian skip penalty."""
    return popularity.compute_affinity_score(
        view_count, user_rating, skip_count, last_skipped_at=last_skipped_at, now_epoch=now_epoch
    )


def compute_deep_cut_score(
    global_rating_count, artist_max_rating_count=1, album_critic_rating=0.0, view_count=0
) -> float:
    """
    Computes a True Deep Cut Score in [0.0, 1.0] weighing global scarcity, intra-artist B-side status, and critic quality.
    """
    grc = max(0, int(global_rating_count or 0))
    amrc = max(10, int(artist_max_rating_count or 10))
    cr = float(album_critic_rating or 0.0)
    vc = int(view_count or 0)

    p99 = 250000.0
    d_global = 1.0 - max(0.0, min(1.0, math.log10(1.0 + grc) / math.log10(1.0 + p99)))
    d_artist = max(0.0, min(1.0, 1.0 - (math.log10(1.0 + grc) / math.log10(1.0 + max(10.0, float(amrc))))))
    q_critic = (cr / 10.0) if cr > 0.0 else 0.65

    score = 0.45 * d_global + 0.35 * d_artist + 0.20 * q_critic
    if vc > 1:
        score *= 0.5
    return round(max(0.0, min(1.0, score)), 3)
