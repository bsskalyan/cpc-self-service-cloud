"""
CPC Self-Service Cloud - FastAPI Backend

A self-service cloud platform for managing virtual machines in Proxmox
with automatic policy enforcement for resource allocation.

Endpoints:
- GET /: Health check
- GET /cluster/resources: Cluster status and resources
- GET /templates: Available VM templates
- GET /vm/list: List all VMs
- POST /vm/create: Create a new VM
"""
import os
import logging
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, status
from fastapi.responses import JSONResponse

from schemas import (
    VMCreateRequest, VMCreateResponse, VMListResponse, TemplateResponse,
    ClusterResponse, HealthCheck, ApprovalStatus, VMInfo, Template,
    PolicyCheckRequest, PolicyCheckResponse
)
from policy import AutoApprovalPolicy
from proxmox import ProxmoxClient

# Load environment variables from .env file
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(
    title="CPC Self-Service Cloud API",
    description="Self-service VM management with automatic policy enforcement",
    version="1.0.0"
)

# Initialize Proxmox client from environment variables
PROXMOX_URL = os.getenv('PROXMOX_URL', 'https://localhost:8006')
PROXMOX_TOKEN_ID = os.getenv('PROXMOX_TOKEN_ID', 'user@pam!token')
PROXMOX_TOKEN_SECRET = os.getenv('PROXMOX_TOKEN_SECRET', 'secret')
PROXMOX_NODE = os.getenv('PROXMOX_NODE', 'pve')
VERIFY_SSL = os.getenv('VERIFY_SSL', 'false').lower() == 'true'
TEMPLATE_ID = int(os.getenv('TEMPLATE_ID', '9000'))
PROXMOX_NETWORK_BRIDGE = os.getenv('PROXMOX_NETWORK_BRIDGE', '').strip() or None

# Initialize Proxmox client
try:
    proxmox = ProxmoxClient(
        url=PROXMOX_URL,
        token_id=PROXMOX_TOKEN_ID,
        token_secret=PROXMOX_TOKEN_SECRET,
        node=PROXMOX_NODE,
        verify_ssl=VERIFY_SSL,
        network_bridge=PROXMOX_NETWORK_BRIDGE
    )
    logger.info(f"Proxmox client initialized for node: {PROXMOX_NODE}")
except Exception as e:
    logger.error(f"Failed to initialize Proxmox client: {e}")
    proxmox = None


@app.get("/", response_model=HealthCheck)
async def health_check():
    """
    Health check endpoint.
    
    Returns:
        Health status of the API and Proxmox connection
    """
    if proxmox is None:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "unhealthy",
                "message": "Proxmox client not initialized"
            }
        )
    
    return {
        "status": "healthy",
        "message": "CPC Self-Service Cloud API is running"
    }


@app.get("/cluster/resources", response_model=ClusterResponse)
async def get_cluster_resources():
    """
    Get cluster resources and node status.
    
    Returns:
        Cluster resource information including nodes and storage
    """
    try:
        metrics = proxmox.get_cluster_metrics()
        return ClusterResponse(**metrics)
    
    except Exception as e:
        logger.error(f"Error fetching cluster resources: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch cluster resources: {str(e)}"
        )


@app.get("/templates", response_model=TemplateResponse)
async def get_templates():
    """
    Return a service catalog of available templates and offerings.

    - Ubuntu 24.04 VM (template_id=9000)
    - Windows VM (coming soon)
    - LXC Container (coming soon)
    """
    try:
        # Service catalog is returned from the API layer. Proxmox calls
        # remain inside `proxmox.py` when required; here we return a
        # curated catalog used by the frontend/service consumers.
        catalog = [
            {
                "name": "Ubuntu 24.04",
                "type": "vm",
                "description": "Ubuntu 24.04 LTS (cloud-init enabled)",
                "template_id": TEMPLATE_ID,
                "default_cpu": 1,
                "default_memory_mb": 2048,
                "default_disk_gb": 40,
                "approval_required": False
            },
            {
                "name": "Windows Server (coming soon)",
                "type": "vm",
                "description": "Windows VM support is coming soon",
                "template_id": None,
                "default_cpu": 2,
                "default_memory_mb": 4096,
                "default_disk_gb": 60,
                "approval_required": True
            },
            {
                "name": "LXC Container (coming soon)",
                "type": "lxc",
                "description": "LXC container support is coming soon",
                "template_id": None,
                "default_cpu": 1,
                "default_memory_mb": 1024,
                "default_disk_gb": 10,
                "approval_required": True
            }
        ]

        return {"templates": catalog}

    except Exception as e:
        logger.error(f"Error returning service catalog: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to return templates: {str(e)}"
        )


