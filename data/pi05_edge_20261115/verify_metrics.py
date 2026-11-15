"""Recalculate the published sample percentiles and accuracy-summary checks."""
import csv
from collections import defaultdict
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent


def percentile(values, quantile):
    ordered = sorted(values)
    position = (len(ordered) - 1) * quantile
    low, high = math.floor(position), math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def read_rows(name):
    with (HERE / name).open(newline='', encoding='utf-8') as stream:
        return list(csv.DictReader(stream))


def show_policy(name):
    groups = defaultdict(list)
    for row in read_rows(name):
        value = float(row['ms'])
        assert math.isfinite(value) and value > 0
        groups[row['arm']].append(value)
    assert all(len(values) == 72 for values in groups.values()) and len(groups) == 3
    print(name)
    for arm, values in sorted(groups.items()):
        print(f'  {arm}: n={len(values)} P50={percentile(values, .5):.3f} '
              f'P95={percentile(values, .95):.3f} ms')


def show_service():
    groups = defaultdict(list)
    for row in read_rows('live_config_service_replay_samples.csv'):
        groups[row['arm']].append(row)
    assert set(groups) == {'reference', 'optimized'}
    print('live_config_service_replay_samples.csv (different trajectories; not paired)')
    for arm, records in sorted(groups.items()):
        rtt = [float(record['client_rtt_ms']) for record in records]
        policy = [float(record['policy_ms']) for record in records]
        assert len(records) > 10 and min(rtt + policy) > 0
        print(f'  {arm}: n={len(records)} policy P50={percentile(policy, .5):.3f} '
              f'client P50/P95={percentile(rtt, .5):.3f}/{percentile(rtt, .95):.3f} ms')


def show_resize():
    groups, blocks = defaultdict(list), defaultdict(lambda: defaultdict(list))
    for row in read_rows('graph_resize_replay_samples.csv'):
        groups[row['arm']].append(row)
        blocks[int(row['block'])][row['arm']].append(float(row['client_rtt_ms']))
    assert {arm: len(records) for arm, records in groups.items()} == {'jax': 51, 'torch': 50}
    print('graph_resize_replay_samples.csv (requests use different inputs)')
    for arm, records in sorted(groups.items()):
        values = [float(row['client_rtt_ms']) for row in records]
        print(f'  {arm}: n={len(records)} client P50={percentile(values, .5):.3f} ms')
    changes = [percentile(block['torch'], .5) - percentile(block['jax'], .5)
               for block in blocks.values() if len(block['torch']) == len(block['jax']) == 2]
    assert len(changes) == 25
    print(f'  faster blocks: {sum(change < 0 for change in changes)}/{len(changes)}, '
          f'median change={percentile(changes, .5):+.3f} ms')


if __name__ == '__main__':
    show_policy('live_config_policy_samples.csv')
    show_policy('graph_policy_samples.csv')
    show_service()
    show_resize()
    accuracy = json.loads((HERE / 'live_config_accuracy_summary.json').read_text(encoding='utf-8'))
    for candidate, stats in accuracy['candidate_vs_reference'].items():
        assert stats['right_gripper_sign_flips'] == 0 and stats['rtc_prefix_raw_equal']
        print(f"{candidate} right arm mean/max delta: "
              f"{stats['right_arm_mean_abs_deg']:.6f}/{stats['right_arm_max_abs_deg']:.6f} deg")
    print('Summary checks pass; this does not reproduce the recorded-image or robot experiments.')
