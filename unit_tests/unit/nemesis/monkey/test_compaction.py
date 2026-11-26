"""Tests for sdcm.nemesis.monkey.compaction module."""

from contextlib import nullcontext
from unittest.mock import MagicMock, call, patch

import pytest

from sdcm.exceptions import UnsupportedNemesis, WatcherCallableException
from sdcm.nemesis.monkey.compaction import (
    CorruptThenScrubMonkey,
    MajorCompactionMonkey,
    StartStopCleanupCompaction,
    StartStopMajorCompaction,
    StartStopScrubCompaction,
    StartStopValidationCompaction,
)

MODULE = "sdcm.nemesis.monkey.compaction"
COMMON_MODULE = "sdcm.nemesis.utils.common"

pytestmark = pytest.mark.usefixtures("events")


@pytest.fixture()
def runner(base_runner):
    """``base_runner`` with one non-system table, two test keyspaces and a stubbed ``clear_snapshots``."""
    base_runner.cluster.get_non_system_ks_cf_list.return_value = ["ks1.tbl1"]
    base_runner.cluster.get_test_keyspaces.return_value = ["ks1", "ks2"]
    base_runner.clear_snapshots = MagicMock()
    return base_runner


@pytest.fixture()
def compaction_ops():
    """The ``CompactionOps`` of the target node, its REST and nodetool calls mocked."""
    with patch(f"{MODULE}.CompactionOps") as mock_compaction_ops:
        yield mock_compaction_ops.return_value


@pytest.fixture(autouse=True)
def mock_adaptive_timeout():
    """Patch adaptive_timeout for all tests so nodetool calls go through."""
    with (
        patch(f"{MODULE}.adaptive_timeout") as mock_timeout,
        patch(f"{COMMON_MODULE}.adaptive_timeout", mock_timeout),
    ):
        mock_timeout.return_value.__enter__ = MagicMock()
        mock_timeout.return_value.__exit__ = MagicMock(return_value=False)
        yield mock_timeout


@pytest.mark.parametrize(
    ("monkey_class", "trigger", "trigger_kwargs", "watch_for", "stop", "clears_snapshots"),
    [
        pytest.param(
            StartStopMajorCompaction,
            "trigger_major_compaction",
            {"keyspace": "ks1", "cf": "tbl1"},
            "User initiated compaction started on behalf of",
            "stop_major_compaction",
            False,
            id="major",
        ),
        pytest.param(
            StartStopScrubCompaction,
            "trigger_scrub_compaction",
            {},
            "Scrubbing",
            "stop_scrub_compaction",
            True,
            id="scrub",
        ),
        pytest.param(
            StartStopCleanupCompaction,
            "trigger_cleanup_compaction",
            {"timeout": 600},
            "Cleaning",
            "stop_cleanup_compaction",
            False,
            id="cleanup",
        ),
        pytest.param(
            StartStopValidationCompaction,
            "trigger_validation_compaction",
            {},
            "Scrubbing ",
            "stop_validation_compaction",
            False,
            id="validation",
        ),
    ],
)
def test_start_stop_compaction(
    runner, compaction_ops, monkey_class, trigger, trigger_kwargs, watch_for, stop, clears_snapshots
):
    """Each nemesis starts its own compaction type and stops it once it is logged; the scrub clears the snapshots."""
    monkey_class(runner).disrupt()

    getattr(compaction_ops, trigger).assert_called_once_with(**trigger_kwargs)
    compaction_ops.stop_on_user_compaction_logged.assert_called_once_with(
        node=runner.target_node,
        mark=runner.target_node.mark_log.return_value,
        watch_for=watch_for,
        timeout=360,
        stop_func=getattr(compaction_ops, stop),
    )
    assert runner.clear_snapshots.called is clears_snapshots


@pytest.mark.parametrize(
    ("failing_call", "expectation"),
    [
        pytest.param("trigger_major_compaction", nullcontext(), id="interrupted-trigger-is-tolerated"),
        pytest.param(
            "stop_on_user_compaction_logged",
            pytest.raises(WatcherCallableException),
            id="failed-watcher-fails-the-nemesis",
        ),
    ],
)
def test_start_stop_compaction_failures(runner, compaction_ops, failing_call, expectation):
    """The trigger call may fail once its compaction is stopped, but a watcher that did not stop it fails the nemesis."""
    getattr(compaction_ops, failing_call).side_effect = TimeoutError("timed out")

    with expectation:
        StartStopMajorCompaction(runner).disrupt()


def test_start_stop_compaction_unsupported_without_tables(runner, compaction_ops):
    """With no non-system table to compact, the nemesis is skipped before any compaction is started."""
    runner.cluster.get_non_system_ks_cf_list.return_value = []

    with pytest.raises(UnsupportedNemesis, match="No non-system keyspaces"):
        StartStopMajorCompaction(runner).disrupt()

    compaction_ops.trigger_major_compaction.assert_not_called()


def test_corrupt_then_scrub(runner):
    """Every test keyspace is scrubbed with --skip-corrupted, then the snapshots of the node are cleared."""
    CorruptThenScrubMonkey(runner).disrupt()

    assert runner.target_node.run_nodetool.call_args_list == [
        call("scrub", args="--skip-corrupted ks1"),
        call("scrub", args="--skip-corrupted ks2"),
    ]
    runner.clear_snapshots.assert_called_once_with()


def test_major_compaction(runner):
    """The nemesis runs nodetool compact on the target node."""
    MajorCompactionMonkey(runner).disrupt()

    runner.target_node.run_nodetool.assert_called_once_with("compact")
