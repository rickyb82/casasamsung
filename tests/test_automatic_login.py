import asyncio
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiohttp import web

APP=Path(__file__).resolve().parents[1]/'addons/casa_samsung/app'
sys.path.insert(0,str(APP))
from samsung import SamsungBrowser, SessionRequired, WebsiteError, ROOT
from server import Server

class Page:
    def __init__(self,url,closed=False):
        self.url=url; self.closed=closed
        self.goto=AsyncMock(side_effect=self.navigate)
        self.evaluate=AsyncMock(return_value={'data':{'items':[]}})
        self.bring_to_front=AsyncMock()
    def is_closed(self):return self.closed
    async def navigate(self,url,**kwargs):self.url=url


def browser_for(tmp_path,pages=None):
    obj=SamsungBrowser(tmp_path,'http://127.0.0.1:1')
    obj.context=SimpleNamespace(pages=pages or [],new_page=AsyncMock(return_value=Page('about:blank')),cookies=AsyncMock(return_value=[]))
    return obj

@pytest.mark.asyncio
async def test_new_authenticated_window_replaces_closed_or_stale_original(tmp_path):
    old=Page('https://my.smartthings.com/advanced',True)
    login=Page('https://account.samsung.com/login')
    live=Page('https://my.smartthings.com/advanced')
    b=browser_for(tmp_path,[old,login,live]);b.page=old
    assert await b.session() is True
    assert b.page is live
    old.evaluate.assert_not_awaited()
    live.evaluate.assert_awaited_once()

@pytest.mark.asyncio
async def test_all_closed_pages_recreated(tmp_path):
    b=browser_for(tmp_path,[Page('https://my.smartthings.com',True)])
    await b.select_valid_page()
    b.context.new_page.assert_awaited_once()

@pytest.mark.asyncio
async def test_sso_recovers_get_once_and_verifies_before_saving(tmp_path):
    p=Page('https://account.samsung.com/login');b=browser_for(tmp_path,[p]);b.page=p
    b.persist=AsyncMock()
    result=await b._request(ROOT+'devices')
    assert result=={'items':[]}
    assert p.goto.await_count==1
    assert p.evaluate.await_count==2 # protected proof then original GET
    b.persist.assert_awaited_once()
    assert b.recovery_state=='authenticated'

@pytest.mark.asyncio
async def test_no_sso_marks_manual_and_poll_does_not_navigate_again(tmp_path):
    p=Page('https://account.samsung.com/login');b=browser_for(tmp_path,[p]);b.page=p
    async def login(*args,**kwargs):p.url='https://account.samsung.com/login'
    p.goto.side_effect=login
    assert await b.session() is False
    assert await b.session() is False
    assert p.goto.await_count==1
    assert b.recovery_state=='waiting_for_user'

@pytest.mark.asyncio
async def test_temporary_outage_remains_network_error_during_cooldown(tmp_path):
    p=Page('https://account.samsung.com/login');b=browser_for(tmp_path,[p]);b.page=p
    p.goto.side_effect=TimeoutError()
    for _ in range(2):
        with pytest.raises(WebsiteError):await b.session()
    assert p.goto.await_count==1
    assert b.recovery_state=='temporarily_unavailable'
    assert b._manual_required is False

@pytest.mark.asyncio
async def test_concurrent_reads_share_one_recovery(tmp_path):
    p=Page('https://account.samsung.com/login');b=browser_for(tmp_path,[p]);b.page=p
    assert await asyncio.gather(b.session(),b.session(),b.session())==[True]*3
    assert p.goto.await_count==1

@pytest.mark.asyncio
async def test_post_is_never_replayed_after_sso(tmp_path):
    p=Page('https://my.smartthings.com/advanced');b=browser_for(tmp_path,[p]);b.page=p
    p.evaluate.side_effect=[{'login':True},{'data':{'items':[]}}]
    with pytest.raises(WebsiteError,match='Sessione ripristinata'):
        async with b.lock:await b._request(ROOT+'devices/d/commands',{'commands':[]})
    assert p.evaluate.await_count==2
    bodies=[call.args[1]['body'] for call in p.evaluate.await_args_list]
    assert bodies==[{'commands':[]},None]

@pytest.mark.asyncio
async def test_manual_login_window_not_redirected_by_poll(tmp_path):
    p=Page('https://account.samsung.com/login');b=browser_for(tmp_path,[p]);b.page=p
    await b.open_login()
    assert await b.session() is False
    p.goto.assert_not_awaited()
    p.bring_to_front.assert_awaited_once()

@pytest.mark.asyncio
async def test_unconfirmed_empty_cookie_snapshot_preserves_archive(tmp_path):
    archive=tmp_path/'session.json';archive.write_text('[{"fixture":"known-good"}]')
    b=browser_for(tmp_path)
    await b.persist()
    b.authenticated=True
    await b.persist()
    assert json.loads(archive.read_text())==[{'fixture':'known-good'}]

