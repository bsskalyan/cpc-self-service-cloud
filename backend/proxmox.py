"""
Proxmox API client for interacting with Proxmox VE clusters.

This module provides a wrapper around the Proxmox REST API, handling
authentication, SSL verification, and VM operations.
"""
import requests
import time
from typing import Dict, List, Any, Optional
import logging

logger = logging.getLogger(__name__)


class ProxmoxClient:
    """
    Client for interacting with Proxmox VE API.
    
    Handles API authentication using token-based auth and provides methods
    for querying and managing VMs.
    """
    
    def __init__(
        self,
        url: str,
        token_id: str,
        token_secret: str,
        node: str,
        verify_ssl: bool = False,
        network_bridge: Optional[str] = None
    ):
        """
        Initialize Proxmox client.
        
        Args:
            url: Proxmox API URL (e.g., https://proxmox.example.com:8006)
            token_id: API token ID (format: user@pam!tokenname)
            token_secret: API token secret
            node: Default Proxmox node name (e.g., 'pve')
            verify_ssl: Whether to verify SSL certificates (default: False)
        """
        self.url = url.rstrip('/')
        self.node = node
        self.verify_ssl = verify_ssl
        self.network_bridge = network_bridge
        
        # Set up authentication header (format required by Proxmox API)
        # Correct format: PVEAPIToken=<token_id>=<token_secret>
        self.headers = {
            'Authorization': f'PVEAPIToken={token_id}={token_secret}',
            'Content-Type': 'application/x-www-form-urlencoded'
        }
        
        # Disable SSL warnings if verification is disabled
        if not verify_ssl:
            import urllib3
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    
    def _request(
        self,
        method: str,
        endpoint: str,
        data: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Make HTTP request to Proxmox API.
        
        Args:
            method: HTTP method (GET, POST, PUT, DELETE)
            endpoint: API endpoint (without /api2/json prefix)
            data: Request body data
            params: Query parameters
        
        Returns:
            Response data from API
        
        Raises:
            Exception: If API request fails
        """
        url = f"{self.url}/api2/json{endpoint}"
        
        try:
            # Log a masked Authorization header for debugging (do NOT log secrets)
            auth_header = self.headers.get('Authorization', '')
            try:
                import re
                masked_auth = re.sub(r"(PVEAPIToken=[^=]+=).+", r"\1****", auth_header)
            except Exception:
                masked_auth = auth_header[:8] + '...'
            logger.debug(f"Proxmox request {method} {url} headers={masked_auth}")

            response = requests.request(
                method=method,
                url=url,
                headers=self.headers,
                data=data,
                params=params,
                verify=self.verify_ssl,
                timeout=30
            )

            # Raise for HTTP errors to capture status and body
            try:
                response.raise_for_status()
            except requests.exceptions.HTTPError as http_err:
                # Include response body for easier debugging (safe to show non-secret error)
                body = response.text if response is not None else ''
                logger.error(f"Proxmox API HTTP error {response.status_code}: {body}")
                raise Exception(f"Proxmox API error: {response.status_code} {body}")

            # Return response data
            result = response.json()
            if isinstance(result, dict):
                return result.get('data', result)
            return result

        except requests.exceptions.RequestException as e:
            logger.error(f"Proxmox API request failed: {e}")
            raise Exception(f"Proxmox API error: {str(e)}")

    def _normalize_result(self, result: Any) -> Any:
        """
        Normalize results from Proxmox API methods.
        """
        if isinstance(result, dict):
            return result.get('data', result)
        return result or 'ok'

    def get_cluster_resources(self) -> List[Dict[str, Any]]:
        """
        Get cluster resources and node status.
        
        Returns:
            List of cluster resources
        """
        return self._request('GET', '/cluster/resources')

    def get_cluster_metrics(self) -> Dict[str, Any]:
        """
        Build clean cloud-style cluster metrics from Proxmox resource data.

        Returns:
            Aggregated CPU, memory, storage, and VM counts for the cluster
        """
        resources = self.get_cluster_resources()
        vms = self.get_vms()
        templates = self.get_templates()

        cpu_total = 0.0
        cpu_used = 0.0
        memory_total = 0.0
        memory_used = 0.0
        storage_total = 0.0
        storage_used = 0.0

        for resource in resources:
            # CPU is exposed as a node-level utilization percentage.
            max_cpu = resource.get('maxcpu')
            cpu_percent = resource.get('cpu')
            if isinstance(max_cpu, (int, float)) and max_cpu > 0:
                cpu_total += float(max_cpu)
                if isinstance(cpu_percent, (int, float)):
                    cpu_used += float(max_cpu) * (float(cpu_percent) / 100.0)

            # Memory and storage are reported in bytes.
            max_mem = resource.get('maxmem')
            used_mem = resource.get('mem')
            if isinstance(max_mem, (int, float)) and max_mem > 0:
                memory_total += float(max_mem)
            if isinstance(used_mem, (int, float)):
                memory_used += float(used_mem)

            max_disk = resource.get('maxdisk')
            used_disk = resource.get('disk')
            if isinstance(max_disk, (int, float)) and max_disk > 0:
                storage_total += float(max_disk)
            if isinstance(used_disk, (int, float)):
                storage_used += float(used_disk)

        running_vms = 0
        stopped_vms = 0
        for vm in vms:
            status = str(vm.get('status', '')).lower()
            if status in {'running', 'started', 'online'}:
                running_vms += 1
            else:
                stopped_vms += 1

        def to_gb(value_bytes: float) -> float:
            return round(value_bytes / (1024 ** 3), 2)

        def utilization_percent(used: float, total: float) -> float:
            if total <= 0:
                return 0.0
            return round((used / total) * 100, 2)

        return {
            "cpu": {
                "total": round(cpu_total, 2),
                "used": round(cpu_used, 2),
                "free": round(max(cpu_total - cpu_used, 0.0), 2),
                "utilization_percent": utilization_percent(cpu_used, cpu_total)
            },
            "memory": {
                "total_gb": to_gb(memory_total),
                "used_gb": to_gb(memory_used),
                "free_gb": round(max(to_gb(memory_total) - to_gb(memory_used), 0.0), 2),
                "utilization_percent": utilization_percent(memory_used, memory_total)
            },
            "storage": {
                "total_gb": to_gb(storage_total),
                "used_gb": to_gb(storage_used),
                "free_gb": round(max(to_gb(storage_total) - to_gb(storage_used), 0.0), 2),
                "utilization_percent": utilization_percent(storage_used, storage_total)
            },
            "running_vms": running_vms,
            "stopped_vms": stopped_vms,
            "templates": len(templates)
        }
    
    def get_templates(self) -> List[Dict[str, Any]]:
        """
        Get list of VM templates from all nodes.
        
        Returns:
            List of template VMs
        """
        vms = self._request('GET', f'/nodes/{self.node}/qemu')
        
        # Filter for templates (VMs with 'template' status = 1)
        templates = [vm for vm in vms if vm.get('template') == 1]
        
        return templates
    
    def get_vms(self) -> List[Dict[str, Any]]:
        """
        Get list of all VMs on the node (excluding templates).
        
        Returns:
            List of VMs
        """
        vms = self._request('GET', f'/nodes/{self.node}/qemu')
        
        # Filter out templates
        active_vms = [vm for vm in vms if vm.get('template') != 1]
        
        return active_vms
    
    def get_vm_status(self, vmid: int) -> Dict[str, Any]:
        """
        Get status of a specific VM.
        
        Args:
            vmid: VM ID
        
        Returns:
            VM status information
        """
        return self._request('GET', f'/nodes/{self.node}/qemu/{vmid}/status/current')
    
    def _get_used_vmids(self) -> set[int]:
        """Return a set of used VMIDs on the configured node."""
        vms = self._request('GET', f'/nodes/{self.node}/qemu')
        used = {
            int(vm['vmid']) for vm in vms
            if isinstance(vm.get('vmid'), int) or (isinstance(vm.get('vmid'), str) and vm.get('vmid').isdigit())
        }
        return used

    def get_next_available_vmid(self) -> int:
        """
        Get the next available VM ID from Proxmox.
        """
        result = self._request('GET', '/cluster/nextid')
        if isinstance(result, dict):
            return int(result.get('vmid', 0))
        return int(result)

    def get_next_available_vmid_in_range(self, start: int, end: int) -> int:
        """
        Get the next available VM ID within a specific inclusive range.
        """
        used = self._get_used_vmids()
        for vmid in range(start, end + 1):
            if vmid not in used:
                return vmid
        raise Exception(f"No available VM IDs in range {start}-{end}")

    def get_task_status(self, upid: str) -> Dict[str, Any]:
        """Get status information for a Proxmox async task."""
        return self._request('GET', f'/nodes/{self.node}/tasks/{upid}/status')

    def wait_for_task(self, upid: str, timeout: int = 300, poll_interval: int = 2) -> Dict[str, Any]:
        """Poll a Proxmox task until it completes or times out."""
        start = time.time()
        while True:
            task_status = self.get_task_status(upid)
            status = str(task_status.get('status', '')).lower()
            exitstatus = str(task_status.get('exitstatus', '')).lower()

            if status in {'stopped', 'paused', 'failed', 'ok', 'error'}:
                if exitstatus in {'ok', 'success', 'completed', 'none', ''} and status in {'stopped', 'ok'}:
                    return task_status
                raise Exception(
                    f"Task {upid} failed: status={status}, exitstatus={exitstatus}"
                )

            if time.time() - start > timeout:
                raise Exception(f"Task {upid} timed out after {timeout} seconds")

            time.sleep(poll_interval)

    def resize_disk(self, vmid: int, disk: str, size: str) -> Any:
        """Resize a disk on a VM."""
        data = {
            'disk': disk,
            'size': size
        }
        result = self._request(
            'PUT',
            f'/nodes/{self.node}/qemu/{vmid}/resize',
            data=data
        )
        return self._normalize_result(result)
    
    def clone_vm(
        self,
        source_vmid: int,
        target_vmid: int,
        target_name: str,
        full_clone: bool = True
    ) -> str:
        """
        Clone a VM from a template.
        
        Args:
            source_vmid: Source template VM ID
            target_vmid: Target VM ID for the new VM
            target_name: Name for the new VM
            full_clone: Whether to do a full clone (default: True)
        
        Returns:
            Task ID for the clone operation
        """
        data = {
            'newid': target_vmid,
            'name': target_name,
            'full': 1 if full_clone else 0
        }
        
        result = self._request(
            'POST',
            f'/nodes/{self.node}/qemu/{source_vmid}/clone',
            data=data
        )
        
        # Proxmox returns upid (unique process ID) for async tasks
        return self._normalize_result(result)
    
    def set_vm_resources(
        self,
        vmid: int,
        cores: Optional[int] = None,
        memory: Optional[int] = None,
        disk_size: Optional[int] = None
    ) -> str:
        """
        Configure VM resources (CPU, memory, disk).
        
        Args:
            vmid: VM ID
            cores: Number of CPU cores
            memory: Memory in MB
            disk_size: Disk size in GB (for unused disk resize)
        
        Returns:
            Task ID for the configuration
        """
        data = {}
        
        if cores is not None:
            data['cores'] = cores
        
        if memory is not None:
            data['memory'] = memory
        
        # Note: Disk resize is typically done via IDE/SCSI disk configuration
        # For cloud-init enabled templates, disk resize may happen automatically
        
        result = self._request(
            'PUT',
            f'/nodes/{self.node}/qemu/{vmid}/config',
            data=data
        )
        
        return self._normalize_result(result)

    def set_vm_cloud_init(
        self,
        vmid: int,
        username: Optional[str] = None,
        password: Optional[str] = None,
        dhcp: bool = True
    ) -> str:
        """
        Configure cloud-init settings for a VM.
        """
        data = {}
        if username is not None:
            data['ciuser'] = username
        if password is not None:
            data['cipassword'] = password
        if dhcp:
            data['ipconfig0'] = 'ip=dhcp'

        result = self._request(
            'PUT',
            f'/nodes/{self.node}/qemu/{vmid}/config',
            data=data
        )
        return self._normalize_result(result)

    def set_vm_network(
        self,
        vmid: int,
        nics: int = 1,
        dhcp: bool = True
    ) -> str:
        """
        Configure VM network interfaces.
        
        Args:
            vmid: VM ID
            nics: Number of network interfaces
            dhcp: Whether to use DHCP (default: True)
        
        Returns:
            Task ID for the configuration
        """
        if not self.network_bridge:
            logger.info(
                "No PROXMOX_NETWORK_BRIDGE configured; skipping explicit VM network reconfiguration."
            )
            return 'skipped'

        data = {}
        
        # Configure network interfaces (up to the requested count)
        for i in range(nics):
            nic_id = i  # net0, net1, etc. are indexed starting at 0
            data[f'net{nic_id}'] = f'virtio,bridge={self.network_bridge}'
        
        result = self._request(
            'PUT',
            f'/nodes/{self.node}/qemu/{vmid}/config',
            data=data
        )
        
        return self._normalize_result(result)
    
    def start_vm(self, vmid: int) -> str:
        """
        Start a VM.
        
        Args:
            vmid: VM ID
        
        Returns:
            Task ID for the start operation
        """
        result = self._request(
            'POST',
            f'/nodes/{self.node}/qemu/{vmid}/status/start'
        )
        
        return self._normalize_result(result)
    
    def stop_vm(self, vmid: int) -> str:
        """
        Stop a VM.
        
        Args:
            vmid: VM ID
        
        Returns:
            Task ID for the stop operation
        """
        result = self._request(
            'POST',
            f'/nodes/{self.node}/qemu/{vmid}/status/stop'
        )
        
        return self._normalize_result(result)
    
    def delete_vm(self, vmid: int) -> str:
        """
        Delete a VM.
        
        Args:
            vmid: VM ID
        
        Returns:
            Task ID for the delete operation
        """
        result = self._request(
            'DELETE',
            f'/nodes/{self.node}/qemu/{vmid}'
        )
        
        return self._normalize_result(result)
