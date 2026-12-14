import pytest

from capstone_agent.artifacts_store import (
    ArtifactLifecycleError,
    ArtifactStore,
    FolderDepthExceeded,
    VALID_TYPES,
    extract_semantic_title,
)


def make_store(tmp_path):
    store = ArtifactStore(sqlite_path=str(tmp_path / 'artifacts.db'))
    store.initialize()
    return store


def test_folder_depth_limit_and_safe_delete_promotes_children(tmp_path):
    store = make_store(tmp_path)
    parent = None
    folders = []
    for i in range(8):
        f = store.create_folder('enterprise', f'level-{i+1}', 'usr_1', parent_folder_id=parent)
        folders.append(f)
        parent = f['folder_id']

    with pytest.raises(FolderDepthExceeded):
        store.create_folder('enterprise', 'level-9', 'usr_1', parent_folder_id=parent)

    art = store.create_artifact(
        workspace_id='enterprise',
        thread_id='thr_1',
        artifact_type='docs',
        title='潮流报告',
        source_file_name='report.md',
        origin_channel='main_thread',
        created_by='usr_1',
        folder_id=folders[1]['folder_id'],
    )
    store.delete_folder('enterprise', folders[1]['folder_id'])
    fetched = store.get_artifact('enterprise', art['artifact_id'])
    assert fetched is not None
    assert fetched['folder_id'] == folders[0]['folder_id']


def test_folder_move_depth_and_cycle_guards(tmp_path):
    store = make_store(tmp_path)
    root_a = store.create_folder('enterprise', 'A', 'usr_1')
    child_b = store.create_folder('enterprise', 'B', 'usr_1', parent_folder_id=root_a['folder_id'])
    leaf_c = store.create_folder('enterprise', 'C', 'usr_1', parent_folder_id=child_b['folder_id'])

    with pytest.raises(FolderDepthExceeded):
        store.update_folder('enterprise', root_a['folder_id'], parent_folder_id=leaf_c['folder_id'])

    # Build a 6-deep chain and verify moving a 3-deep subtree under level-6 exceeds max depth 8
    cur = None
    for idx in range(6):
        node = store.create_folder('enterprise', f'chain-{idx+1}', 'usr_1', parent_folder_id=cur)
        cur = node['folder_id']
    with pytest.raises(FolderDepthExceeded):
        store.update_folder('enterprise', root_a['folder_id'], parent_folder_id=cur)

    renamed = store.update_folder('enterprise', child_b['folder_id'], name='  电网专题  ', pinned=True)
    assert renamed['name'] == '电网专题'
    assert renamed['pinned'] is True


def test_same_filename_report_md_never_collides_without_explicit_artifact_id(tmp_path):
    store = make_store(tmp_path)
    first = store.create_or_revise_artifact(
        workspace_id='enterprise',
        thread_id='thr_1',
        artifact_type='docs',
        source_file_name='report.md',
        origin_channel='main_thread',
        created_by='usr_1',
        content='# 华北潮流分析报告\n正文',
    )
    second = store.create_or_revise_artifact(
        workspace_id='enterprise',
        thread_id='thr_1',
        artifact_type='docs',
        source_file_name='report.md',
        origin_channel='main_thread',
        created_by='usr_1',
        content='# 华北潮流分析报告\n第二轮内容',
    )
    assert first['revised'] is False
    assert second['revised'] is False
    assert first['artifact_id'] != second['artifact_id']
    assert first['title'] == '华北潮流分析报告'
    assert second['title'] == '华北潮流分析报告 · 第2轮'
    assert first['working_revision'] == 1
    assert second['working_revision'] == 1

    # Explicit artifact_id revises the targeted artifact rather than creating a third one
    revised = store.create_or_revise_artifact(
        workspace_id='enterprise',
        thread_id='thr_1',
        artifact_type='docs',
        source_file_name='report.md',
        origin_channel='copilot',
        created_by='usr_1',
        explicit_artifact_id=first['artifact_id'],
    )
    assert revised['revised'] is True
    assert revised['artifact_id'] == first['artifact_id']
    assert revised['working_revision'] == 2


