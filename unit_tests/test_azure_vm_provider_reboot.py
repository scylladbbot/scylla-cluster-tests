import logging
from uuid import uuid4
from unittest.mock import MagicMock, patch

import pytest

from sdcm.provision.azure.virtual_machine_provider import VirtualMachineProvider
from sdcm.provision.provisioner import PricingModel
from sdcm.sct_runner import AzureSctRunner
from sdcm.provision import AzureProvisioner
from sdcm.utils.decorators import retrying


@pytest.fixture
def provider():
    provider = VirtualMachineProvider(
        _resource_group_name="test-rg",
        _region="eastus",
        _az="1",
        _azure_service=MagicMock(),
    )
    provider._cache = {"vm1": MagicMock(name="vm1")}
    return provider


@patch("sdcm.provision.azure.virtual_machine_provider.time.sleep")
@patch("sdcm.provision.azure.virtual_machine_provider.VirtualMachineProvider.run_command")
def test_reboot_soft_success(mock_run_command, mock_sleep, provider):
    provider._azure_service.compute.virtual_machines.instance_view.return_value.statuses = [
        MagicMock(display_status="VM running")
    ]
    provider.reboot("vm1", wait=True, hard=False)
    mock_run_command.assert_called_once_with("vm1", "reboot -f")
    provider._azure_service.compute.virtual_machines.begin_restart.assert_not_called()


@patch(
    "sdcm.provision.azure.virtual_machine_provider.VirtualMachineProvider.run_command", side_effect=Exception("fail")
)
def test_reboot_fallback_to_sdk(mock_run_command, provider):
    mock_task = MagicMock()
    provider._azure_service.compute.virtual_machines.begin_restart.return_value = mock_task
    provider._azure_service.compute.virtual_machines.instance_view.return_value.statuses = [
        MagicMock(display_status="VM running")
    ]
    provider.reboot("vm1", wait=True, hard=True)
    provider._azure_service.compute.virtual_machines.begin_restart.assert_called_once_with("test-rg", vm_name="vm1")
    mock_task.wait.assert_called_once()


@patch("sdcm.provision.azure.virtual_machine_provider.VirtualMachineProvider.run_command")
def test_reboot_no_wait(mock_run_command, provider):
    provider.reboot("vm1", wait=False, hard=False)
    mock_run_command.assert_called_once_with("vm1", "reboot -f")
    provider._azure_service.compute.virtual_machines.begin_restart.assert_not_called()


def test_poll_logs_provisioning_state_at_info(provider, caplog):
    """Each poll of a VM that is still creating shows its state in the console (SCT-1287)."""
    provider._azure_service.compute.virtual_machines.get.return_value = MagicMock(
        provisioning_state="Creating",
        instance_view=MagicMock(statuses=[MagicMock(code="ProvisioningState/creating", display_status="Creating")]),
    )
    with caplog.at_level(logging.INFO, logger="sdcm.provision.azure.virtual_machine_provider"):
        assert provider._poll_provisioned_vm("vm1", PricingModel.ON_DEMAND) is None

    assert (
        "VM vm1 provisioning state: Creating, instance state: ProvisioningState/creating: Creating" in caplog.messages
    )


@pytest.fixture
def azure_vm():
    """
    Fixture to provision a real Azure VM using AzureSctRunner and clean it up after the test.
    Yields (vm_name, resource_group, region, az, instance, provider)
    """
    region = "eastus"
    az = "1"
    test_id = str(uuid4())
    test_name = "reboot-integration"
    test_duration = 30  # minutes

    runner = AzureSctRunner(region_name=region, availability_zone=az, params=None)
    instance = runner.create_instance(
        test_id=test_id,
        test_name=test_name,
        test_duration=test_duration,
    )
    assert instance is not None, "Failed to provision Azure VM for integration test."

    vm_name = instance.name if hasattr(instance, "name") else instance.vm_name
    provisioner = AzureProvisioner.discover_regions(test_id=test_id)
    resource_group = provisioner[0]._resource_group_name

    try:
        yield vm_name, resource_group, region, az, instance, provisioner[0]
    finally:
        provisioner[0].cleanup(wait=True)


@pytest.mark.integration
@pytest.mark.provisioning
def test_reboot_integration(azure_vm):
    """
    Integration test: Provision a real Azure VM using AzureSctRunner, reboot it, and verify it comes back online.
    Requires valid Azure credentials and may incur cloud costs.
    """
    vm_name, resource_group, region, az, instance, provisioner = azure_vm
    provisioner.reboot_instance(vm_name, wait=True, hard=False)

    @retrying(
        n=5,
        sleep_time=5,
        allowed_exceptions=(AssertionError,),
        message="Waiting for node to come back up after reboot.",
    )
    def wait_for_node_up():
        statuses = provisioner._azure_service.compute.virtual_machines.instance_view(resource_group, vm_name).statuses
        assert any(s.display_status == "VM running" for s in statuses), "Node did not come back up after reboot."

    wait_for_node_up()
