"""Actual Chromium acceptance against the locally running dashboard.
Requires Playwright and its Chromium browser or --executable approved Chromium.
Only creates fictional lab incidents, never changes infrastructure.
"""
import argparse
import os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
import lab

p=argparse.ArgumentParser();p.add_argument('--executable');p.add_argument('--out',default='.lab/browser');a=p.parse_args()
out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
token=lab.config()['FLOWOPS_OPERATOR_TOKEN']
with sync_playwright() as pw:
    browser=pw.chromium.launch(headless=True,executable_path=a.executable)
    page=browser.new_page(viewport={'width':1440,'height':1000})
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    response=page.goto(lab.API,wait_until='networkidle');assert response and response.ok
    assert "script-src 'self'" in response.headers['content-security-policy']
    expect(page.locator('#health')).to_contain_text('Local simulation')
    page.locator('#token').fill(token);page.locator('#connect').click()
    expect(page.locator('#status')).to_contain_text('Authenticated')
    expect(page.locator('#token')).to_have_value('')
    page.locator('#scenario').select_option('transient');page.locator('#create').click()
    expect(page.locator('#detail')).to_contain_text('awaiting_approval')
    expect(page.locator('#events li')).to_have_count(3)
    page.screenshot(path=str(out/'approval.png'),full_page=True)
    page.locator('#replay').click();expect(page.locator('#status')).to_contain_text('No duplicate creation')
    expect(page.locator('#events li')).to_have_count(3)
    page.locator('#approve').click();expect(page.locator('#detail')).to_contain_text('retryable')
    expect(page.locator('#events li')).to_have_count(6)
    page.locator('#retry').click();expect(page.locator('#detail')).to_contain_text('completed')
    expect(page.locator('#events li')).to_have_count(9)
    expect(page.locator('#retry')).to_be_disabled()
    page.screenshot(path=str(out/'recovered.png'),full_page=True)
    mobile=browser.new_page(viewport={'width':390,'height':844});mobile.goto(lab.API)
    assert mobile.evaluate('() => document.documentElement.scrollWidth <= window.innerWidth')
    assert not errors,errors
    print('PASS: real Chromium operator login, replay, approval, transient failure, retry, mobile layout; no page errors')
    browser.close()
