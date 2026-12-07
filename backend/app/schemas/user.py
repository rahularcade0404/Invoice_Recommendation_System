# Pydantic Response Schemas
from pydantic import Field, BaseModel, ConfigDict
from typing import Optional
# schemas/invoice_reco.py
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

class CollaborativeRecommendationOut(BaseModel):
    part_group: str | None = Field(default=None, alias="Part Group")
    material_desc: str | None = Field(default=None, alias="Material Desc")
    material: str | None = Field(default=None, alias="Material")
    score: float | None = Field(default=None, alias="Score")
    recommendation_score: str | None = Field(default=None, alias="Recommendation Score")

    model_config = ConfigDict(populate_by_name=True)


class ProductRecommendation(BaseModel):
    part_group: str = Field(..., alias="Part Group")
    material_desc: str = Field(..., alias="Material Desc")
    material: str = Field(..., alias="Material")
    recommendation_score: str = Field(..., alias="Recommendation Score")


class PersonalRecommendation(BaseModel):
    contact_name: str = Field(..., alias="Contact Name")
    recommended_part_group: str = Field(..., alias="Recommended Part Group")
    material: str = Field(..., alias="Material")
    material_desc: str = Field(..., alias="Material Desc")
    previously_bought_quantity: int = Field(..., alias="Previously Bought Quantity")
    recommended_quantity: int = Field(..., alias="Recommended Quantity")
    recommendation_score: str = Field(..., alias="Recommendation Score")


class StateRecommendation(BaseModel):
    contact_name: str = Field(..., alias="Contact Name")
    customer_state_name: str = Field(..., alias="Customer State Name")
    part_group: str = Field(..., alias="Part Group")
    previously_bought_qty: int = Field(..., alias="Previously Bought Qty")
    recommended_quantity: int = Field(..., alias="Recommended Quantity")
    recommendation_score: str = Field(..., alias="Recommendation Score")


class SameStateV2ContactMasterOut(BaseModel):
    Contact_ID: str
    Contact_Name: str
    State: str
    Purchased_Part_Groups: str

class SameStateV2Recommendation(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: Optional[int] = None
    state: Optional[str] = None
    part_group: Optional[str] = None
    state_rank: Optional[int] = None  # renamed from 'rank' to match database column
    quantity_sold: Optional[float] = None



class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)

class Client(CamelModel):
    name: str
    state: str

class RecoItem(CamelModel):
    material: str
    part_group: str
    expected_qty: float
    confidence: float          # 0-100

class StateRow(CamelModel):
    state: str
    material: str
    part_group: str
    total_qty: float
    share_pct: float           # 0-100

class RecoResponse(CamelModel):
    state: str
    collaborative: list[RecoItem]
    majority_reorder: list[RecoItem]
    same_state: list[RecoItem]
    state_top: list[StateRow]
    



