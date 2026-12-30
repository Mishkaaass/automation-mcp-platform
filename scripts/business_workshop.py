"""Provision a separate owned n8n workflow; submit synthetic leads and invoices."""
import argparse
import copy
import json
from pathlib import Path
import secrets
import sys
import time
from urllib.error import HTTPError

import lab
import local_access
import workshop

sys.path.insert(0,str(lab.ROOT))
from flowops.business import ADAPTER, business_key

NAME = "FlowOps 03 - Business intake"
PATH = "flowops-business-intake"
URL = "http://127.0.0.1:15678/webhook/"+PATH
STATEFILE = lab.STATE/"n8n-business-bootstrap.json"


def bundle(ids, tokens):
    lab.require(set(ids) == set(workshop.IDS) and len(set(ids.values())) == 3
                and all(len(value)==16 and all(ch in "0123456789abcdef" for ch in value)
                        for value in ids.values()), "Invalid business workflow identifiers")
    expected = copy.deepcopy(workshop.load_template())
    expected["name"] = NAME
    expected["nodes"][0]["parameters"]["path"] = PATH
    expected["nodes"][0]["id"] = "572fce8d-102b-48d8-8c53-57a6095286f5"
    expected["nodes"][0]["webhookId"] = "3ce75944-ae53-4e08-a4b5-5fd64fb9201d"
    expected["nodes"][1]["id"] = "24153299-c184-4940-a591-57750324e2c2"
    expected["nodes"][1]["name"] = "Validate business intake"
    expected["nodes"][1]["parameters"]["url"] = "http://core:8080/api/business/intake"
    expected["connections"]["Authenticated webhook"]["main"][0][0]["node"] = "Validate business intake"
    workflow = json.loads((lab.ROOT/"workflows/03-business-intake.json").read_text())
    lab.require(workflow == expected, "Business workflow graph differs from reviewed contract")
    workflow["id"] = ids["workflow"]
    credentials = []
    for node, key, name, header, value in (
        (workflow["nodes"][0],"webhook","FlowOps business webhook","X-FlowOps-Business",
         business_key(tokens["FLOWOPS_WEBHOOK_TOKEN"],"webhook")),
        (workflow["nodes"][1],"api","FlowOps business intake only","Authorization",
         "Bearer "+business_key(tokens["FLOWOPS_N8N_TOKEN"],"receiver")),
    ):
        credential = {"id":ids[key],"name":name,"type":"httpHeaderAuth","data":{"name":header,"value":value}}
        credentials.append(credential)
        node["credentials"] = {"httpHeaderAuth":{"id":credential["id"],"name":name}}
    return workflow, credentials


def fixtures():
    tag = secrets.token_hex(5).upper()
    lead = {"kind":"lead","id":secrets.token_hex(16),"tenant":"north","ref":"LEAD-"+tag,
            "company":"DEMO-CO","need":"automation","budget":"large","timeline":"this_month"}
    def invoice(suffix, total):
        ref = "INV-"+tag+"-"+suffix
        return {"kind":"invoice","id":secrets.token_hex(16),"tenant":"north","ref":ref,
                "document":f"Vendor: VENDOR-ALPHA\nInvoice: {ref}\nCurrency: USD\nSubtotal: 100.00\nTax: 20.00\nTotal: {total}"}
    return lead, invoice("A","120.00"), invoice("B","125.00")


def unauthorized():
    try:
        lab.call(URL,body=fixtures()[0])
    except HTTPError as error:
        return error.code
    raise RuntimeError("Unauthenticated business webhook accepted")


def provision(env,tokens):
    status = unauthorized()
    lab.require(status in (401,403,404),"Unexpected business webhook response")
    lab.check_path(STATEFILE)
    if not STATEFILE.exists():
        lab.write_new(STATEFILE,json.dumps({key:secrets.token_hex(8) for key in workshop.IDS})+"\n")
    lab.require(STATEFILE.is_file() and not STATEFILE.stat().st_mode & 0o077,"Unsafe workflow state")
    ids = json.loads(STATEFILE.read_text())
    workflow, credentials = bundle(ids,tokens)
    def exists():
        return workshop.existing_workflow(workshop.inventory(env,"workflow",ids["workflow"]),
                                          workflow,name=NAME,path=PATH)
    present = exists()
    missing = workshop.missing_credentials(workshop.inventory(env,"credentials",ids["workflow"]),credentials)
    if status in (401,403):
        lab.require(present and not missing,"Foreign active workflow; refusing change")
        return
    if missing:
        workshop.admin(env,"sh","-c",workshop.IMPORT,"flowops","import:credentials",body=missing)
        lab.require(not workshop.missing_credentials(workshop.inventory(env,"credentials",ids["workflow"]),credentials),
                    "Business credential import not confirmed")
    if not present:
        workshop.admin(env,"sh","-c",workshop.IMPORT,"flowops","import:workflow",body=[workflow])
    lab.require(exists(),"Business workflow import not confirmed")
    workshop.admin(env,"n8n","publish:workflow","--id="+ids["workflow"])
    deadline=time.monotonic()+90
    while True:
        status=unauthorized()
        if status in (401,403):
            return
        lab.require(status==404 and time.monotonic()<deadline,"Business publication not observed")
        time.sleep(2)


