"""Offline candidate for the official uint8 resize-with-padding transform."""
import numpy as np
import logging
import torch
import torch.nn.functional as F
from openpi import transforms


def resize_uint8(image, target_h, target_w):
    height, width = image.shape[:2]
    if (height, width) == (target_h, target_w):
        return image
    ratio = max(width / target_w, height / target_h)
    new_h, new_w = int(height / ratio), int(width / ratio)
    if min(new_h, new_w) < 1:
        raise ValueError('Invalid image dimensions')
    source_array = np.ascontiguousarray(image)
    if not source_array.flags.writeable:
        source_array = source_array.copy()
    source = torch.from_numpy(source_array).permute(2, 0, 1).unsqueeze(0).float()
    resized = F.interpolate(source, size=(new_h, new_w), mode='bilinear', align_corners=False, antialias=True)
    resized = resized.round().clamp(0, 255).to(torch.uint8)[0].permute(1, 2, 0).contiguous().numpy()
    result = np.zeros((target_h, target_w, 3), dtype=np.uint8)
    y, x = (target_h - new_h) // 2, (target_w - new_w) // 2
    result[y:y + new_h, x:x + new_w] = resized
    return result


class TorchResizeImages:
    """Replace one ResizeImages instance; unsupported input uses the original."""

    def __init__(self, original):
        self.original = original
        self.calls = 0
        self.fallbacks = 0
        self.images = 0
        self._warned = False

    def __call__(self, data):
        images = data.get('image')
        if not isinstance(images, dict) or not images or any(
            not isinstance(v, np.ndarray) or v.ndim != 3 or v.shape[-1] != 3
            or v.dtype != np.uint8 or min(v.shape[:2]) < 1 for v in images.values()
        ):
            self.fallbacks += 1
            return self.original(data)
        try:
            resized = {k: resize_uint8(v, self.original.height, self.original.width)
                       for k, v in images.items()}
        except (RuntimeError, ValueError, TypeError) as exc:
            self.fallbacks += 1
            if not self._warned:
                logging.getLogger('pi05_edge_live').warning('EDGE_RESIZE_FALLBACK: %s', type(exc).__name__)
                self._warned = True
            return self.original(data)
        self.calls += 1
        self.images += len(images)
        data['image'] = resized
        return data


def candidate_transform(policy):
    """Build a separate transform chain without changing official source files."""
    base = policy._input_transform
    if not isinstance(base, transforms.CompositeTransform):
        raise ValueError('Unexpected policy input transform')
    replacements = [TorchResizeImages(t) for t in base.transforms
                    if isinstance(t, transforms.ResizeImages) and (t.height, t.width) == (224, 224)]
    if len(replacements) != 1:
        raise ValueError('Expected one 224 x 224 resize transform')
    replacement = replacements[0]
    sequence = [replacement if t is replacement.original else t for t in base.transforms]
    return transforms.compose(sequence), replacement
