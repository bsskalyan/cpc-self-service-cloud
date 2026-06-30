"""
Auto-approval policy enforcement for VM creation requests.

This module implements the policy rules that automatically approve or reject
VM creation requests based on resource constraints.
"""
from typing import List, Tuple


class AutoApprovalPolicy:
    """
    Enforces auto-approval policy for VM creation requests.
    
    Policy Rules (Auto-Approve if all conditions met):
    - CPU <= 2 cores
    - Memory <= 4096 MB
    - Disk <= 40 GB
    - NICs <= 1
    
    If any limit is exceeded, the request requires manual approval.
    """
    
    # Policy limits
    MAX_CPU = 2
    MAX_MEMORY_MB = 4096
    MAX_DISK_GB = 40
    MAX_NICS = 1
    
    @staticmethod
    def check_approval(
        cpu: int,
        memory: int,
        disk: int,
        nics: int
    ) -> Tuple[bool, List[str]]:
        """
        Check if a VM creation request meets the auto-approval policy.
        
        Args:
            cpu: Number of CPU cores requested
            memory: Memory requested in MB
            disk: Disk size requested in GB
            nics: Number of network interfaces requested
        
        Returns:
            Tuple of (is_approved, violations)
            - is_approved: True if request meets all policy requirements
            - violations: List of policy violations (empty if approved)
        """
        violations = []
        
        # Check CPU
        if cpu > AutoApprovalPolicy.MAX_CPU:
            violations.append(
                f"CPU {cpu} exceeds maximum of {AutoApprovalPolicy.MAX_CPU}"
            )
        
        # Check Memory
        if memory > AutoApprovalPolicy.MAX_MEMORY_MB:
            violations.append(
                f"Memory {memory}MB exceeds maximum of {AutoApprovalPolicy.MAX_MEMORY_MB}MB"
            )
        
        # Check Disk
        if disk > AutoApprovalPolicy.MAX_DISK_GB:
            violations.append(
                f"Disk {disk}GB exceeds maximum of {AutoApprovalPolicy.MAX_DISK_GB}GB"
            )
        
        # Check NICs
        if nics > AutoApprovalPolicy.MAX_NICS:
            violations.append(
                f"NICs {nics} exceeds maximum of {AutoApprovalPolicy.MAX_NICS}"
            )
        
        # Approved if no violations
        is_approved = len(violations) == 0
        
        return is_approved, violations
