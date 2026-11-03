"""NumPy inference for the same trained RelationalRanker, without a torch runtime."""
import json
from pathlib import Path

import numpy as np

from .schema import FEATURES, SOURCES


class PortableRanker:
    def __init__(self, path: Path):
        with np.load(path, allow_pickle=False) as archive:
            self.metadata = json.loads(str(archive['metadata_json'].item()))
            self.weights = {key: archive[key].astype(np.float32) for key in archive.files if key != 'metadata_json'}
        if self.metadata['features'] != FEATURES or self.metadata['sources'] != SOURCES:
            raise ValueError('모델 특성 순서 불일치')
        self.hidden = int(self.metadata['hidden'])
        h, f = self.hidden, len(FEATURES)
        shapes = {'context.weight':(h,f), 'context.bias':(h,), 'customer.0.weight':(h,2*h),
                  'customer.0.bias':(h,), 'product.weight':(h,f)}
        for i in range(len(SOURCES)):
            shapes.update({f'relations.{i}.weight':(h,f), f'attention.{i}.weight':(1,2*h), f'attention.{i}.bias':(1,)})
        for name, shape in shapes.items():
            if name not in self.weights or self.weights[name].shape != shape or not np.isfinite(self.weights[name]).all():
                raise ValueError(f'잘못된 모델 가중치: {name}')

    def linear(self, values, name):
        result = values @ self.weights[name + '.weight'].T
        bias = self.weights.get(name + '.bias')
        return result if bias is None else result + bias

    def predict(self, signals, mask, context, products):
        ctx = np.tanh(self.linear(context, 'context'))
        messages = np.stack([np.tanh(self.linear(signals[:,i], f'relations.{i}')) for i in range(len(SOURCES))], axis=1)
        logits = np.concatenate([self.linear(np.concatenate([messages[:,i],ctx], axis=-1), f'attention.{i}') for i in range(len(SOURCES))], axis=1)
        logits = np.where(mask, logits, np.float32(-1e9))
        weights = np.exp(logits - logits.max(axis=1, keepdims=True))
        weights = weights / weights.sum(axis=1, keepdims=True) * mask.astype(np.float32)
        weights = weights / np.maximum(weights.sum(axis=1, keepdims=True), np.float32(1e-9))
        message = (messages * weights[...,None]).sum(axis=1)
        customer = np.tanh(self.linear(np.concatenate([ctx,message], axis=-1), 'customer.0'))
        items = self.linear(products, 'product')
        score = np.einsum('bh,ph->bp',customer,items) if items.ndim == 2 else np.einsum('bh,bph->bp',customer,items)
        return score / np.float32(self.hidden ** .5), weights
