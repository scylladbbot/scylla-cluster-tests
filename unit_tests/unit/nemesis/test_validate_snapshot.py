from collections import namedtuple

from sdcm.nemesis import NemesisRunner
from unit_tests.unit.nemesis import TestRunner

SnapshotDetails = namedtuple("SnapshotDetails", ["keyspace_name", "table_name"])


def _make_runner(scylla_version, ks_cf):
    runner = TestRunner()
    runner.target_node.scylla_version = scylla_version
    runner.cluster.get_any_ks_cf_list.return_value = ks_cf
    runner.target_node.get_tables_with_sstable_folder.return_value = {k_c.replace('"', "") for k_c in ks_cf}
    return runner


def test_validate_snapshot_cf_snapshot_skips_table_listing():
    """A "-cf" snapshot takes the expected tables from the command, so the cluster-wide listing is not needed."""
    runner = _make_runner(scylla_version="2026.2.3", ks_cf=[])
    snapshot_content = [SnapshotDetails("ks", "t1"), SnapshotDetails("ks", "t2")]
    NemesisRunner._validate_snapshot(runner, nodetool_cmd="snapshot ks -cf t1,t2", snapshot_content=snapshot_content)
    runner.cluster.get_any_ks_cf_list.assert_not_called()


def test_validate_snapshot_skips_tables_without_sstable_folder():
    """Tables without a data folder, like virtual tables, are not expected in the snapshot."""
    runner = _make_runner(scylla_version="2026.2.3", ks_cf=["ks.t1", "ks.virtual"])
    runner.target_node.get_tables_with_sstable_folder.return_value = {"ks.t1"}
    NemesisRunner._validate_snapshot(runner, nodetool_cmd="snapshot", snapshot_content=[SnapshotDetails("ks", "t1")])


def test_validate_snapshot_kc_snapshot_expects_paxos_tables():
    """A "-kc" snapshot also takes the "<table>$paxos" tables, so they are listed as expected content."""
    runner = _make_runner(scylla_version="2026.2.3", ks_cf=["ks.t1", 'ks."t1$paxos"'])
    snapshot_content = [SnapshotDetails("ks", "t1"), SnapshotDetails("ks", "t1$paxos")]
    NemesisRunner._validate_snapshot(runner, nodetool_cmd="snapshot -kc ks", snapshot_content=snapshot_content)
    runner.cluster.get_any_ks_cf_list.assert_called_once_with(
        db_node=runner.target_node, filter_empty_tables=False, filter_out_paxos_tables=False
    )
