"""SONOX network (AlphaZero-inspired).  MUST stay identical to the training notebook (Cell 2) so checkpoints load."""

from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F

MODEL_SIZES = {
    "small": (128, 10),
    "medium": (192, 16),
    "large": (256, 20),
}


class ResidualBlock(nn.Module):
    def __init__(self, channels: int):
        super().__init__()
        self.conv1 = nn.Conv2d(channels, channels, 3, padding=1, bias=False)
        self.bn1 = nn.BatchNorm2d(channels)
        self.conv2 = nn.Conv2d(channels, channels, 3, padding=1, bias=False)
        self.bn2 = nn.BatchNorm2d(channels)

    def forward(self, x):
        residual = x
        x = F.relu(self.bn1(self.conv1(x)))
        x = self.bn2(self.conv2(x))
        return F.relu(x + residual)


class AlphaZeroNet(nn.Module):
    """Policy + value + auxiliary material heads (material head is unused when playing)."""

    def __init__(self, input_channels=19, channels=128, num_blocks=10):
        super().__init__()
        self.conv = nn.Conv2d(input_channels, channels, 3, padding=1, bias=False)
        self.bn = nn.BatchNorm2d(channels)
        self.res_blocks = nn.Sequential(*[ResidualBlock(channels) for _ in range(num_blocks)])

        self.policy_conv = nn.Conv2d(channels, 32, 1)
        self.policy_bn = nn.BatchNorm2d(32)
        self.policy_fc = nn.Linear(32 * 8 * 8, 4672)

        self.value_conv = nn.Conv2d(channels, 32, 1)
        self.value_bn = nn.BatchNorm2d(32)
        self.value_fc1 = nn.Linear(32 * 8 * 8, 256)
        self.value_fc2 = nn.Linear(256, 1)

        self.material_fc = nn.Linear(256, 1)

    def forward(self, x):
        x = F.relu(self.bn(self.conv(x)))
        x = self.res_blocks(x)

        policy = F.relu(self.policy_bn(self.policy_conv(x)))
        policy = policy.flatten(1)
        policy = self.policy_fc(policy)

        value = F.relu(self.value_bn(self.value_conv(x)))
        value = value.flatten(1)
        value_hidden = F.relu(self.value_fc1(value))
        value = torch.tanh(self.value_fc2(value_hidden))

        material = self.material_fc(value_hidden)
        return policy, value, material


def create_model(size: str = "small") -> AlphaZeroNet:
    channels, blocks = MODEL_SIZES[size]
    return AlphaZeroNet(channels=channels, num_blocks=blocks)
