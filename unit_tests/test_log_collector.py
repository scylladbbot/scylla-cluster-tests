# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation; either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
#
# See LICENSE for more details.
#
# Copyright (c) 2022 ScyllaDB

import uuid
from unittest.mock import MagicMock, patch

import pytest
import requests

from sdcm.logcollector import Collector, GrafanaScreenShot, MonitoringStack
from sdcm.provision import provisioner_factory
from unit_tests.lib.fake_resources import prepare_fake_region


@pytest.fixture(scope="session")
def test_id():
    return f"{str(uuid.uuid4())}"


def test_create_collecting_nodes(test_id, tmp_path_factory):
    test_dir = tmp_path_factory.mktemp("log-collector")
    prepare_fake_region(test_id, "region_1", n_db_nodes=3, n_loaders=2, n_monitor_nodes=1)
    collector = Collector(
        test_id=test_id, test_dir=test_dir, params={"cluster_backend": "fake", "use_cloud_manager": False}
    )
    collector.create_collecting_nodes()
    provisioner = provisioner_factory.discover_provisioners(backend="fake", test_id=test_id)[0]

    db_nodes = [v_m for v_m in provisioner.list_instances() if v_m.tags.get("NodeType") == "scylla-db"]
    assert len(collector.db_cluster) == len(db_nodes)
    for collecting_node, v_m in zip(collector.db_cluster, db_nodes):
        assert collecting_node.name == v_m.name

    loader_nodes = [v_m for v_m in provisioner.list_instances() if v_m.tags.get("NodeType") == "loader"]
    assert len(collector.loader_set) == len(loader_nodes)
    for collecting_node, v_m in zip(collector.loader_set, loader_nodes):
        assert collecting_node.name == v_m.name

    monitor_nodes = [v_m for v_m in provisioner.list_instances() if v_m.tags.get("NodeType") == "monitor"]
    assert len(collector.monitor_set) == len(monitor_nodes)
    for collecting_node, v_m in zip(collector.monitor_set, monitor_nodes):
        assert collecting_node.name == v_m.name


def test_create_collecting_nodes_without_public_ip_uses_private_ip(tmp_path_factory):
    """Monitors on GCE, Azure and OCI have no public IP; Grafana must be reached on the private one."""
    test_id = str(uuid.uuid4())
    test_dir = tmp_path_factory.mktemp("log-collector-private-ip")
    prepare_fake_region(test_id, "region_1", n_db_nodes=1, n_loaders=1, n_monitor_nodes=1)
    collector = Collector(
        test_id=test_id, test_dir=test_dir, params={"cluster_backend": "fake", "use_cloud_manager": False}
    )
    provisioner = provisioner_factory.discover_provisioners(backend="fake", test_id=test_id)[0]
    for v_m in provisioner.list_instances():
        v_m.public_ip_address = None

    collector.create_collecting_nodes()

    assert collector.monitor_set
    for node in collector.monitor_set:
        assert node.grafana_address == node.ssh_login_info["hostname"] == "10.10.10.10"


def test_grafana_screenshot_requests_kiosk_with_a_value(tmp_path):
    """A bare `kiosk` reaches Grafana's page as `kiosk=` (Grafana >= 13.3.1) and shows the menu; send kiosk=true."""
    session = MagicMock()
    session.get.return_value.__enter__.return_value.iter_content.return_value = [b"png"]
    node = MagicMock(grafana_address="10.0.0.5")
    node.name = "monitor-node-1"
    entity = GrafanaScreenShot(name="grafana-screenshot")

    with (
        patch.object(GrafanaScreenShot, "get_version", return_value="4.17.3"),
        patch.object(MonitoringStack, "get_dashboard_by_title", return_value={"url": "/d/overview/overview"}),
        patch("sdcm.logcollector._create_retry_session", return_value=session),
    ):
        screenshots = entity.get_grafana_screenshot(node, str(tmp_path))

    assert len(screenshots) == len(GrafanaScreenShot.base_grafana_dashboards)
    for call in session.get.call_args_list:
        url = requests.Request("GET", call.args[0], params=call.kwargs["params"]).prepare().url
        assert "&kiosk=true" in url, url
