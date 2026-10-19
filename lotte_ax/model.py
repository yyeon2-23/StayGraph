"""Small relational GNN: source-specific messages -> masked attention -> customer.

The ontology pipeline aggregates Event -> Preference -> Source messages first.
This module learns Source -> Customer transformations and a product encoder.
Attention is a pooling coefficient, not a causal explanation.
"""
import torch
from torch import nn

from .schema import FEATURES, SOURCES


class RelationalRanker(nn.Module):
    def __init__(self, hidden=32):
        super().__init__()
        self.hidden = hidden
        self.relations = nn.ModuleList([nn.Linear(len(FEATURES), hidden, bias=False) for _ in SOURCES])
        self.context = nn.Linear(len(FEATURES), hidden)
        self.attention = nn.ModuleList([nn.Linear(hidden * 2, 1) for _ in SOURCES])
        self.customer = nn.Sequential(nn.Linear(hidden * 2, hidden), nn.Tanh())
        self.product = nn.Linear(len(FEATURES), hidden, bias=False)

    def forward(self, signals, mask, context, products):
        # signals [B, R, F], mask [B,R], products [B,P,F] or [P,F].
        ctx = torch.tanh(self.context(context))
        messages = torch.stack([torch.tanh(layer(signals[:, i])) for i, layer in enumerate(self.relations)], dim=1)
        logits = torch.cat([layer(torch.cat([messages[:, i], ctx], dim=-1)) for i, layer in enumerate(self.attention)], dim=1)
        # Finite sentinel plus explicit zeroing avoids NaNs when every source is absent.
        weights = torch.softmax(logits.masked_fill(~mask, -1e9), dim=1) * mask.to(logits.dtype)
        weights = weights / weights.sum(dim=1, keepdim=True).clamp_min(1e-9)
        message = (messages * weights.unsqueeze(-1)).sum(dim=1)
        customer = self.customer(torch.cat([ctx, message], dim=-1))
        items = self.product(products)
        score = torch.einsum("bh,ph->bp", customer, items) if items.ndim == 2 else torch.einsum("bh,bph->bp", customer, items)
        return score / self.hidden ** .5, weights
