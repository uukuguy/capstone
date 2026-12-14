import pytest

from capstone_agent.artifacts_store import ArtifactStore, FolderDepthExceeded, ArtifactLifecycleError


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


def test_same_filename_report_md_never_collides_without_explicit_artifact_id(tmp_path):
    store = make_store(tmp_path)
    first = store.create_artifact(
        workspace_id='enterprise',
        thread_id='thr_1',
        artifact_type='docs',
        title='华北潮流分析报告',
        source_file_name='report.md',
        origin_channel='main_thread',
        created_by='usr_1',
    )
    second = store.create_artifact(
        workspace_id='enterprise',
        thread_id='thr_1',
        artifact_type='docs',
        title='华北潮流分析报告',
        source_file_name='report.md',
        origin_channel='main_thread',
        created_by='usr_1',
    )
    assert first['artifact_id'] != second['artifact_id']
    assert first['title'] == '华北潮流分析报告'
    assert second['title'] == '华北潮流分析报告 · 第2轮'
    assert first['working_revision'] == 1
    assert second['working_revision'] == 1

    updated = store.bump_working_revision('enterprise', first['artifact_id'])
    assert updated['working_revision'] == 2


def test_lifecycle_transitions_and_locked_guard(tmp_path):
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
    store.transition_lifecycle('enterprise', art['artifact_id'], 'locked', 'usr_1')
    with pytest.raises(ArtifactLifecycleError):
        store.bump_working_revision('enterprise', art['artifact_id'])
    store.transition_lifecycle('enterprise', art['artifact_id'], 'published', 'usr_1')
    assert store.bump_working_revision('enterprise', art['artifact_id'])['working_revision'] == 2
