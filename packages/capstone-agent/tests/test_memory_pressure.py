import pytest

from capstone_agent.memory_pressure import worker_memory_pressure


def test_container_pressure_overrides_host_headroom(tmp_path):
    proc = tmp_path / 'proc'
    group = tmp_path / 'group'
    proc.mkdir()
    group.mkdir()
    (proc / 'meminfo').write_text('MemTotal: 8388608 kB\nMemAvailable: 4194304 kB\n')
    (group / 'memory.max').write_text(str(512 * 1024**2))
    (group / 'memory.current').write_text(str(500 * 1024**2))
    assert worker_memory_pressure(proc_root=proc, cgroup_root=group)
    (group / 'memory.current').write_text(str(200 * 1024**2))
    assert not worker_memory_pressure(proc_root=proc, cgroup_root=group)


def test_unlimited_container_uses_host_available_memory(tmp_path):
    (tmp_path / 'memory.max').write_text('max')
    (tmp_path / 'memory.current').write_text('1')
    (tmp_path / 'meminfo').write_text('MemTotal: 1048576 kB\nMemAvailable: 20480 kB\n')
    assert worker_memory_pressure(proc_root=tmp_path, cgroup_root=tmp_path)


def test_missing_measurements_do_not_trigger_repeated_eviction(tmp_path):
    assert not worker_memory_pressure(proc_root=tmp_path, cgroup_root=tmp_path)


def test_v1_container_limit_is_supported(tmp_path):
    memory = tmp_path / 'memory'
    memory.mkdir()
    (memory / 'memory.limit_in_bytes').write_text(str(1024**3))
    (memory / 'memory.usage_in_bytes').write_text(str(1000 * 1024**2))
    assert worker_memory_pressure(proc_root=tmp_path, cgroup_root=tmp_path)


@pytest.mark.parametrize("v1", [False, True])
def test_only_clean_inactive_file_cache_can_provide_headroom(tmp_path, v1):
    mib = 1024**2
    group = tmp_path / "memory" if v1 else tmp_path
    group.mkdir(exist_ok=True)
    (group / ("memory.limit_in_bytes" if v1 else "memory.max")).write_text(str(512 * mib))
    (group / ("memory.usage_in_bytes" if v1 else "memory.current")).write_text(str(500 * mib))
    names = (("total_cache", "total_inactive_file", "total_mapped_file", "total_shmem",
              "total_dirty", "total_writeback") if v1 else
             ("file", "inactive_file", "file_mapped", "shmem", "file_dirty", "file_writeback"))
    stat = group / "memory.stat"
    # 12 MiB free + 64 MiB inactive - 12 MiB potentially unevictable = 64 MiB.
    fields = [160, 64, 3, 3, 3, 3]

    def readings(values):
        return "".join(f"{key} {value * mib}\n" for key, value in zip(names, values))

    def pressured():
        return worker_memory_pressure(proc_root=tmp_path, cgroup_root=tmp_path)

    stat.write_text(readings(fields) + "anon 10\n")
    assert not pressured()
    for i in range(2, len(fields)):
        rejected = fields.copy()
        rejected[i] += 1
        stat.write_text(readings(rejected))
        assert pressured()
    for invalid in (readings(fields[:-1]), readings(fields) + readings(fields[:1]),
                    readings([501, *fields[1:]]), readings([50, *fields[1:]]),
                    readings([*fields[:-1], -1]), readings(fields).replace(" ", " X"),
                    readings([160, 0, *fields[2:]])):
        stat.write_text(invalid)
        assert pressured()
    stat.write_text(readings(fields))
    (tmp_path / "meminfo").write_text("MemTotal: 8388608 kB\nMemAvailable: 1024 kB\n")
    assert pressured()
