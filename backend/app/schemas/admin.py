"""Pydantic request schemas for the Enterprise Operations Console API."""

from typing import Any, Literal
from pydantic import BaseModel, Field


class StrategyCreate(BaseModel):
    name: str
    code: str


class StrategyDryRunRequest(BaseModel):
    code: str
    pair: str = "EURUSD"
    timeframe: str = "H1"
    use_live_candles: bool = False
    config: dict[str, Any] = Field(default_factory=dict)


class StrategyToggleRequest(BaseModel):
    enabled: bool
    reason: str = ""


class PlatformSettingsUpdate(BaseModel):
    maintenance_mode: bool | None = None
    kill_switch_active: bool | None = None
    global_max_lot: float | None = Field(default=None, ge=0.01, le=100.0)
    plan_limits: dict[str, int] | None = None
    announcement_enabled: bool | None = None
    announcement_level: Literal["info", "warn", "critical"] | None = None
    announcement_text: str | None = Field(default=None, max_length=400)
    reason: str = ""


class KillSwitchRequest(BaseModel):
    active: bool
    confirm_text: str = ""
    reason: str = ""


class UserPlanUpdate(BaseModel):
    plan: Literal["free", "pro", "elite"]
    reason: str = ""


class UserRoleUpdate(BaseModel):
    role: Literal["user", "admin", "superadmin"]
    reason: str = ""


class UserSuspendRequest(BaseModel):
    suspended: bool
    reason: str = ""


class AdminLicenseIssueRequest(BaseModel):
    plan: Literal["pro", "elite"] = "pro"
    target_email: str = ""
    reason: str = ""


class AdminLicenseRevokeRequest(BaseModel):
    reason: str = ""


class BotForceStopRequest(BaseModel):
    reason: str = ""