def submit(tokens,event):
    return lab.call(URL,business_key(tokens["FLOWOPS_WEBHOOK_TOKEN"],"webhook"),
                    event,header="X-FlowOps-Business")


def verify(tokens, report=None, media=None):
    from playwright.sync_api import expect, sync_playwright
    lead, good, bad = fixtures()
    rows=[submit(tokens,item) for item in (lead,good,bad)]
    a,b,c=rows
    assert a["state"]=="routed" and a["result"]["score"]==100 and a["result"]["queue"]=="sales-qualified"
    assert b["state"]=="awaiting_approval" and b["result"]["amounts_minor"]["total"]==12000
    assert c["state"]=="needs_review" and "total_mismatch" in c["result"]["flags"]
    assert submit(tokens,lead)==a
    assert submit(tokens,lead|{"id":secrets.token_hex(16)})==a
    try:
        submit(tokens,lead|{"budget":"small"})
    except HTTPError:
        pass
    else:
        raise RuntimeError("Conflicting lead replay accepted")
    operator=tokens["FLOWOPS_OPERATOR_TOKEN"]
    endpoint=lab.API+"/api/business/records"
    for url,key,body,header in (
        (URL,tokens["FLOWOPS_WEBHOOK_TOKEN"],lead,"X-FlowOps-Business"),
        (lab.API+"/api/business/intake",tokens["FLOWOPS_N8N_TOKEN"],lead,"Authorization"),
        (endpoint+"/"+b["id"]+"/decision",tokens["FLOWOPS_N8N_TOKEN"],{"action":"approve"},"Authorization"),
        (endpoint+"/"+c["id"]+"/decision",operator,{"action":"approve"},"Authorization"),
    ):
        try:
            lab.call(url,key,body,header=header)
        except HTTPError as error:
            assert error.code in (401,403,409)
        else:
            raise RuntimeError("Invalid business authorization or approval succeeded")
    if media:
        media.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as playwright:
        browser=playwright.chromium.launch()
        options={"viewport":{"width":1280,"height":900}}
        if media:
            options["record_video_dir"]=str(media)
            options["record_video_size"]={"width":1280,"height":900}
        context=browser.new_context(**options)
        page=context.new_page()
        errors=[]
        page.on("pageerror",lambda error:errors.append(str(error)))
        page.goto(lab.API+"/business")
        expect(page.locator("#operator")).to_be_visible()
        page.locator("#operator").fill(operator)
        page.locator("#load").click()
        qualified=page.locator('[data-record="'+a["id"]+'"]')
        approved=page.locator('[data-record="'+b["id"]+'"]')
        review=page.locator('[data-record="'+c["id"]+'"]')
        expect(qualified).to_contain_text("sales-qualified")
        expect(review).to_contain_text("total_mismatch")
        expect(review.get_by_role("button",name="Approve synthetic invoice")).to_be_disabled()
        if media:
            page.screenshot(path=str(media/"business-inbox.png"),full_page=True)
            page.wait_for_timeout(1200)
        approved.get_by_role("button",name="Approve synthetic invoice").click()
        expect(approved.locator(".business-state")).to_contain_text("approved")
        expect(review.locator(".business-state")).to_contain_text("needs_review")
        if media:
            page.screenshot(path=str(media/"business-approved.png"),full_page=True)
            page.wait_for_timeout(1200)
        context.close()
        if media:
            page.video.save_as(str(media/"business-walkthrough.webm"))
        browser.close()
        assert not errors
    persisted=lab.call(endpoint,operator)
    final=next(row for row in persisted if row["id"]==b["id"])
    assert final["state"]=="approved" and len(final["audit"])==3
    assert len([row for row in persisted if row["ref"]==lead["ref"] and row["tenant"]=="north"])==1
    result={"business_workflow":"passed","actual_n8n_postgresql":"passed",
            "lead_score":a["result"]["score"],"lead_duplicate":"one_record",
            "invoice_exact_decimal":"passed","invoice_mismatch_review":"passed",
            "operator_browser_approval":"passed","invalid_approval_denial":"passed",
            "scope":"Synthetic lead routing and fixed-format invoice-text extraction; no external CRM or payment"}
    if report:
        report.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify",action="store_true")
    p.add_argument("--report",type=Path)
    p.add_argument("--media",type=Path)
    p.add_argument("--input",type=Path,help="Submit a synthetic event JSON file; then inspect the local business inbox")
    a=p.parse_args()
    env=lab.docker_env()
    tokens=lab.config()
    with local_access.access(env):
        provision(env,tokens)
        if a.verify:
            verify(tokens,a.report,a.media)
            return
        events = fixtures() if a.input is None else [ADAPTER.validate_json(a.input.read_bytes()).model_dump()]
        for event in events:
            row=submit(tokens,event)
            print(row["kind"],row["ref"],row["state"])
        print("Open http://127.0.0.1:18086/business and use the local operator token from the lab.")
        print("Ctrl+C closes local access only.")
        try:
            while True: time.sleep(1)
        except KeyboardInterrupt:
            pass


if __name__=="__main__":
    main()
