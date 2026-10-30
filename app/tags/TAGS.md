# 正式标签模块

`tag_governance.py`、`tag_relations.py` 和 `tag_merge.py` 管理上游 Tag／PostTag 的名称、别名、发布、建议、蕴含与合并；`styles.py` 将启用的风格映射到稳定 Tag ID。`tag_writes.py` 和 `tag_batches.py` 在可见范围内预览并确认本人作品的有界批量写入。

标签治理引用及预览版本存在 PostgreSQL。合并须展示引用改写和冲突后由管理员确认；普通 Bearer 的 `tag:write` 只在白名单端点追加当前可见作品的正式标签，不获得治理权限。修改时核对 `routes/tag_governance_routes.py`、`docs/METADATA_SEARCH_TAG_GOVERNANCE_API.md`、`tests/test_tag_governance.py` 和 `tests/test_tag_style_api.py`。
