"""Descriptive active-API counts/shares, independent of S and removal sensitivity.

No score, learned threshold, z-score, recommendation or web integration. Fractions
are compared by integer cross products so equal shares preserve their whole tie.
"""
from collections import Counter
from fractions import Fraction
import math

import numpy as np

VERSION = 'community-count-share-reference-v1'
MIN_OBSERVED = 20
MIN_NONEMPTY = 100


def _partition(partition):
    if isinstance(partition, dict) or hasattr(partition, 'keys'):
        if set(partition) != set(range(len(partition))):
            raise ValueError('Partition must cover features in order')
        partition = [partition[i] for i in range(len(partition))]
    if not partition or any(type(c) is not int or c < 0 for c in partition):
        raise ValueError('Expected nonnegative integer community IDs')
    return tuple(partition)


def active_features(values, feature_count):
    """Positive feature presence, never call counts or execution frequency."""
    values = np.asarray(values, dtype=float)
    if values.ndim != 1 or len(values) != feature_count or not np.isfinite(values).all():
        raise ValueError('Expected a finite vector in fixed feature order')
    return np.flatnonzero(values > 0).tolist()


def _validate_active(active, feature_count):
    active = tuple(active)
    if (len(set(active)) != len(active) or
            any(type(i) is not int or not 0 <= i < feature_count for i in active)):
        raise ValueError('Active indices must be unique and in the fixed schema')
    return active


def _histogram(values):
    return [[v.numerator, v.denominator, count] for v, count in sorted(Counter(values).items())]


def _summary(histogram):
    total = sum(row[2] for row in histogram)
    if not total:
        return None
    result = {}
    for name, p in [('p25', .25), ('median', .5), ('p75', .75)]:
        rank = max(1, math.ceil(p * total))
        count = 0
        for num, den, n in histogram:
            count += n
            if count >= rank:
                result[name] = {'numerator': num, 'denominator': den, 'value': num / den}
                break
    return result


def position(histogram, numerator, denominator=1):
    """Exact ECDF bounds [P(reference < x), P(reference <= x)], no midrank."""
    if denominator <= 0:
        raise ValueError('Positive denominator required')
    total = sum(row[2] for row in histogram)
    if not total:
        return None
    less = equal = 0
    for num, den, count in histogram:
        difference = num * denominator - numerator * den
        if difference < 0:
            less += count
        elif difference == 0:
            equal += count
    summary = _summary(histogram)
    median = summary['median']
    direction = numerator * median['denominator'] - median['numerator'] * denominator
    return {'less_count': less, 'equal_count': equal, 'less_equal_count': less + equal,
            'reference_count': total, 'less_fraction': less / total,
            'less_equal_fraction': (less + equal) / total,
            'median_relation': 'higher' if direction > 0 else 'lower' if direction < 0 else 'equal',
            # A whole tie must lie beyond the fixed central 80%, not its midpoint.
            'tail': 'high' if less * 10 >= total * 9 else
                    'low' if (less + equal) * 10 <= total else 'central_or_boundary_tie'}


def build_reference(active_rows, partition, *, min_observed=MIN_OBSERVED,
                    min_nonempty=MIN_NONEMPTY, provenance=None):
    """Build a frozen empirical reference from reference rows only.

    n includes empty rows (n=0); q excludes empty rows (undefined). Repeated
    apps/vectors retain their original reference-row frequency, recorded by caller.
    """
    partition = _partition(partition)
    if min_observed < 1 or min_nonempty < 1:
        raise ValueError('Positive support limits required')
    cids = sorted(set(partition)); slots = {c: i for i, c in enumerate(cids)}
    rows = [_validate_active(row, len(partition)) for row in active_rows]
    if not rows:
        raise ValueError('Reference rows required')
    totals = np.array([len(row) for row in rows], dtype=np.int64)
    counts = np.zeros((len(rows), len(cids)), dtype=np.int64)
    for r, active in enumerate(rows):
        for cid, count in Counter(partition[i] for i in active).items():
            counts[r, slots[cid]] = count
    nonempty = totals > 0
    communities = {}
    for cid, slot in slots.items():
        n_hist = [[int(value), 1, int(count)] for value, count in
                  zip(*np.unique(counts[:, slot], return_counts=True))]
        # Compress (n,N) first to avoid millions of redundant Fraction objects.
        pairs, multiplicities = np.unique(np.stack([counts[nonempty, slot], totals[nonempty]], axis=1),
                                           axis=0, return_counts=True)
        fractions = Counter()
        for (n, total), count in zip(pairs, multiplicities):
            fractions[Fraction(int(n), int(total))] += int(count)
        q_hist = [[v.numerator, v.denominator, count] for v, count in sorted(fractions.items())]
        observed = int(np.count_nonzero(counts[:, slot]))
        communities[str(cid)] = {
            'member_count': partition.count(cid), 'observed_apps': observed,
            'observation_fraction': observed / len(rows),
            'support': 'weak' if observed < min_observed or int(nonempty.sum()) < min_nonempty else 'sufficient_for_description',
            'n_histogram': n_hist, 'q_histogram': q_hist,
            'n_summary': _summary(n_hist), 'q_summary': _summary(q_hist),
        }
    total_hist = _histogram(Fraction(int(n)) for n in totals)
    return {'version': VERSION, 'partition': list(partition), 'reference_rows': len(rows),
            'nonempty_reference_rows': int(nonempty.sum()), 'empty_reference_rows': int((~nonempty).sum()),
            'min_observed': min_observed, 'min_nonempty': min_nonempty,
            'quantile_definition': 'inverse empirical CDF; smallest value reaching p; no interpolation',
            'rank_definition': '[count(ref < x)/N, count(ref <= x)/N]; exact rational comparison',
            'N_histogram': total_hist, 'N_summary': _summary(total_hist),
            'communities': communities, 'provenance': provenance or {}}


def compare_active(active, reference):
    """All communities, with observed and absent cases strictly distinguished."""
    partition = _partition(reference['partition'])
    active = _validate_active(active, len(partition))
    members = {}
    for i in active:
        members.setdefault(partition[i], []).append(i)
    N = len(active)
    groups = []
    for cid in sorted(map(int, reference['communities'])):
        ref = reference['communities'][str(cid)]
        indices = sorted(members.get(cid, [])); n = len(indices)
        np_ = position(ref['n_histogram'], n)
        qp = position(ref['q_histogram'], n, N) if N else None
        flag = None
        if n and ref['support'] == 'sufficient_for_description' and qp:
            if np_['tail'] == qp['tail'] and np_['tail'] in {'high', 'low'}:
                flag = 'both_' + np_['tail']
        groups.append({'community_id': cid, 'observed': bool(n), 'n': n, 'q': n / N if N else None,
                       'observed_feature_indices': indices, 'n_position': np_, 'q_position': qp,
                       'support': ref['support'], 'exploration_flag': flag,
                       'eligible_for_function_evidence': bool(n)})
    return {'version': VERSION, 'status': 'ok' if N else 'empty_input', 'N': N,
            'N_position': position(reference['N_histogram'], N), 'groups': groups}


def compare(values, reference):
    return compare_active(active_features(values, len(reference['partition'])), reference)