@pytest.mark.asyncio
async def test_credentials_private_masked_and_block_survives_restart(tmp_path):
    b=browser_for(tmp_path)
    await b.save_credentials('example@example.org','fixture-password')
    path=tmp_path/'credentials.json'
    assert path.stat().st_mode & 0o777==0o600
    assert b.credentials_status()=={'configured':True,'email':'e***@example.org','blocked':None,'enabled':True}
    assert 'fixture-password' not in str(b.credentials_status())
    b._block_credentials('verification')
    restarted=browser_for(tmp_path)
    assert restarted.credentials_status()['blocked']=='verification'
    await restarted.clear_credentials()
    assert not path.exists()
    assert restarted.credentials_status()['configured'] is False

@pytest.mark.parametrize('observation',['verification','captcha','incorrect_password'])
@pytest.mark.asyncio
async def test_interactive_challenge_blocks_form_without_submit(tmp_path,observation):
    p=Page('https://account.samsung.com/login');b=browser_for(tmp_path,[p]);b.page=p
    await b.save_credentials('example@example.org','fixture-password')
    b._login_observation=AsyncMock(return_value=observation)
    assert await b._fill_credentials(p) is False
    assert b.credentials_status()['blocked']==observation
    assert await b._fill_credentials(p) is False
    assert b._login_observation.await_count==1

@pytest.mark.asyncio
async def test_credentials_only_used_on_official_samsung_host(tmp_path,monkeypatch):
    p=Page('https://example.org/login');b=browser_for(tmp_path,[p]);b.page=p
    await b.save_credentials('example@example.org','fixture-password')
    b._login_observation=AsyncMock()
    monkeypatch.setattr('samsung.asyncio.sleep',AsyncMock())
    assert await b._fill_credentials(p) is False
    b._login_observation.assert_not_awaited()

@pytest.mark.asyncio
async def test_settings_post_requires_csrf_and_never_echoes_password(aiohttp_client,tmp_path):
    b=browser_for(tmp_path);server=Server(tmp_path,b)
    app=web.Application(middlewares=[server.authorize]);app.router.add_post('/ui/credentials',server.credentials)
    client=await aiohttp_client(app)
    payload={'email':'example@example.org','password':'fixture-password'}
    assert (await client.post('/ui/credentials',json=payload)).status==403
    response=await client.post('/ui/credentials',json=payload,headers={'X-Casa-CSRF':server.csrf})
    assert response.status==200
    assert 'fixture-password' not in await response.text()

class Field:
    def __init__(self):self.fill=AsyncMock();self.first=self
    async def count(self):return 1

@pytest.mark.asyncio
async def test_email_password_submit_once_and_then_protected_sso_proof(tmp_path,monkeypatch):
    p=Page('https://account.samsung.com/login');b=browser_for(tmp_path,[p]);b.page=p
    await b.save_credentials('example@example.org','fixture-password')
    b._login_observation=AsyncMock(return_value='password')
    email=Field();password=Field()
    p.locator=lambda query:password if query=='input[type="password"]:visible' else email
    async def signed_in(**kwargs):p.url='https://my.smartthings.com/advanced'
    button=SimpleNamespace(click=AsyncMock(side_effect=signed_in));button.first=button
    p.get_by_role=lambda *args,**kwargs:button
    monkeypatch.setattr('samsung.asyncio.sleep',AsyncMock())
    assert await b._fill_credentials(p) is True
    email.fill.assert_awaited_once_with('example@example.org',timeout=5000)
    password.fill.assert_awaited_once_with('fixture-password',timeout=5000)
    button.click.assert_awaited_once()
    # Submission is not proof: an authenticated read is still required by recovery.
    assert b.authenticated is False
    p.url='https://account.samsung.com/login'
    assert await b._fill_credentials(p) is False
    assert button.click.await_count==1

@pytest.mark.asyncio
async def test_user_opening_manual_form_stops_automatic_submission(tmp_path):
    p=Page('https://account.samsung.com/login');b=browser_for(tmp_path,[p]);b.page=p
    await b.save_credentials('example@example.org','fixture-password')
    b._manual_required=True
    b._login_observation=AsyncMock()
    assert await b._fill_credentials(p) is False
    b._login_observation.assert_not_awaited()

@pytest.mark.parametrize('blocked,retained',[('verification',False),('captcha',False),('incorrect_password',True)])
@pytest.mark.asyncio
async def test_proven_manual_auth_resumes_challenge_only_blocks(tmp_path,blocked,retained):
    p=Page('https://my.smartthings.com/advanced');b=browser_for(tmp_path,[p]);b.page=p
    await b.save_credentials('example@example.org','fixture-password')
    b._block_credentials(blocked)
    assert await b.session() is True
    assert bool(b.credentials_status()['blocked']) is retained
    restarted=browser_for(tmp_path)
    assert bool(restarted.credentials_status()['blocked']) is retained

