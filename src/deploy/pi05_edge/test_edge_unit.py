"""Focused checks for deployment gating and per-input fallback behavior."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import warnings

import numpy as np
import torch
from openpi import transforms

import live_entry
from resize_torch import TorchResizeImages, resize_uint8
from vision_batch import VisionBatch


class DummyModel:
    training = False
    gradient_checkpointing_enabled = False
    pi05 = True
    action_horizon = 30
    action_dim = 32

    def embed_prefix(self, *args):
        return 'original'


class DummyPolicy:
    _is_pytorch_model = True

    def __init__(self):
        self._model = DummyModel()
        self._input_transform = transforms.compose([transforms.ResizeImages(224, 224)])


class Fallback:
    width = height = 224

    def __call__(self, data):
        data['fallback_used'] = True
        return data


class EdgeTests(unittest.TestCase):
    def test_readonly_image_is_not_modified_and_matches_writable(self):
        image = np.arange(36 * 48 * 3, dtype=np.uint8).reshape(36, 48, 3)
        original = image.copy()
        readonly = image.copy()
        readonly.setflags(write=False)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            result = resize_uint8(readonly, 224, 224)
        self.assertFalse(caught)
        self.assertTrue(np.array_equal(result, resize_uint8(image, 224, 224)))
        self.assertTrue(np.array_equal(readonly, original))

    def test_unsupported_and_failed_resize_fall_back_without_mutating_images(self):
        adapter = TorchResizeImages(Fallback())
        data = {'image': {'x': np.zeros((8, 8, 3), dtype=np.float32)}}
        self.assertTrue(adapter(data)['fallback_used'])
        arr = np.zeros((8, 8, 3), dtype=np.uint8)
        data = {'image': {'x': arr}}
        with mock.patch('resize_torch.resize_uint8', side_effect=RuntimeError('test')):
            self.assertTrue(adapter(data)['fallback_used'])
        self.assertIs(data['image']['x'], arr)
        self.assertEqual(adapter.fallbacks, 2)

    def test_vision_falls_back_when_camera_shapes_differ(self):
        model = DummyModel()
        adapter = VisionBatch(model)
        images = [torch.zeros(1, 3, 2, 2), torch.zeros(1, 3, 3, 2), torch.zeros(1, 3, 2, 2)]
        self.assertEqual(adapter.batch_prefix(images, [None] * 3, None, None), 'original')

    def test_model_and_configuration_gate_and_flags(self):
        with tempfile.TemporaryDirectory() as temp:
            weight = Path(temp) / 'model.safetensors'
            weight.write_bytes(b'checkpoint used only by unit test')
            digest = hashlib.sha256(weight.read_bytes()).hexdigest()
            args = live_entry.official.Args()
            args.policy = live_entry.official.Checkpoint(config='pi05_teleavatar_v2_chassis', dir=temp,
                                                        pytorch_device='xpu', pytorch_compile_mode='default')
            args.rtc = live_entry.official.RTCArgs(enabled=True, mode=live_entry.official._rtc.RTCMode.TRAINED)
            with mock.patch.object(live_entry, 'EXPECTED_SHA256', digest), \
                 mock.patch.object(live_entry, 'ORIGINAL_FACTORY', side_effect=lambda _: DummyPolicy()), \
                 mock.patch.dict(os.environ, {'EDGE_VISION_BATCH': '1', 'EDGE_TORCH_RESIZE': '1'}):
                self.assertTrue(live_entry.supported(args)[0])
                policy = live_entry.create_policy(args)
                self.assertIsNotNone(policy._edge_live_adapters['vision'])
                self.assertIsNotNone(policy._edge_live_adapters['resize'])
                args.rtc.enabled = False
                self.assertFalse(live_entry.supported(args)[0])
                self.assertFalse(hasattr(live_entry.create_policy(args), '_edge_live_adapters'))
                args.rtc.enabled = True
                weight.write_bytes(b'different checkpoint')
                self.assertFalse(live_entry.supported(args)[0])
                self.assertFalse(hasattr(live_entry.create_policy(args), '_edge_live_adapters'))
            with mock.patch.dict(os.environ, {'EDGE_VISION_BATCH': 'maybe'}):
                with self.assertRaises(ValueError):
                    live_entry.enabled('EDGE_VISION_BATCH')


if __name__ == '__main__':
    unittest.main(verbosity=2)
