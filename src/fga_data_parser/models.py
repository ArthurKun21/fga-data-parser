from pydantic import BaseModel, ConfigDict


class Model(BaseModel):
    # extra="forbid" keeps dataclass-like loud failure on typo'd fields;
    # validate_assignment covers the models pipeline code mutates after
    # construction. Lax coercion and mutable-by-default stay: strict mode
    # would reject enum values, breaking JSON round-trips.
    model_config = ConfigDict(extra="forbid", validate_assignment=True)
