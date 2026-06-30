"""
Pydantic schemas for API requests and responses.
"""
from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, List, Dict, Any
from enum import Enum


class ApprovalStatus(str, Enum):
    """Approval status for VM creation requests."""
    APPROVED = "approved"
    APPROVAL_REQUIRED = "approval_required"
    FAILED = "failed"


class VMCreateRequest(BaseModel):
    """Schema for VM creation request."""
    name: str = Field(..., description="VM hostname")
    cpu: int = Field(..., ge=1, le=128, description="Number of CPU cores")
    memory: int = Field(..., ge=256, le=131072, description="Memory in MB")
    disk: int = Field(..., ge=10, le=500, description="Disk size in GB")
    nics: int = Field(default=1, ge=1, le=10, description="Number of network interfaces")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "web-server-01",
                "cpu": 2,
                "memory": 2048,
                "disk": 40,
                "nics": 1
            }
        }
    )


class VMCreateResponse(BaseModel):
    """Schema for VM creation response."""
    status: ApprovalStatus
    vmid: Optional[int] = None
    name: Optional[str] = None
    message: str
    partial_status: Optional[str] = None
    policy_violations: Optional[List[str]] = None

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "status": "approved",
                "vmid": 100,
                "name": "web-server-01",
                "message": "VM created successfully",
                "policy_violations": None
            }
        }
    )


class VMInfo(BaseModel):
    """Schema for VM information."""
    vmid: int
    name: str
    status: str
    cpu: Optional[int] = None
    memory: Optional[int] = None
    disk: Optional[int] = None


class VMListResponse(BaseModel):
    """Schema for VM list response."""
    vms: List[VMInfo]
    count: int


class Template(BaseModel):
    """Schema for template information."""
    vmid: int
    name: str
    description: Optional[str] = None


class ServiceTemplate(BaseModel):
    """Service catalog entry for a template or offering."""
    name: str
    type: str
    description: Optional[str] = None
    template_id: Optional[int] = None
    default_cpu: int
    default_memory_mb: int
    default_disk_gb: int
    approval_required: bool


class TemplateResponse(BaseModel):
    """Schema for service catalog response."""
    templates: List[ServiceTemplate]


class PolicyCheckRequest(BaseModel):
    """Schema for policy check request."""
    cpu: int = Field(..., ge=1, description="Number of CPU cores requested")
    memory_mb: int = Field(..., ge=256, description="Memory requested in MB")
    disk_gb: int = Field(..., ge=1, description="Disk size requested in GB")
    nics: int = Field(..., ge=1, description="Number of network interfaces")
    os_type: str = Field(..., description="Operating system type (linux, windows, container)")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "cpu": 2,
                "memory_mb": 2048,
                "disk_gb": 40,
                "nics": 1,
                "os_type": "linux"
            }
        }
    )


class PolicyCheckResponse(BaseModel):
    """Schema for policy check response."""
    approval_required: bool
    reasons: List[str]


class CpuMetrics(BaseModel):
    """CPU capacity and utilization summary."""
    total: float
    used: float
    free: float
    utilization_percent: float


class CapacityMetrics(BaseModel):
    """Memory or storage capacity summary in GB."""
    total_gb: float
    used_gb: float
    free_gb: float
    utilization_percent: float


class ClusterResponse(BaseModel):
    """Schema for cluster resources response."""
    cpu: CpuMetrics
    memory: CapacityMetrics
    storage: CapacityMetrics
    running_vms: int
    stopped_vms: int
    templates: int


class HealthCheck(BaseModel):
    """Schema for health check response."""
    status: str
    message: str
