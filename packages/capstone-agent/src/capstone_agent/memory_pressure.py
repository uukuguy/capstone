"""Read worker memory pressure without importing domain or runtime objects."""

from pathlib import Path


def _clean_inactive_file(stat: Path, usage: int, *, v1: bool) -> int:
    """Conservative credit for reclaimable pages in the same cgroup hierarchy.

    Never credit anonymous or active pages. Some categories overlap, so
    subtracting all of them can undercount, which errs toward eviction.
    Missing or inconsistent counters retain the raw usage estimate.
    """
    keys = (("total_cache", "total_inactive_file", "total_mapped_file", "total_shmem",
             "total_dirty", "total_writeback") if v1 else
            ("file", "inactive_file", "file_mapped", "shmem", "file_dirty", "file_writeback"))
    values: dict[str, int] = {}
    try:
        for line in stat.read_text().splitlines():
            name, value = line.split()
            if name in keys:
                if name in values or not value.isascii() or not value.isdecimal():
                    return 0
                values[name] = int(value)
        total, inactive, *reserved = (values[key] for key in keys)
    except (OSError, ValueError, KeyError):
        return 0
    if not inactive <= total <= usage:
        return 0
    return max(0, inactive - sum(reserved))


def _threshold(total: int) -> int:
    return min(256 * 1024**2, total // 8)


def worker_memory_pressure(*, proc_root: Path = Path('/proc'),
                           cgroup_root: Path = Path('/sys/fs/cgroup')) -> bool:
    """Use container headroom and host available memory, whichever is tighter.

    Unknown measurements do not trigger destructive cache churn. Context count
    remains an independent safety ceiling. Linux workers expose cgroup v2 or v1;
    host MemAvailable includes reclaimable pages rather than only free pages.
    """
    budgets: list[tuple[int, int]] = []
    for limit_path, usage_path in (
        (cgroup_root / 'memory.max', cgroup_root / 'memory.current'),
        (cgroup_root / 'memory/memory.limit_in_bytes',
         cgroup_root / 'memory/memory.usage_in_bytes'),
    ):
        try:
            limit = int(limit_path.read_text().strip())
            usage = int(usage_path.read_text().strip())
            if 0 < limit < 1 << 60 and usage >= 0:
                available = limit - usage
                if 0 <= available < _threshold(limit):
                    available += _clean_inactive_file(
                        usage_path.with_name("memory.stat"), usage, v1=limit_path.name != "memory.max",
                    )
                budgets.append((limit, available))
                break
        except (OSError, ValueError):
            continue
    try:
        values = {}
        for line in (proc_root / 'meminfo').read_text().splitlines():
            key, _, value = line.partition(':')
            if key in {'MemTotal', 'MemAvailable'}:
                values[key] = int(value.split()[0]) * 1024
        if values.get('MemTotal', 0) > 0 and 'MemAvailable' in values:
            budgets.append((values['MemTotal'], values['MemAvailable']))
    except (OSError, ValueError, IndexError):
        pass
    return any(available < _threshold(total) for total, available in budgets)
