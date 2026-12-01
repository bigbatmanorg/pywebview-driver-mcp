"""Actual SDK v2 stdio + packaged skill resources. Dependency failures fail this test (not skip)."""
import sys, hashlib, os
import pytest
pytestmark=pytest.mark.protocol

@pytest.mark.asyncio
async def test_protocol_discovery():
    from mcp import Client, StdioServerParameters
    async with Client(StdioServerParameters(command=sys.executable,args=['-m','pywebview_driver_mcp'],env=dict(os.environ))) as c:
        tools=(await c.list_tools()).tools;assert {t.name for t in tools}=={'get_guide','doctor','launch','attach','list_sessions','status','targets','stop','snapshot','inspect','click','fill','press','interact','screenshot','wait','assert_ui','diagnostics','reload','configure_reload','evaluate_js'}
        assert not (await c.call_tool('get_guide',{'topic':'development'})).is_error
        assert {p.name for p in (await c.list_prompts()).prompts}=={'develop_pywebview_app','test_pywebview_app'}
        uris={str(r.uri) for r in (await c.list_resources()).resources}
        assert 'pywebview-driver://guide/quickstart' in uris and 'skill://pywebview-development/SKILL.md' in uris and 'skill://pywebview-testing/references/assertions.md' in uris
        from pywebview_driver_mcp.guides import catalog
        r=await c.read_resource('skill://pywebview-testing/SKILL.md');assert r.contents[0].text==catalog()['pywebview-testing']['SKILL.md']
        assert 'get_guide' in (c.instructions or '')
