from typing import Literal

from pydantic import BaseModel, ConfigDict

from chooser.setup import AxisConfig, Config


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AxisIn(Input):
    name: str
    prompt: str
    low: str
    high: str
    desirable: Literal["low", "high"] | None = None
    id: str | None = None


class ConfigIn(Input):
    axes: list[AxisIn]
    minimum_quota: int
    ai_clustering_allowed: bool

    def to_domain(self) -> Config:
        return Config(tuple(AxisConfig(**axis.model_dump()) for axis in self.axes), self.minimum_quota, self.ai_clustering_allowed)
