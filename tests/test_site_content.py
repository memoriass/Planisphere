from test_flow import API


def test_site_content_defaults_permissions_and_safe_preview(owner, other, guest):
    url = API + '/admin/settings/site-content'
    assert guest.get(API + '/site').json['siteContent'] == {
        'keywords': '', 'filingNumber': '', 'footerLink': None, 'announcement': None}
    original = owner.get(url).json
    assert original['version'] == 1
    assert original['values'] == {
        'keywords': '', 'filingNumber': '', 'footerLinkLabel': '', 'footerLinkUrl': '',
        'announcementEnabled': False, 'announcementMarkdown': ''}
    assert guest.get(url).status_code == 401
    assert other.get(url).status_code == 403
    assert guest.post(url + '/preview', json={'markdown': 'hello'}).status_code == 401
    assert other.post(url + '/preview', json={'markdown': 'hello'}).status_code == 403
    assert other.patch(url, json={'version': 1, 'values': original['values']}).status_code == 403
    preview = owner.post(url + '/preview', json={'markdown':
        '# Notice\n\n<script>alert(1)</script>\n\n- **Safe** [link](https://example.test/?a=1&b=2) '
        '[bad](javascript:alert(1))'})
    assert preview.status_code == 200
    html = preview.json['html']
    assert '<h2>Notice</h2>' in html and '<script>' not in html
    assert '&lt;script&gt;' in html and 'href="javascript:' not in html
    assert '<strong>Safe</strong>' in html and 'href="https://example.test/?a=1&amp;b=2"' in html
    assert guest.get(API + '/site').json['siteContent']['announcement'] is None


def test_site_content_saves_public_output_and_disables_announcement(owner, guest):
    url = API + '/admin/settings/site-content'
    original = owner.get(url).json
    values = {**original['values'], 'keywords': '摄影, 插画', 'filingNumber': 'ICP备案示例',
              'footerLinkLabel': '站点说明', 'footerLinkUrl': 'https://example.test/about',
              'announcementEnabled': True,
              'announcementMarkdown': '## 新公告\n\n欢迎 **大家**。<img src=x onerror=alert(1)>'}
    saved = owner.patch(url, json={'version': original['version'], 'values': values})
    assert saved.status_code == 200 and saved.json['version'] == 2
    assert saved.json['values'] == values
    assert owner.get(url).json['values'] == values
    assert '<h3>新公告</h3>' in saved.json['previewHtml']
    public = guest.get(API + '/site').json['siteContent']
    assert public['keywords'] == '摄影, 插画' and public['filingNumber'] == 'ICP备案示例'
    assert public['footerLink'] == {'label': '站点说明', 'url': 'https://example.test/about'}
    assert '&lt;img' in public['announcement']['html'] and '<img' not in public['announcement']['html']
    assert 'announcementMarkdown' not in str(public)
    assert owner.patch(url, json={'version': original['version'], 'values': values}).status_code == 409
    disabled = owner.patch(url, json={'version': 2, 'values': {**values, 'announcementEnabled': False}})
    assert disabled.status_code == 200 and disabled.json['previewHtml'] == saved.json['previewHtml']
    assert guest.get(API + '/site').json['siteContent']['announcement'] is None


def test_site_content_rejects_invalid_and_accepts_empty_optional_values(owner, guest):
    url = API + '/admin/settings/site-content'
    original = owner.get(url).json
    values = original['values']
    invalid = [
        {**values, 'announcementEnabled': True},
        {**values, 'announcementEnabled': 1},
        {**values, 'keywords': 'x' * 251},
        {**values, 'filingNumber': 'bad\nline'},
        {**values, 'footerLinkLabel': 'link'},
        {**values, 'footerLinkLabel': 'link', 'footerLinkUrl': 'javascript:alert(1)'},
        {**values, 'footerLinkLabel': 'link', 'footerLinkUrl': 'https://example.test:bad'},
        {**values, 'footerLinkLabel': 'link', 'footerLinkUrl': 'https://example.test/has space'},
        {**values, 'footerLinkLabel': 'link', 'footerLinkUrl': 'https://example.test/\x00'},
        {**values, 'footerLinkLabel': 'link', 'footerLinkUrl': 'https://user:pass@example.test/'},
        {**values, 'announcementMarkdown': 'x' * 4001},
    ]
    for candidate in invalid:
        assert owner.patch(url, json={'version': 1, 'values': candidate}).status_code == 400
    assert owner.post(url + '/preview', json={'markdown': 'x' * 4001}).status_code == 400
    assert owner.get(url).json == original
    saved = owner.patch(url, json={'version': 1, 'values': values})
    assert saved.status_code == 200 and saved.json['version'] == 2
    assert guest.get(API + '/site').json['siteContent']['footerLink'] is None