@app.get("/vm/list", response_model=VMListResponse)
async def list_vms():
    """
    Get list of all active VMs.
    
    Returns:
        List of VMs currently on the node
    """
    try:
        vms = proxmox.get_vms()
        
        # Format VM list response
        formatted_vms = []
        for vm in vms:
            formatted_vms.append(
                VMInfo(
                    vmid=vm.get('vmid'),
                    name=vm.get('name', 'unknown'),
                    status=vm.get('status', 'unknown'),
                    cpu=vm.get('cpus'),
                    memory=vm.get('maxmem'),
                    disk=vm.get('maxdisk')
                )
            )
        
        return {
            "vms": formatted_vms,
            "count": len(formatted_vms)
        }
    
    except Exception as e:
        logger.error(f"Error fetching VM list: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch VM list: {str(e)}"
        )


@app.post("/vm/create", response_model=VMCreateResponse)
async def create_vm(request: VMCreateRequest):
    """
    Create a new VM from template.
    
    Implements auto-approval policy:
    - CPU <= 2 cores: approved
    - Memory <= 4096 MB: approved
    - Disk <= 40 GB: approved
    - NICs <= 1: approved
    
    If any limit is exceeded, returns approval_required status.
    
    Args:
        request: VM creation request with CPU, memory, disk, NIC count
    
    Returns:
        VM creation response with status, VM ID, and any policy violations
    """
    try:
        # Perform policy check first using the same rules as /policy/check.
        policy_request = PolicyCheckRequest(
            cpu=request.cpu,
            memory_mb=request.memory,
            disk_gb=request.disk,
            nics=request.nics,
            os_type="linux"
        )
        policy_result = await policy_check(policy_request)

        if policy_result.approval_required:
            logger.info(
                f"VM creation request for '{request.name}' requires approval. "
                f"Violations: {', '.join(policy_result.reasons)}"
            )
            return VMCreateResponse(
                status=ApprovalStatus.APPROVAL_REQUIRED,
                name=request.name,
                message="VM creation requires manual approval due to policy violations",
                policy_violations=policy_result.reasons
            )

        logger.info(f"VM creation request for '{request.name}' is auto-approved")

        # Allocate the next available VM ID from Proxmox.
        new_vmid = proxmox.get_next_available_vmid()
        logger.info(f"Allocated VM ID: {new_vmid}")

        # Clone template VM (9000 is Ubuntu 24.04)
        logger.info(f"Cloning template VM {TEMPLATE_ID} to VM {new_vmid}")
        try:
            clone_task = proxmox.clone_vm(
                source_vmid=TEMPLATE_ID,
                target_vmid=new_vmid,
                target_name=request.name,
                full_clone=True
            )
            logger.info(f"Clone task started: {clone_task}")
            proxmox.wait_for_task(clone_task)
            logger.info(f"Clone completed for VM {new_vmid}")
        except Exception as clone_error:
            clone_msg = str(clone_error)
            logger.error(f"VM clone failed for VM {new_vmid}: {clone_msg}")
            if "sdn.use" in clone_msg.lower() or "sdn" in clone_msg.lower() or "vmbr0" in clone_msg.lower():
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=(
                        f"VM clone failed for VM {new_vmid} because the API token lacks SDN permissions or the "
                        "template uses an SDN-managed bridge (e.g. vmbr0). Use a token with SDN.Use permission or a non-SDN template."
                    )
                )

            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=(
                    f"VM clone failed for VM {new_vmid}: {clone_msg}"
                )
            )

        # Configure VM resources (CPU and memory)
        logger.info(f"Configuring VM {new_vmid} resources: {request.cpu} cores, {request.memory}MB RAM")
        proxmox.set_vm_resources(
            vmid=new_vmid,
            cores=request.cpu,
            memory=request.memory
        )
        logger.info(f"Config completed for VM {new_vmid}")

        # Configure cloud-init
        logger.info(f"Configuring VM {new_vmid} cloud-init")
        proxmox.set_vm_cloud_init(
            vmid=new_vmid,
            username="ubuntu",
            password="ubuntu123",
            dhcp=True
        )
        logger.info(f"Cloud-init completed for VM {new_vmid}")

        # Resize disk scsi0
        logger.info(f"Resizing VM {new_vmid} disk scsi0 to {request.disk}G")
        proxmox.resize_disk(vmid=new_vmid, disk='scsi0', size=f"{request.disk}G")
        logger.info(f"Resize completed for VM {new_vmid}")

        # Start the VM and wait for it to complete
        logger.info(f"Starting VM {new_vmid}")
        start_task = proxmox.start_vm(vmid=new_vmid)
        logger.info(f"VM start task initiated: {start_task}")
        proxmox.wait_for_task(start_task)
        logger.info(f"Start completed for VM {new_vmid}")

        logger.info(f"VM {new_vmid} ({request.name}) created successfully")
        return VMCreateResponse(
            status=ApprovalStatus.APPROVED,
            vmid=new_vmid,
            name=request.name,
            message=f"VM '{request.name}' (ID: {new_vmid}) created and started successfully"
        )
    
    except Exception as e:
        error_message = str(e)
        logger.error(f"Error creating VM {new_vmid if 'new_vmid' in locals() else 'unknown'}: {error_message}")
        return VMCreateResponse(
            status=ApprovalStatus.FAILED,
            vmid=new_vmid if 'new_vmid' in locals() else None,
            name=request.name,
            message=f"VM creation failed for {'VM ' + str(new_vmid) if 'new_vmid' in locals() else 'the VM'}: {error_message}",
            partial_status=error_message
        )


