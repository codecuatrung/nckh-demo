"""Hợp đồng dữ liệu (DTO) dùng chung giữa Api và Application."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from config import MAX_TEST_WEEKS, MIN_TEST_WEEKS

USERNAME_PATTERN = r"^[A-Za-z0-9_.\-]{3,64}$"
DATASET_PATTERN = r"^(demo|[a-f0-9]{64})$"

class PendingOrder(BaseModel):
    weeksAway: int = Field(1, ge=1, le=52)
    quantity: int = Field(..., ge=1, le=1_000_000)
    shelf: int | None = Field(None, ge=2, le=104)

class Settings(BaseModel):
    lead: int = Field(2, ge=1, le=8)
    pack: int = Field(10, ge=1, le=10000)
    reserve: int = Field(15, ge=0, le=100000)
    shelf: int = Field(8, ge=2, le=52)
    target: float = Field(.95, ge=.70, le=1)
    cost: int = Field(0, ge=0, le=1000000000)
    moq: int = Field(0, ge=0, le=1_000_000)
    pending: list[PendingOrder] = Field(default_factory=list)

    def arguments(self):
        return self.lead, self.pack, self.reserve, self.shelf, self.target, self.cost

class Upload(BaseModel):
    demand: str = Field(max_length=2_000_000)
    lots: str = Field(max_length=2_000_000)

class DatasetEdit(Upload):
    note: str = Field(min_length=1, max_length=1000)

class Review(BaseModel):
    settings: Settings
    approved: int = Field(ge=0, le=2**63 - 1)
    note: str = Field("", max_length=1000)

class ResearchInput(BaseModel):
    dataset: str = Field(pattern=DATASET_PATTERN)
    code: str = Field(min_length=1)
    periods: int = Field(MIN_TEST_WEEKS, ge=MIN_TEST_WEEKS, le=MAX_TEST_WEEKS)

class EvaluationInput(ResearchInput):
    kind: Literal["evaluation"]
    tune: bool = False

class SimulationInput(ResearchInput):
    kind: Literal["simulation"]
    settings: Settings
    opening: int = Field(100, ge=0, le=1_000_000)

class SensitivityRequest(BaseModel):
    settings: Settings
    periods: int = Field(MIN_TEST_WEEKS, ge=MIN_TEST_WEEKS, le=MAX_TEST_WEEKS)
    opening: int = Field(100, ge=0, le=1_000_000)

class SusSubmissionRequest(BaseModel):
    participantCode: str = Field(min_length=2, max_length=32)
    roleTitle: str = Field("Cán bộ kho", min_length=1, max_length=64)
    datasetId: str = Field("demo", pattern=DATASET_PATTERN)
    durationSeconds: float = Field(..., ge=1, le=7200)
    selectedIndices: list[int] = Field(..., min_length=5, max_length=5)
    susAnswers: list[int] = Field(..., min_length=10, max_length=10)
    openUseful: str = Field("", max_length=1000)
    openConfusing: str = Field("", max_length=1000)
    openSuggestions: str = Field("", max_length=1000)

class SystemProfileRequest(BaseModel):
    unitName: str = Field(min_length=1, max_length=160)
    departmentName: str = Field(min_length=1, max_length=160)
    defaultDatasetLabel: str = Field(min_length=1, max_length=100)

class CreateItemRequest(BaseModel):
    code: str = Field(pattern=r"^[A-Za-z0-9_\-]{2,32}$")
    name: str = Field(min_length=1, max_length=160)
    pack: int = Field(10, ge=1, le=10000)
    unit: str = Field("chiếc", min_length=1, max_length=32)
    cost: float = Field(0, ge=0, le=1_000_000_000)
    moq: int = Field(0, ge=0, le=1_000_000)
    leadWeeks: int = Field(2, ge=1, le=8)
    reserve: int = Field(15, ge=0, le=100000)
    shelf: int = Field(12, ge=2, le=52)
    initialDemand: float = Field(20, ge=0, le=1_000_000)
    initialLotCode: str | None = Field(None, max_length=64)
    initialLotQty: int | None = Field(None, ge=0, le=10_000_000)
    initialLotExpiry: str | None = Field(None, max_length=16)

class CreateLotRequest(BaseModel):
    lotCode: str = Field(min_length=1, max_length=64)
    quantity: int = Field(..., ge=1, le=10_000_000)
    expiry: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    cost: float = Field(..., ge=0, le=1_000_000_000)

class UpdateItemRequest(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=160)
    unit: str | None = Field(None, min_length=1, max_length=32)
    pack: int | None = Field(None, ge=1, le=10000)
    cost: float | None = Field(None, ge=0, le=1_000_000_000)
    moq: int | None = Field(None, ge=0, le=1_000_000)
    leadWeeks: int | None = Field(None, ge=1, le=8)
    reserve: int | None = Field(None, ge=0, le=100000)
    shelf: int | None = Field(None, ge=2, le=52)
    initialDemand: float | None = Field(None, ge=0, le=1_000_000)

class RecordTransactionRequest(BaseModel):
    lotCode: str = Field("AUTO", max_length=64)
    txDate: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    txType: Literal["nhập", "xuất sử dụng", "điều chuyển", "hoàn trả", "hủy"]
    quantity: int = Field(..., ge=1, le=10_000_000)
    note: str = Field("", max_length=500)

class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)

class ChangePasswordRequest(BaseModel):
    currentPassword: str = Field(min_length=1, max_length=256)
    newPassword: str = Field(min_length=8, max_length=256)

class CreateUserRequest(BaseModel):
    username: str = Field(pattern=USERNAME_PATTERN)
    displayName: str = Field(min_length=1, max_length=128)
    role: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=8, max_length=256)

class UpdateUserRequest(BaseModel):
    displayName: str | None = Field(None, min_length=1, max_length=128)
    role: str | None = Field(None, min_length=1, max_length=32)
    isActive: bool | None = None

class ResetPasswordRequest(BaseModel):
    newPassword: str = Field(min_length=8, max_length=256)

class BudgetOptimizeRequest(BaseModel):
    budgetCap: float = Field(..., gt=0, le=1_000_000_000_000)
    configurations: dict[str, Settings] = Field(default_factory=dict)
