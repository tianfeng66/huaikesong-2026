"""Opt-in-safe wrapper around the official pi0.5 policy server.

Only the validated checkpoint and service configuration receive the two edge
adaptations. The official server, command-line options, RTC and denoising mode
remain in charge. Unsupported configurations keep the official behavior.
"""
import hashlib
import logging
import os
from pathlib import Path
import sys

import tyro

sys.path.insert(0, '/app/scripts')
import serve_policy as official  # noqa: E402
from resize_torch import candidate_transform  # noqa: E402
from vision_batch import VisionBatch  # noqa: E402

EXPECTED_SHA256 = '21b82fdb8ac47fea413100c9144482027c752c668d67f105b8dab1c6069fce31'
LOGGER = logging.getLogger('pi05_edge_live')
ORIGINAL_FACTORY = official.create_policy


def enabled(name):
    value = os.environ.get(name, '1')
    if value not in ('0', '1'):
        raise ValueError(f'{name} must be 0 or 1')
    return value == '1'


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def supported(args):
    policy = args.policy
    rtc = args.rtc
    if not isinstance(policy, official.Checkpoint) or policy.config != 'pi05_teleavatar_v2_chassis':
        return False, 'unsupported model configuration'
    if policy.pytorch_device not in ('xpu', 'xpu:0') or policy.pytorch_compile_mode != 'default':
        return False, 'unsupported device or compile mode'
    if not rtc.enabled or str(getattr(rtc.mode, 'value', rtc.mode)).lower() != 'trained' or rtc.trained_prefix_noise:
        return False, 'unsupported RTC configuration'
    try:
        digest = sha256_file(Path(policy.dir) / 'model.safetensors')
    except OSError as exc:
        return False, f'checkpoint unavailable: {type(exc).__name__}'
    if digest != EXPECTED_SHA256:
        return False, 'checkpoint digest differs from the validated model'
    return True, 'validated checkpoint and configuration'


def create_policy(args):
    want_vision = enabled('EDGE_VISION_BATCH')
    want_resize = enabled('EDGE_TORCH_RESIZE')
    if not want_vision and not want_resize:
        LOGGER.info('EDGE_OFF: official behavior requested')
        return ORIGINAL_FACTORY(args)
    allowed, reason = supported(args)
    policy = ORIGINAL_FACTORY(args)
    if not allowed:
        LOGGER.warning('EDGE_OFF: %s; using official behavior', reason)
        return policy
    model = getattr(policy, '_model', None)
    if (not getattr(policy, '_is_pytorch_model', False) or model is None or model.training
            or not getattr(model, 'pi05', False) or model.action_horizon != 30 or model.action_dim != 32):
        LOGGER.warning('EDGE_OFF: unexpected policy instance; using official behavior')
        return policy
    vision = None
    resize = None
    if want_resize:
        try:
            transform, resize = candidate_transform(policy)
            policy._input_transform = transform
        except (ValueError, AttributeError) as exc:
            LOGGER.warning('EDGE_RESIZE_OFF: %s; using official resize', exc)
    if want_vision:
        vision = VisionBatch(model)
        vision.enable(True)
    # Keep the adapters alive for the life of this policy instance.
    policy._edge_live_adapters = {'vision': vision, 'resize': resize}
    LOGGER.info('EDGE_ACTIVE vision_batch=%s torch_resize=%s model_sha256=%s',
                vision is not None, resize is not None, EXPECTED_SHA256)
    return policy


def main():
    logging.basicConfig(level=logging.INFO, force=True)
    official.create_policy = create_policy
    official.main(tyro.cli(official.Args))


if __name__ == '__main__':
    main()
