"""Batch equal-sized camera images through the vision tower during inference."""
import math

import torch


class VisionBatch:
    def __init__(self, model):
        self.model = model
        self.original = model.embed_prefix
        self.enabled = False

    def enable(self, enabled=True):
        self.enabled = enabled
        self.model.embed_prefix = self.batch_prefix if enabled else self.original

    def batch_prefix(self, images, img_masks, lang_tokens, lang_masks):
        model = self.model
        if (model.training or getattr(model, "gradient_checkpointing_enabled", False)
                or len(images) != 3 or len(img_masks) != 3 or not images
                or any(x.shape != images[0].shape or x.dtype != images[0].dtype or x.device != images[0].device
                       for x in images)):
            return self.original(images, img_masks, lang_tokens, lang_masks)
        batch_size = images[0].shape[0]
        vision = model.paligemma_with_expert.embed_image(torch.cat(images, dim=0))
        chunks = vision.split(batch_size, dim=0)
        lang = model.paligemma_with_expert.embed_language_tokens(lang_tokens)
        lang = lang * math.sqrt(lang.shape[-1])
        embeddings = torch.cat([*chunks, lang], dim=1)
        masks = torch.cat([*(mask[:, None].expand(batch_size, chunk.shape[1])
                             for mask, chunk in zip(img_masks, chunks, strict=True)), lang_masks], dim=1)
        return embeddings, masks, torch.zeros_like(masks, dtype=torch.bool)

    def close(self):
        self.enable(False)