@app.post("/policy/check", response_model=PolicyCheckResponse)
async def policy_check(request: PolicyCheckRequest):
    """
    Check a requested VM definition against the auto-approval policy.
    """
    reasons: list[str] = []
    os_type = request.os_type.strip().lower()

    if os_type == "windows":
        reasons.append("Windows VM requires approval")

    if request.cpu > AutoApprovalPolicy.MAX_CPU:
        reasons.append(f"CPU {request.cpu} exceeds maximum of {AutoApprovalPolicy.MAX_CPU}")

    if request.memory_mb > AutoApprovalPolicy.MAX_MEMORY_MB:
        reasons.append(
            f"Memory {request.memory_mb}MB exceeds maximum of {AutoApprovalPolicy.MAX_MEMORY_MB}MB"
        )

    if request.disk_gb > AutoApprovalPolicy.MAX_DISK_GB:
        reasons.append(
            f"Disk {request.disk_gb}GB exceeds maximum of {AutoApprovalPolicy.MAX_DISK_GB}GB"
        )

    if request.nics > AutoApprovalPolicy.MAX_NICS:
        reasons.append(
            f"NICs {request.nics} exceeds maximum of {AutoApprovalPolicy.MAX_NICS}"
        )

    return PolicyCheckResponse(
        approval_required=len(reasons) > 0,
        reasons=reasons
    )


@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    """Global exception handler."""
    logger.error(f"Unhandled exception: {exc}")
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error"}
    )


if __name__ == "__main__":
    # Run with: uvicorn main:app --reload --host 0.0.0.0 --port 8000
    import uvicorn
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8000,
        log_level="info"
    )
