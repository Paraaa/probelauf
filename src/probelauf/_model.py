"""The shared base of all pydantic models in Probelauf."""

from pydantic import BaseModel, ConfigDict


class Model(BaseModel):
    """Base for all data models: unknown fields are rejected, instances are immutable.

    A model that must be mutable sets ``frozen=False`` in its own ``model_config`` and says
    why in its docstring.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)
