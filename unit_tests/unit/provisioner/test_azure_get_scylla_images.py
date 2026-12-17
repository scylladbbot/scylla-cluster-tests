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


import json
import logging

import pytest

from sdcm.provision.azure.utils import (
    gallery_branch_of_build,
    get_arch_from_azure_instance_type,
    get_image_tags,
    get_scylla_images,
    get_scylla_images_private_galleries,
)
from sdcm.utils.azure_utils import AzureService
<<<<<<< HEAD
||||||| parent of 3d7b797cc (fix(azure): find release builds in their branch's gallery images)
from sdcm.utils.metaclasses import Singleton
=======
from sdcm.utils.metaclasses import Singleton
from sdcm.utils.version_utils import parse_scylla_version_tag
>>>>>>> 3d7b797cc (fix(azure): find release builds in their branch's gallery images)
from sdcm.utils.vm_arch import VmArch
from unit_tests.unit.provisioner.fake_azure_service import FakeAzureService


@pytest.fixture
def azure_service(test_data_dir):
    return FakeAzureService(test_data_dir)


def test_can_get_scylla_images_based_on_branch(azure_service):
    images = get_scylla_images("master:latest", "eastus", azure_service=azure_service)
    assert images[0].name == "2026.0108.151759"
    assert len(images) == 1


@pytest.mark.parametrize("sha, expected_names", [("abc1234", ["2026.0108.151759"]), ("0000000", [])])
def test_can_get_scylla_images_based_on_branch_scylla_sha(azure_service, sha, expected_names):
    images = get_scylla_images(f"master:{sha}", "eastus", azure_service=azure_service)
    assert [image.name for image in images] == expected_names


def test_can_get_scylla_images_based_on_branch_arm64(azure_service):
    images = get_scylla_images("master:latest", "eastus", azure_service=azure_service, arch=VmArch.ARM)
    assert images[0].name == "2026.0108.145545"
    assert len(images) == 1


def test_private_gallery_falls_back_to_old_naming(azure_service):
    images = get_scylla_images_private_galleries("2024.2:latest", "eastus", azure_service=azure_service)
    assert len(images) == 1
    assert images[0].name == "2024.1201.120000"


def test_private_gallery_fallback_returns_empty_for_nonexistent_branch(azure_service):
    images = get_scylla_images_private_galleries("nonexistent:latest", "eastus", azure_service=azure_service)
    assert images == []


@pytest.mark.parametrize(
    "scylla_version, expected_name",
    [
        pytest.param("2026.1.18-0.20261213.897799b69020", "2026.1215.110228", id="release-branch-old-naming"),
        pytest.param("2026.4.1-0.20261204.2699deb1d826", "2026.1213.150256", id="release-branch-arch-naming"),
        pytest.param("2026.1.0~dev-0.20260101.0123456789ab", "2026.0101.100000", id="dev-build-on-master"),
        pytest.param("2026.1.0-0.20260108.abc1234567ef", "2026.0108.151759", id="outside-its-branch"),
    ],
)
def test_can_get_scylla_images_based_on_full_version_tag(azure_service, scylla_version, expected_name):
    """A full version tag returns the private gallery image of that exact build, wherever the gallery holds it."""
    images = get_scylla_images(scylla_version, "eastus", azure_service=azure_service)
    assert [image.name for image in images] == [expected_name]


def test_unknown_full_version_tag_returns_no_images(azure_service):
    """A full version tag of a build that no image definition holds returns no images."""
    assert get_scylla_images("2026.1.99-0.20261231.ffffffffffff", "eastus", azure_service=azure_service) == []


@pytest.mark.parametrize(
    "scylla_version, expected_branch",
    [
        ("2026.1.18-0.20261213.897799b69020", "branch-2026.1"),
        ("2026.4.0~rc1-0.20261101.aabbccddeeff", "branch-2026.4"),
        ("2024.2.5-0.20250221.cb9e2a54ae6d-1", "branch-2024.2"),
        ("2027.1.0~dev-0.20261207.abcdef123456", "master"),
        ("5.2.0-dev-0.20220829.67c91e8bcd61", "master"),
    ],
)
def test_gallery_branch_of_build(scylla_version, expected_branch):
    """Release and RC builds map to their release branch, dev builds to master."""
    assert gallery_branch_of_build(parse_scylla_version_tag(scylla_version)) == expected_branch


def test_can_get_scylla_images_based_on_scylla_version(azure_service):
    images = get_scylla_images("4.6.4", "eastus", azure_service=azure_service)
    assert images[0].name == "ScyllaDB-4.6.4-0.20220718.b60f14601-1-build-28"
    assert len(images) == 2


def test_can_get_scylla_images_based_on_revision_id(azure_service):
    images = get_scylla_images("11f008e8f<ignored>", "eastus", azure_service=azure_service)
    assert len(images) == 1
    assert images[0].name == "ScyllaDB-4.6.4-0.20220516.11f008e8f-1-build-27"


def test_unparsable_scylla_versions_are_logged(azure_service, caplog):
    with caplog.at_level(logging.WARNING):
        get_scylla_images("unparsable:latest", "eastus", azure_service=azure_service)
    assert "Couldn't parse scylla version from images: ['ScyllaDB-5.-98ad.1.dev_0: ScyllaDB-5.']" in caplog.text


@pytest.mark.parametrize(
    "instance_type,expected_arch",
    [
        ("Standard_D8ps_v5", VmArch.ARM),
        ("Standard_D4ps_v5", VmArch.ARM),
        ("Standard_E8ps_v5", VmArch.ARM),
        ("Standard_D2pds_v5", VmArch.ARM),
        ("Standard_L8s_v3", VmArch.X86),
        ("Standard_D2_v4", VmArch.X86),
        ("Standard_F4s_v2", VmArch.X86),
        ("", VmArch.X86),
        (None, VmArch.X86),
    ],
)
def test_get_arch_from_azure_instance_type(instance_type, expected_arch):
    assert get_arch_from_azure_instance_type(instance_type) == expected_arch


def generate_images_json_file(test_data_dir):
    """Generates azure_images_list.json based on real Azure images for unit tests purposes."""
    resource_group = "SCYLLA-IMAGES"
    images = AzureService().compute.images.list_by_resource_group(
        resource_group_name=resource_group,
    )
    with open(test_data_dir / resource_group / "azure_images_list.json", "w", encoding="utf-8") as images_file:
        serialized_images = [image.to_dict() | {"name": image.name} for image in images]
        images_file.write(json.dumps(serialized_images, indent=2))


def generate_gallery_images_json_file(test_data_dir, gallery_name="scylladb_dev", image_name="master-x64"):
    """Generates azure_images_list.json based on real Azure images for unit tests purposes."""
    resource_group = "SCYLLA-IMAGES"
    images = AzureService().compute.gallery_image_versions.list_by_gallery_image(
        resource_group_name=resource_group,
        gallery_name=gallery_name,
        gallery_image_name=image_name,
    )
    with open(
        test_data_dir / resource_group / f"{gallery_name}_{image_name}_gallery_images_list.json",
        "w",
        encoding="utf-8",
    ) as images_file:
        serialized_images = [image.to_dict() | {"name": image.name} for image in images]
        images_file.write(json.dumps(serialized_images, indent=2))


def test_get_image_tags_from_marketplace_urn():
    tags = get_image_tags("scylladb1631195365807:scylladb-enterprise-vm:scylla-enterprise-vm:2026.2.5")
    assert tags == {"scylla_version": "2026.2.5", "user_data_format_version": "3"}