def test_extract_semantic_title_and_all_9_types_and_trash_restore(tmp_path):
    assert extract_semantic_title('<html><head><title>  <b>迎峰度夏简报</b> </title></head></html>', 'report.html', None) == '迎峰度夏简报'
    assert extract_semantic_title('```\n# fake heading\n```\n# 真实断面结论\n', 'report.md', 'fallback') == '真实断面结论'
    assert extract_semantic_title(None, 'voltage_summary.csv', None) == 'voltage_summary'

    store = make_store(tmp_path)
    assert len(VALID_TYPES) == 9
    for idx, art_type in enumerate(VALID_TYPES):
        created = store.create_artifact(
            workspace_id='enterprise',
            thread_id='thr_all9',
            artifact_type=art_type,
            title=f'制品-{idx}-{art_type}',
            source_file_name=f'item.{art_type}',
            origin_channel='human',
            created_by='usr_1',
        )
        assert created['artifact_type'] == art_type

    docs_only = store.list_artifacts('enterprise', thread_id='thr_all9', artifact_type='docs')
    assert len(docs_only) == 1
    target_id = docs_only[0]['artifact_id']

    trashed = store.transition_lifecycle('enterprise', target_id, 'trashed', 'usr_1')
    assert trashed['trashed_at'] is not None
    assert store.list_artifacts('enterprise', thread_id='thr_all9', artifact_type='docs') == []
    restored = store.restore_trashed('enterprise', target_id)
    assert restored['lifecycle_state'] == 'draft'
    assert restored['trashed_at'] is None


def test_lifecycle_transitions_revisions_and_locked_guard(tmp_path):
    store = make_store(tmp_path)
    art = store.create_artifact(
        workspace_id='enterprise',
        thread_id='thr_1',
        artifact_type='slides',
        title='汇报演示',
        source_file_name='deck.html',
        origin_channel='copilot',
        created_by='usr_1',
    )
    rev = store.publish_revision(
        workspace_id='enterprise',
        artifact_id=art['artifact_id'],
        note='初版发布',
        bundle_s3_key='artifacts-releases/enterprise/art/v1/bundle.oa.zip',
        bundle_digest='a' * 64,
        export_format='pptx',
        export_s3_key='artifacts-releases/enterprise/art/v1/deck.pptx',
        export_digest='b' * 64,
        product_ref={'schema': 'capstone-product-ref/1'},
        published_by='usr_1',
    )
    assert rev['revision'] == 1
    revs = store.list_revisions('enterprise', art['artifact_id'])
    assert len(revs) == 1
    assert revs[0]['product_ref_json'] == {'schema': 'capstone-product-ref/1'}

    store.transition_lifecycle('enterprise', art['artifact_id'], 'locked', 'usr_1')
    with pytest.raises(ArtifactLifecycleError):
        store.bump_working_revision('enterprise', art['artifact_id'])
    store.transition_lifecycle('enterprise', art['artifact_id'], 'published', 'usr_1')
    assert store.bump_working_revision('enterprise', art['artifact_id'])['working_revision'] == 2


def test_normalize_serializes_pg_datetimes_to_iso_strings():
    from datetime import datetime, timezone
    import json

    now = datetime(2026, 12, 14, 10, 0, 0, tzinfo=timezone.utc)
    artifact_row = ArtifactStore._normalize({
        'artifact_id': 'art_pg',
        'pinned': 1,
        'source_refs_json': '[]',
        'latest_published_product_ref_json': None,
        'created_at': now,
        'updated_at': now,
        'trashed_at': None,
    })
    folder_row = ArtifactStore._normalize_folder({
        'folder_id': 'fld_pg',
        'pinned': 0,
        'created_at': now,
        'updated_at': now,
    })
    rev_row = ArtifactStore._normalize_revision({
        'artifact_id': 'art_pg',
        'revision': 1,
        'source_refs_json': '[]',
        'product_ref_json': '{}',
        'published_at': now,
    })
    dumped = json.dumps({'artifact': artifact_row, 'folder': folder_row, 'revision': rev_row})
    assert '2026-12-14T10:00:00+00:00' in dumped