@pytest.mark.asyncio
async def test_credentials_not_filled_on_plain_http_samsung(tmp_path,monkeypatch):
    p=Page('http://account.samsung.com/login');b=browser_for(tmp_path,[p]);b.page=p
    await b.save_credentials('example@example.org','fixture-password')
    b._login_observation=AsyncMock()
    monkeypatch.setattr('samsung.asyncio.sleep',AsyncMock())
    assert await b._fill_credentials(p) is False
    b._login_observation.assert_not_awaited()

@pytest.mark.asyncio
async def test_old_transient_block_migrates_without_losing_credentials(tmp_path):
    b=browser_for(tmp_path)
    await b.save_credentials('example@example.org','fixture-password')
    b._credentials['last_attempt']=123
    b._block_credentials('interaction_required')
    restarted=browser_for(tmp_path)
    assert restarted.credentials_status()['blocked'] is None
    assert restarted._credentials['password']=='fixture-password'
    assert restarted._credentials['last_attempt']==123
    assert 'blocked' not in json.loads((tmp_path/'credentials.json').read_text())

@pytest.mark.asyncio
async def test_attempt_budget_survives_restart_and_expires(tmp_path,monkeypatch):
    b=browser_for(tmp_path)
    await b.save_credentials('example@example.org','fixture-password')
    now=10000
    monkeypatch.setattr('samsung.time.time',lambda:now)
    assert b._begin_login_attempt()
    assert not b._begin_login_attempt()
    for now in [10300,10600]:
        b=browser_for(tmp_path)
        assert b._begin_login_attempt()
    now=10900
    b=browser_for(tmp_path)
    assert not b._begin_login_attempt()
    assert b.recovery_reason=='login_cooldown'
    now=13601
    assert b._begin_login_attempt()

@pytest.mark.asyncio
async def test_expired_flow_does_not_consume_a_credential_attempt(tmp_path):
    p=Page('https://account.samsung.com/api/auths/expired/url')
    b=browser_for(tmp_path,[p]);b.page=p
    await b.save_credentials('example@example.org','fixture-password')
    b._login_observation=AsyncMock(return_value='expired_flow')
    assert not await b._fill_credentials(p)
    assert b.recovery_reason=='expired_login_flow'
    assert b.credentials_status()['blocked'] is None
    assert 'last_attempt' not in b._credentials

@pytest.mark.asyncio
async def test_expired_link_starts_one_fresh_flow_then_proves_session(tmp_path):
    p=Page('https://account.samsung.com/api/auths/expired/url')
    b=browser_for(tmp_path,[p]);b.page=p
    await b.save_credentials('example@example.org','fixture-password')
    navigations=0
    async def navigate(*args,**kwargs):
        nonlocal navigations
        navigations+=1
        p.url=('https://account.samsung.com/api/auths/expired/url' if navigations==1
               else 'https://my.smartthings.com/advanced')
    p.goto.side_effect=navigate
    b._login_observation=AsyncMock(return_value='expired_flow')
    assert await b.session()
    assert navigations==2
    assert b.recovery_state=='authenticated'
    assert 'last_attempt' not in b._credentials

@pytest.mark.asyncio
async def test_form_timeout_is_transient_and_does_not_freeze_future_recovery(tmp_path):
    p=Page('https://account.samsung.com/login');b=browser_for(tmp_path,[p]);b.page=p
    await b.save_credentials('example@example.org','fixture-password')
    async def login(*args,**kwargs):p.url='https://account.samsung.com/login'
    p.goto.side_effect=login
    b._fill_credentials=AsyncMock(side_effect=TimeoutError())
    with pytest.raises(WebsiteError):await b.session()
    assert b.credentials_status()['blocked'] is None
    assert not b._manual_required
    b._last_recovery-=301
    b._fill_credentials=AsyncMock(return_value=False)
    assert not await b.session()
    assert p.goto.await_count==2
    assert b.recovery_state=='retry_pending'

@pytest.mark.asyncio
async def test_manual_window_expires_without_a_permanent_latch(tmp_path,monkeypatch):
    p=Page('https://account.samsung.com/login');b=browser_for(tmp_path,[p]);b.page=p
    await b.save_credentials('example@example.org','fixture-password')
    now=1000
    monkeypatch.setattr('samsung.time.monotonic',lambda:now)
    await b.open_login()
    assert not await b.session()
    p.goto.assert_not_awaited()
    now=1901
    assert await b.session()
    p.goto.assert_awaited_once()

@pytest.mark.asyncio
async def test_session_diagnostics_never_expose_saved_identity_or_secret(aiohttp_client,tmp_path):
    b=browser_for(tmp_path)
    await b.save_credentials('example@example.org','fixture-password')
    b.session=AsyncMock(return_value=False)
    b._defer_recovery('expired_login_flow')
    server=Server(tmp_path,b)
    # The production /v1/session route also passes through Server.authorize.
    app=web.Application();app.router.add_get('/session',server.session)
    client=await aiohttp_client(app)
    response=await client.get('/session')
    body=await response.text()
    assert 'example@example.org' not in body and 'fixture-password' not in body
    result=json.loads(body)
    assert result['reason']=='expired_login_flow'
    assert result['credentials']=={'configured':True,'enabled':True,'blocked':None}
